from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal
from app.models import (
    ExtractedInvoiceData,
    InvoiceProcessingRun,
    PurchaseOrder,
    StageExecutionLog,
    ValidationResult,
    Vendor,
)
from app.schemas import (
    WORKFLOW_STAGES,
    ExtractedDataOut,
    LineItemComparisonOut,
    LLMExtractedInvoice,
    LLMExtractedLineItem,
    POLineItemOut,
    PurchaseOrderOut,
    RunDetailOut,
    RunSummaryOut,
    StageLogOut,
    ValidationResultOut,
    VendorOut,
)
from app.services.decision_engine import evaluate_decision
from app.services.llm_provider import run_structured_extraction
from app.services.pdf_extractor import extract_text_from_pdf
from app.services.validation_engine import (
    ValidationCheck,
    check_duplicates,
    match_purchase_order,
    validate_extracted_data,
    verify_vendor,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RunEventBus:
    """Thread-safe pub/sub bridge from sync background workflow threads to async SSE streams."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: Dict[str, Set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = defaultdict(set)

    def subscribe(self, run_id: str, loop: asyncio.AbstractEventLoop) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._subscribers[run_id].add((loop, q))
        return q

    def unsubscribe(self, run_id: str, loop: asyncio.AbstractEventLoop, q: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers[run_id].discard((loop, q))
            if not self._subscribers[run_id]:
                self._subscribers.pop(run_id, None)

    def publish(self, run_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        message = {"event": event_type, "data": payload}
        with self._lock:
            targets = list(self._subscribers.get(run_id, set()))
        for loop, q in targets:
            try:
                loop.call_soon_threadsafe(q.put_nowait, message)
            except RuntimeError:
                pass


event_bus = RunEventBus()


def serialize_vendor(v: Vendor) -> VendorOut:
    return VendorOut(
        id=v.id,
        vendor_code=v.vendor_code,
        name=v.name,
        aliases=json.loads(v.aliases_json or "[]"),
        tax_id=v.tax_id,
        status=v.status,
        default_currency=v.default_currency,
        payment_terms=v.payment_terms,
        contact_email=v.contact_email,
    )


def serialize_po(po: PurchaseOrder) -> PurchaseOrderOut:
    return PurchaseOrderOut(
        id=po.id,
        po_number=po.po_number,
        vendor_id=po.vendor_id,
        vendor_name=po.vendor.name if po.vendor else None,
        vendor_code=po.vendor.vendor_code if po.vendor else None,
        currency=po.currency,
        total_amount=po.total_amount,
        invoiced_amount=po.invoiced_amount,
        remaining_amount=po.remaining_amount,
        status=po.status,
        issue_date=po.issue_date,
        department=po.department,
        notes=po.notes,
        line_items=[
            POLineItemOut(
                id=li.id,
                line_number=li.line_number,
                sku=li.sku,
                description=li.description,
                quantity=li.quantity,
                unit_price=li.unit_price,
                line_total=li.line_total,
                invoiced_quantity=li.invoiced_quantity,
            )
            for li in po.line_items
        ],
    )


def serialize_run_summary(run: InvoiceProcessingRun) -> RunSummaryOut:
    ext = run.extracted_data
    return RunSummaryOut(
        id=run.id,
        filename=run.filename,
        file_hash=run.file_hash,
        file_size_bytes=run.file_size_bytes,
        status=run.status,
        decision=run.decision,
        decision_summary=run.decision_summary,
        recommended_action=run.recommended_action,
        extraction_method=run.extraction_method,
        llm_provider_used=run.llm_provider_used,
        is_duplicate=run.is_duplicate,
        duplicate_of_run_id=run.duplicate_of_run_id,
        invoice_number=ext.invoice_number if ext else None,
        vendor_name=(run.matched_vendor.name if run.matched_vendor else (ext.vendor_name if ext else None)),
        po_number=(run.matched_po.po_number if run.matched_po else (ext.po_number if ext else None)),
        total_amount=ext.total_amount if ext else None,
        currency=ext.currency if ext else None,
        error_message=run.error_message,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


def serialize_run_detail(run: InvoiceProcessingRun) -> RunDetailOut:
    ext = run.extracted_data
    ext_out = None
    if ext:
        ext_out = ExtractedDataOut(
            invoice_number=ext.invoice_number,
            invoice_date=ext.invoice_date,
            due_date=ext.due_date,
            vendor_name=ext.vendor_name,
            vendor_tax_id=ext.vendor_tax_id,
            po_number=ext.po_number,
            currency=ext.currency,
            subtotal=ext.subtotal,
            tax_amount=ext.tax_amount,
            total_amount=ext.total_amount,
            line_items=json.loads(ext.line_items_json or "[]"),
            raw_text_preview=ext.raw_text_preview,
            extraction_confidence=ext.extraction_confidence,
            field_confidences=json.loads(ext.field_confidences_json or "{}"),
            uncertainty_flags=json.loads(ext.uncertainty_flags_json or "[]"),
        )

    stage_logs_out = [
        StageLogOut(
            id=s.id,
            stage_name=s.stage_name,
            stage_order=s.stage_order,
            status=s.status,
            started_at=s.started_at,
            ended_at=s.ended_at,
            duration_ms=s.duration_ms,
            output=json.loads(s.output_json or "{}"),
            error_message=s.error_message,
        )
        for s in sorted(run.stage_logs, key=lambda x: x.stage_order)
    ]

    val_results_out = [
        ValidationResultOut(
            id=v.id,
            rule_code=v.rule_code,
            rule_name=v.rule_name,
            category=v.category,
            severity=v.severity,
            expected_value=v.expected_value,
            actual_value=v.actual_value,
            message=v.message,
            details=json.loads(v.details_json or "{}"),
        )
        for v in run.validation_results
    ]

    # Pull line-item comparisons & duplicate matches from stage logs if recorded
    line_comparisons: List[LineItemComparisonOut] = []
    duplicate_matches: List[Dict[str, Any]] = []
    for s in stage_logs_out:
        if s.stage_name == "PO_MATCHING" and "line_item_comparisons" in s.output:
            line_comparisons = [
                LineItemComparisonOut(**item) for item in s.output["line_item_comparisons"]
            ]
        if s.stage_name == "DUPLICATE_CHECK" and "matches" in s.output:
            duplicate_matches = s.output["matches"]

    summary = serialize_run_summary(run)
    return RunDetailOut(
        **summary.model_dump(),
        decision_reasons=json.loads(run.decision_reasons_json or "[]"),
        page_count=run.page_count,
        matched_vendor=serialize_vendor(run.matched_vendor) if run.matched_vendor else None,
        matched_po=serialize_po(run.matched_po) if run.matched_po else None,
        extracted_data=ext_out,
        stage_logs=stage_logs_out,
        validation_results=val_results_out,
        line_item_comparisons=line_comparisons,
        duplicate_matches=duplicate_matches,
    )


def load_run_with_relations(db: Session, run_id: str) -> Optional[InvoiceProcessingRun]:
    return (
        db.query(InvoiceProcessingRun)
        .options(
            joinedload(InvoiceProcessingRun.extracted_data),
            joinedload(InvoiceProcessingRun.stage_logs),
            joinedload(InvoiceProcessingRun.validation_results),
            joinedload(InvoiceProcessingRun.matched_vendor),
            joinedload(InvoiceProcessingRun.matched_po).joinedload(PurchaseOrder.line_items),
            joinedload(InvoiceProcessingRun.matched_po).joinedload(PurchaseOrder.vendor),
        )
        .filter(InvoiceProcessingRun.id == run_id)
        .first()
    )


def initialize_run_record(
    db: Session,
    *,
    run_id: str,
    filename: str,
    file_path: str,
    file_hash: str,
    file_size_bytes: int,
) -> InvoiceProcessingRun:
    now = utcnow()
    run = InvoiceProcessingRun(
        id=run_id,
        filename=filename,
        file_path=file_path,
        file_hash=file_hash,
        file_size_bytes=file_size_bytes,
        status="PROCESSING",
        decision="PENDING",
        created_at=now,
    )
    db.add(run)
    db.flush()

    for idx, stage_name in enumerate(WORKFLOW_STAGES, start=1):
        is_received = stage_name == "RECEIVED"
        db.add(
            StageExecutionLog(
                run_id=run_id,
                stage_name=stage_name,
                stage_order=idx,
                status="COMPLETED" if is_received else "PENDING",
                started_at=now if is_received else None,
                ended_at=now if is_received else None,
                duration_ms=2 if is_received else None,
                output_json=json.dumps(
                    {
                        "filename": filename,
                        "file_size_bytes": file_size_bytes,
                        "sha256": file_hash,
                    }
                    if is_received
                    else {}
                ),
            )
        )
    db.commit()
    return load_run_with_relations(db, run_id)  # type: ignore[return-value]


def _update_stage(
    db: Session,
    run_id: str,
    stage_name: str,
    *,
    status: str,
    started_at: Optional[datetime] = None,
    ended_at: Optional[datetime] = None,
    duration_ms: Optional[int] = None,
    output: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> None:
    log = (
        db.query(StageExecutionLog)
        .filter(StageExecutionLog.run_id == run_id, StageExecutionLog.stage_name == stage_name)
        .first()
    )
    if not log:
        return
    log.status = status
    if started_at is not None:
        log.started_at = started_at
    if ended_at is not None:
        log.ended_at = ended_at
    if duration_ms is not None:
        log.duration_ms = duration_ms
    if output is not None:
        log.output_json = json.dumps(output)
    if error_message is not None:
        log.error_message = error_message
    db.commit()


def _publish_snapshot(db: Session, run_id: str, event_type: str) -> None:
    run = load_run_with_relations(db, run_id)
    if run:
        event_bus.publish(run_id, event_type, serialize_run_detail(run).model_dump(mode="json"))


def _persist_checks(db: Session, run_id: str, checks: List[ValidationCheck]) -> None:
    for c in checks:
        db.add(
            ValidationResult(
                run_id=run_id,
                rule_code=c.rule_code,
                rule_name=c.rule_name,
                category=c.category,
                severity=c.severity,
                expected_value=c.expected_value,
                actual_value=c.actual_value,
                message=c.message,
                details_json=json.dumps(c.details),
            )
        )
    db.commit()


def _skip_remaining_stages(db: Session, run_id: str, stages: List[str], reason: str) -> None:
    now = utcnow()
    for s in stages:
        _update_stage(
            db,
            run_id,
            s,
            status="SKIPPED",
            started_at=now,
            ended_at=now,
            duration_ms=0,
            output={"skipped_reason": reason},
        )
        _publish_snapshot(db, run_id, "stage_update")


def execute_workflow(run_id: str, override_provider: Optional[str] = None) -> None:
    """Executes stages 2..9 sequentially, persisting all logs and publishing SSE snapshots."""
    db = SessionLocal()
    all_checks: List[ValidationCheck] = []
    pdf_error: Optional[str] = None
    llm_error: Optional[str] = None
    extracted: Optional[LLMExtractedInvoice] = None
    matched_vendor: Optional[Vendor] = None
    matched_po: Optional[PurchaseOrder] = None
    comparisons: List[LineItemComparisonOut] = []

    try:
        run = load_run_with_relations(db, run_id)
        if not run:
            return

        _publish_snapshot(db, run_id, "run_started")

        # ── Stage 2: PDF_EXTRACTION ──────────────────────────────────────────
        t0 = time.perf_counter()
        s_start = utcnow()
        _update_stage(db, run_id, "PDF_EXTRACTION", status="RUNNING", started_at=s_start)
        _publish_snapshot(db, run_id, "stage_update")

        pdf_res = extract_text_from_pdf(run.file_path)
        s_end = utcnow()
        dur = int((time.perf_counter() - t0) * 1000)

        run.extraction_method = pdf_res.method
        run.page_count = pdf_res.page_count
        db.commit()

        if not pdf_res.success:
            pdf_error = pdf_res.error or "PDF extraction failed."
            run.error_message = pdf_error
            db.commit()
            _update_stage(
                db,
                run_id,
                "PDF_EXTRACTION",
                status="FAILED",
                ended_at=s_end,
                duration_ms=dur,
                output={
                    "method": pdf_res.method,
                    "page_count": pdf_res.page_count,
                    "ocr_used": pdf_res.ocr_used,
                    "warnings": pdf_res.warnings,
                },
                error_message=pdf_error,
            )
            _publish_snapshot(db, run_id, "stage_update")
            _skip_remaining_stages(
                db,
                run_id,
                ["AI_EXTRACTION", "DATA_VALIDATION", "VENDOR_VERIFICATION", "PO_MATCHING", "DUPLICATE_CHECK"],
                "Skipped due to PDF extraction failure.",
            )
        else:
            _update_stage(
                db,
                run_id,
                "PDF_EXTRACTION",
                status="WARNING" if pdf_res.ocr_used else "COMPLETED",
                ended_at=s_end,
                duration_ms=dur,
                output={
                    "method": pdf_res.method,
                    "page_count": pdf_res.page_count,
                    "char_count": len(pdf_res.text),
                    "ocr_used": pdf_res.ocr_used,
                    "ocr_confidence": pdf_res.ocr_confidence,
                    "warnings": pdf_res.warnings,
                },
            )
            _publish_snapshot(db, run_id, "stage_update")

            # ── Stage 3: AI_EXTRACTION ───────────────────────────────────────
            t0 = time.perf_counter()
            s_start = utcnow()
            _update_stage(db, run_id, "AI_EXTRACTION", status="RUNNING", started_at=s_start)
            _publish_snapshot(db, run_id, "stage_update")

            llm_res = run_structured_extraction(
                pdf_res.text,
                ocr_used=pdf_res.ocr_used,
                ocr_confidence=pdf_res.ocr_confidence,
                override_provider=override_provider,
            )
            s_end = utcnow()
            dur = int((time.perf_counter() - t0) * 1000)
            run.llm_provider_used = f"{llm_res.provider_name}:{llm_res.model_name}"
            db.commit()

            if not llm_res.success or llm_res.data is None:
                llm_error = llm_res.error or "Structured AI extraction failed."
                run.error_message = llm_error
                db.add(
                    ExtractedInvoiceData(
                        run_id=run_id,
                        raw_text_preview=pdf_res.text[:2500],
                        extraction_confidence=0.0,
                        uncertainty_flags_json=json.dumps([llm_error]),
                    )
                )
                db.commit()
                _update_stage(
                    db,
                    run_id,
                    "AI_EXTRACTION",
                    status="FAILED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={"provider": llm_res.provider_name, "model": llm_res.model_name},
                    error_message=llm_error,
                )
                _publish_snapshot(db, run_id, "stage_update")
                _skip_remaining_stages(
                    db,
                    run_id,
                    ["DATA_VALIDATION", "VENDOR_VERIFICATION", "PO_MATCHING", "DUPLICATE_CHECK"],
                    "Skipped due to AI extraction failure.",
                )
            else:
                extracted = llm_res.data
                db.add(
                    ExtractedInvoiceData(
                        run_id=run_id,
                        invoice_number=extracted.invoice_number,
                        invoice_date=extracted.invoice_date,
                        due_date=extracted.due_date,
                        vendor_name=extracted.vendor_name,
                        vendor_tax_id=extracted.vendor_tax_id,
                        po_number=extracted.po_number,
                        currency=extracted.currency,
                        subtotal=extracted.subtotal,
                        tax_amount=extracted.tax_amount,
                        total_amount=extracted.total_amount,
                        line_items_json=json.dumps([li.model_dump() for li in extracted.line_items]),
                        raw_text_preview=pdf_res.text[:2500],
                        extraction_confidence=extracted.extraction_confidence,
                        field_confidences_json=json.dumps(extracted.field_confidences),
                        uncertainty_flags_json=json.dumps(extracted.uncertainty_flags),
                        raw_llm_json=llm_res.raw_json,
                    )
                )
                db.commit()

                _update_stage(
                    db,
                    run_id,
                    "AI_EXTRACTION",
                    status="WARNING" if (extracted.uncertainty_flags or llm_res.warnings) else "COMPLETED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={
                        "provider": llm_res.provider_name,
                        "model": llm_res.model_name,
                        "extraction_confidence": extracted.extraction_confidence,
                        "line_item_count": len(extracted.line_items),
                        "uncertainty_flags": extracted.uncertainty_flags,
                        "warnings": llm_res.warnings,
                    },
                )
                _publish_snapshot(db, run_id, "stage_update")

                # ── Stage 4: DATA_VALIDATION ─────────────────────────────────
                t0 = time.perf_counter()
                s_start = utcnow()
                _update_stage(db, run_id, "DATA_VALIDATION", status="RUNNING", started_at=s_start)
                _publish_snapshot(db, run_id, "stage_update")

                val_checks = validate_extracted_data(
                    extracted,
                    ocr_used=pdf_res.ocr_used,
                    ocr_confidence=pdf_res.ocr_confidence,
                )
                _persist_checks(db, run_id, val_checks)
                all_checks.extend(val_checks)

                s_end = utcnow()
                dur = int((time.perf_counter() - t0) * 1000)
                has_val_fail = any(c.severity == "FAIL" for c in val_checks)
                has_val_warn = any(c.severity == "WARNING" for c in val_checks)
                _update_stage(
                    db,
                    run_id,
                    "DATA_VALIDATION",
                    status="WARNING" if (has_val_fail or has_val_warn) else "COMPLETED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={
                        "passed": sum(1 for c in val_checks if c.severity == "PASS"),
                        "warnings": sum(1 for c in val_checks if c.severity == "WARNING"),
                        "failed": sum(1 for c in val_checks if c.severity == "FAIL"),
                    },
                )
                _publish_snapshot(db, run_id, "stage_update")

                # ── Stage 5: VENDOR_VERIFICATION ─────────────────────────────
                t0 = time.perf_counter()
                s_start = utcnow()
                _update_stage(db, run_id, "VENDOR_VERIFICATION", status="RUNNING", started_at=s_start)
                _publish_snapshot(db, run_id, "stage_update")

                matched_vendor, vendor_checks = verify_vendor(extracted, db)
                if matched_vendor:
                    run.matched_vendor_id = matched_vendor.id
                    db.commit()
                _persist_checks(db, run_id, vendor_checks)
                all_checks.extend(vendor_checks)

                s_end = utcnow()
                dur = int((time.perf_counter() - t0) * 1000)
                has_v_fail = any(c.severity == "FAIL" for c in vendor_checks)
                _update_stage(
                    db,
                    run_id,
                    "VENDOR_VERIFICATION",
                    status="WARNING" if has_v_fail else "COMPLETED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={
                        "matched_vendor_code": matched_vendor.vendor_code if matched_vendor else None,
                        "matched_vendor_name": matched_vendor.name if matched_vendor else None,
                        "vendor_status": matched_vendor.status if matched_vendor else None,
                    },
                )
                _publish_snapshot(db, run_id, "stage_update")

                # ── Stage 6: PO_MATCHING ─────────────────────────────────────
                t0 = time.perf_counter()
                s_start = utcnow()
                _update_stage(db, run_id, "PO_MATCHING", status="RUNNING", started_at=s_start)
                _publish_snapshot(db, run_id, "stage_update")

                matched_po, po_checks, comparisons = match_purchase_order(extracted, matched_vendor, db)
                if matched_po:
                    run.matched_po_id = matched_po.id
                    db.commit()
                _persist_checks(db, run_id, po_checks)
                all_checks.extend(po_checks)

                s_end = utcnow()
                dur = int((time.perf_counter() - t0) * 1000)
                has_po_fail = any(c.severity == "FAIL" for c in po_checks)
                has_po_warn = any(c.severity == "WARNING" for c in po_checks)
                _update_stage(
                    db,
                    run_id,
                    "PO_MATCHING",
                    status="WARNING" if (has_po_fail or has_po_warn) else "COMPLETED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={
                        "matched_po_number": matched_po.po_number if matched_po else None,
                        "po_remaining_amount": matched_po.remaining_amount if matched_po else None,
                        "line_item_comparisons": [c.model_dump() for c in comparisons],
                    },
                )
                _publish_snapshot(db, run_id, "stage_update")

                # ── Stage 7: DUPLICATE_CHECK ─────────────────────────────────
                t0 = time.perf_counter()
                s_start = utcnow()
                _update_stage(db, run_id, "DUPLICATE_CHECK", status="RUNNING", started_at=s_start)
                _publish_snapshot(db, run_id, "stage_update")

                is_dup, dup_run_id, dup_matches, dup_checks = check_duplicates(
                    extracted,
                    matched_vendor,
                    current_run_id=run_id,
                    file_hash=run.file_hash,
                    db=db,
                )
                run.is_duplicate = is_dup
                run.duplicate_of_run_id = dup_run_id
                db.commit()
                _persist_checks(db, run_id, dup_checks)
                all_checks.extend(dup_checks)

                s_end = utcnow()
                dur = int((time.perf_counter() - t0) * 1000)
                _update_stage(
                    db,
                    run_id,
                    "DUPLICATE_CHECK",
                    status="FAILED" if is_dup else "COMPLETED",
                    ended_at=s_end,
                    duration_ms=dur,
                    output={
                        "is_duplicate": is_dup,
                        "duplicate_of_run_id": dup_run_id,
                        "matches": dup_matches,
                    },
                    error_message=dup_checks[0].message if is_dup else None,
                )
                _publish_snapshot(db, run_id, "stage_update")

        # ── Stage 8: DECISION ────────────────────────────────────────────────
        t0 = time.perf_counter()
        s_start = utcnow()
        _update_stage(db, run_id, "DECISION", status="RUNNING", started_at=s_start)
        _publish_snapshot(db, run_id, "stage_update")

        dec_out = evaluate_decision(
            checks=all_checks,
            pdf_error=pdf_error,
            llm_error=llm_error,
            invoice_number=extracted.invoice_number if extracted else None,
            vendor_name=matched_vendor.name if matched_vendor else (extracted.vendor_name if extracted else None),
            po_number=matched_po.po_number if matched_po else (extracted.po_number if extracted else None),
            total_amount=extracted.total_amount if extracted else None,
            currency=extracted.currency if extracted else None,
        )

        run.decision = dec_out.decision
        run.decision_summary = dec_out.summary
        run.decision_reasons_json = json.dumps(dec_out.reasons)
        run.recommended_action = dec_out.recommended_action

        # Update PO balances on APPROVED invoices
        if dec_out.decision == "APPROVED" and matched_po is not None and extracted is not None:
            inv_amt = round(extracted.total_amount or 0.0, 2)
            matched_po.invoiced_amount = round(matched_po.invoiced_amount + inv_amt, 2)
            matched_po.remaining_amount = round(max(0.0, matched_po.total_amount - matched_po.invoiced_amount), 2)
            matched_po.status = "CLOSED" if matched_po.remaining_amount <= 0.01 else "PARTIALLY_INVOICED"

            # Update matched PO line item invoiced quantities
            comp_by_po_line = {
                c.matched_po_line_number: c
                for c in comparisons
                if c.matched_po_line_number is not None and c.invoice_quantity is not None
            }
            for po_li in matched_po.line_items:
                if po_li.line_number in comp_by_po_line:
                    po_li.invoiced_quantity = round(
                        po_li.invoiced_quantity + (comp_by_po_line[po_li.line_number].invoice_quantity or 0.0), 4
                    )

        db.commit()
        s_end = utcnow()
        dur = int((time.perf_counter() - t0) * 1000)
        _update_stage(
            db,
            run_id,
            "DECISION",
            status="COMPLETED",
            ended_at=s_end,
            duration_ms=dur,
            output={
                "decision": dec_out.decision,
                "summary": dec_out.summary,
                "reasons": dec_out.reasons,
                "recommended_action": dec_out.recommended_action,
            },
        )
        _publish_snapshot(db, run_id, "stage_update")

        # ── Stage 9: COMPLETED ───────────────────────────────────────────────
        c_time = utcnow()
        run.status = "COMPLETED"
        run.completed_at = c_time
        db.commit()
        _update_stage(
            db,
            run_id,
            "COMPLETED",
            status="COMPLETED",
            started_at=c_time,
            ended_at=c_time,
            duration_ms=1,
            output={
                "final_status": "COMPLETED",
                "decision": dec_out.decision,
            },
        )
        _publish_snapshot(db, run_id, "run_completed")

    except Exception as exc:
        db.rollback()
        run = db.query(InvoiceProcessingRun).filter(InvoiceProcessingRun.id == run_id).first()
        if run:
            run.status = "FAILED"
            run.decision = "REVIEW_REQUIRED"
            run.error_message = f"Unexpected workflow error: {exc}"
            run.decision_summary = f"Processing failed unexpectedly: {exc}"
            run.completed_at = utcnow()
            db.commit()
            _publish_snapshot(db, run_id, "run_failed")
    finally:
        db.close()
