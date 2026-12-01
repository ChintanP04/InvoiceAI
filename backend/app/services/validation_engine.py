from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import settings
from app.models import ExtractedInvoiceData, InvoiceProcessingRun, PurchaseOrder, Vendor
from app.schemas import LineItemComparisonOut, LLMExtractedInvoice


@dataclass
class ValidationCheck:
    rule_code: str
    rule_name: str
    category: str  # SCHEMA | ARITHMETIC | VENDOR | PO_MATCH | LINE_ITEM | DUPLICATE
    severity: str  # PASS | WARNING | FAIL
    message: str
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FullValidationOutcome:
    checks: List[ValidationCheck] = field(default_factory=list)
    matched_vendor: Optional[Vendor] = None
    matched_po: Optional[PurchaseOrder] = None
    line_item_comparisons: List[LineItemComparisonOut] = field(default_factory=list)
    duplicate_matches: List[Dict[str, Any]] = field(default_factory=list)
    is_duplicate: bool = False
    duplicate_of_run_id: Optional[str] = None


def _normalize_text(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", val.lower()).strip()


def _parse_date(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    cleaned = date_str.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def validate_extracted_data(
    extracted: LLMExtractedInvoice,
    *,
    ocr_used: bool = False,
    ocr_confidence: Optional[float] = None,
) -> List[ValidationCheck]:
    """Stage 4: DATA_VALIDATION — required fields, date formats, positive amounts, arithmetic, confidence."""
    checks: List[ValidationCheck] = []

    # 1. Required fields (excluding PO which is checked explicitly in PO_MATCHING, though recorded clearly)
    missing: List[str] = []
    if not extracted.invoice_number or not extracted.invoice_number.strip():
        missing.append("invoice_number")
    if not extracted.invoice_date or not extracted.invoice_date.strip():
        missing.append("invoice_date")
    if not extracted.vendor_name or not extracted.vendor_name.strip():
        missing.append("vendor_name")
    if extracted.total_amount is None:
        missing.append("total_amount")

    if missing:
        checks.append(
            ValidationCheck(
                rule_code="REQ_FIELDS",
                rule_name="Required Invoice Fields",
                category="SCHEMA",
                severity="FAIL",
                expected_value="invoice_number, invoice_date, vendor_name, total_amount",
                actual_value=f"Missing: {', '.join(missing)}",
                message=f"Required invoice fields are missing: {', '.join(missing)}.",
                details={"missing_fields": missing},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="REQ_FIELDS",
                rule_name="Required Invoice Fields",
                category="SCHEMA",
                severity="PASS",
                expected_value="All required fields present",
                actual_value=f"{extracted.invoice_number} | {extracted.vendor_name}",
                message="All required header fields are present.",
            )
        )

    # 2. Valid date formats
    parsed_inv_date = _parse_date(extracted.invoice_date)
    parsed_due_date = _parse_date(extracted.due_date) if extracted.due_date else None
    if not extracted.invoice_date or parsed_inv_date is None:
        checks.append(
            ValidationCheck(
                rule_code="DATE_FORMAT",
                rule_name="Invoice Date Format & Validity",
                category="SCHEMA",
                severity="FAIL",
                expected_value="Valid calendar date (e.g. YYYY-MM-DD)",
                actual_value=str(extracted.invoice_date or "missing"),
                message=f"Invoice date '{extracted.invoice_date or 'missing'}' is missing or ambiguous.",
            )
        )
    elif extracted.due_date and parsed_due_date is None:
        checks.append(
            ValidationCheck(
                rule_code="DATE_FORMAT",
                rule_name="Invoice Date Format & Validity",
                category="SCHEMA",
                severity="WARNING",
                expected_value="Valid calendar due date",
                actual_value=extracted.due_date,
                message=f"Due date '{extracted.due_date}' could not be parsed cleanly; defaulting to vendor terms.",
            )
        )
    elif parsed_due_date is not None and parsed_due_date < parsed_inv_date:
        checks.append(
            ValidationCheck(
                rule_code="DATE_FORMAT",
                rule_name="Invoice Date Format & Validity",
                category="SCHEMA",
                severity="FAIL",
                expected_value=f"Due date >= {extracted.invoice_date}",
                actual_value=extracted.due_date,
                message="Due date precedes the invoice date.",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="DATE_FORMAT",
                rule_name="Invoice Date Format & Validity",
                category="SCHEMA",
                severity="PASS",
                expected_value="Valid invoice & due dates",
                actual_value=f"{extracted.invoice_date}" + (f" (Due {extracted.due_date})" if extracted.due_date else ""),
                message="Invoice date format and chronology validated.",
            )
        )

    # 3. Positive quantities & amounts
    neg_issues: List[str] = []
    if extracted.total_amount is not None and extracted.total_amount <= 0:
        neg_issues.append(f"total_amount={extracted.total_amount}")
    if extracted.subtotal is not None and extracted.subtotal < 0:
        neg_issues.append(f"subtotal={extracted.subtotal}")
    if extracted.tax_amount is not None and extracted.tax_amount < 0:
        neg_issues.append(f"tax_amount={extracted.tax_amount}")
    for idx, li in enumerate(extracted.line_items, start=1):
        if li.quantity is not None and li.quantity <= 0:
            neg_issues.append(f"line_{idx}.quantity={li.quantity}")
        if li.unit_price is not None and li.unit_price < 0:
            neg_issues.append(f"line_{idx}.unit_price={li.unit_price}")
        if li.line_total is not None and li.line_total < 0:
            neg_issues.append(f"line_{idx}.line_total={li.line_total}")

    if neg_issues:
        checks.append(
            ValidationCheck(
                rule_code="POSITIVE_AMOUNTS",
                rule_name="Positive Quantities & Monetary Amounts",
                category="ARITHMETIC",
                severity="FAIL",
                expected_value="total > 0, quantities > 0, prices >= 0",
                actual_value=", ".join(neg_issues),
                message=f"Invalid non-positive amount or quantity detected: {', '.join(neg_issues)}.",
                details={"hard_reject": True, "issues": neg_issues},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="POSITIVE_AMOUNTS",
                rule_name="Positive Quantities & Monetary Amounts",
                category="ARITHMETIC",
                severity="PASS",
                expected_value="All amounts/quantities positive",
                actual_value=f"Total {extracted.total_amount}" if extracted.total_amount is not None else "N/A",
                message="All quantities and monetary amounts are valid positive values.",
            )
        )

    # 4. Line-item & subtotal/tax/total arithmetic
    arith_tol = settings.arithmetic_tolerance
    arith_errors: List[str] = []
    computed_line_sum = 0.0
    has_line_totals = False

    for idx, li in enumerate(extracted.line_items, start=1):
        if li.quantity is not None and li.unit_price is not None and li.line_total is not None:
            expected_lt = round(li.quantity * li.unit_price, 2)
            if abs(expected_lt - li.line_total) > arith_tol:
                arith_errors.append(
                    f"Line {idx}: {li.quantity:g} x ${li.unit_price:,.2f} = ${expected_lt:,.2f} != ${li.line_total:,.2f}"
                )
        if li.line_total is not None:
            computed_line_sum += li.line_total
            has_line_totals = True

    if has_line_totals and extracted.subtotal is not None:
        if abs(computed_line_sum - extracted.subtotal) > arith_tol:
            arith_errors.append(
                f"Sum of line totals (${computed_line_sum:,.2f}) != Subtotal (${extracted.subtotal:,.2f})"
            )

    if extracted.subtotal is not None and extracted.total_amount is not None:
        tax_val = extracted.tax_amount or 0.0
        expected_total = round(extracted.subtotal + tax_val, 2)
        if abs(expected_total - extracted.total_amount) > arith_tol:
            arith_errors.append(
                f"Subtotal (${extracted.subtotal:,.2f}) + Tax (${tax_val:,.2f}) = ${expected_total:,.2f} "
                f"!= Total (${extracted.total_amount:,.2f})"
            )

    if arith_errors:
        checks.append(
            ValidationCheck(
                rule_code="ARITHMETIC_CONSISTENCY",
                rule_name="Subtotal, Tax & Total Arithmetic",
                category="ARITHMETIC",
                severity="FAIL",
                expected_value=f"Variance <= ${arith_tol:.2f}",
                actual_value="; ".join(arith_errors),
                message="Arithmetic discrepancy detected: " + "; ".join(arith_errors),
                details={"errors": arith_errors},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="ARITHMETIC_CONSISTENCY",
                rule_name="Subtotal, Tax & Total Arithmetic",
                category="ARITHMETIC",
                severity="PASS",
                expected_value=f"Variance <= ${arith_tol:.2f}",
                actual_value=f"${extracted.total_amount:,.2f}" if extracted.total_amount is not None else "N/A",
                message="Line items, subtotal, tax, and invoice total reconcile within tolerance.",
            )
        )

    # 5. Extraction confidence & uncertainty flags
    conf = extracted.extraction_confidence
    critical_flags = [
        f
        for f in extracted.uncertainty_flags
        if any(k in f.lower() for k in ("missing", "ambiguous", "not provided", "failed", "unreadable"))
    ]
    if conf < settings.min_extraction_confidence or critical_flags:
        checks.append(
            ValidationCheck(
                rule_code="EXTRACTION_CONFIDENCE",
                rule_name="AI Extraction Confidence & Uncertainty",
                category="SCHEMA",
                severity="FAIL" if conf < settings.min_extraction_confidence else "WARNING",
                expected_value=f"Confidence >= {settings.min_extraction_confidence:.2f}, no critical uncertainty",
                actual_value=f"Confidence {conf:.2f}" + (f" | {len(extracted.uncertainty_flags)} flag(s)" if extracted.uncertainty_flags else ""),
                message=(
                    f"Extraction confidence ({conf:.2f}) or uncertainty flags require human review: "
                    + ("; ".join(extracted.uncertainty_flags) if extracted.uncertainty_flags else "low confidence")
                ),
                details={"confidence": conf, "uncertainty_flags": extracted.uncertainty_flags, "ocr_used": ocr_used, "ocr_confidence": ocr_confidence},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="EXTRACTION_CONFIDENCE",
                rule_name="AI Extraction Confidence & Uncertainty",
                category="SCHEMA",
                severity="PASS",
                expected_value=f"Confidence >= {settings.min_extraction_confidence:.2f}",
                actual_value=f"{conf:.2f}" + (f" (OCR {ocr_confidence:.2f})" if ocr_used and ocr_confidence else ""),
                message="Structured extraction confidence meets threshold with no critical ambiguity.",
            )
        )

    return checks


def verify_vendor(extracted: LLMExtractedInvoice, db: Session) -> Tuple[Optional[Vendor], List[ValidationCheck]]:
    """Stage 5: VENDOR_VERIFICATION — lookup by tax ID or normalized name/aliases and check active status."""
    checks: List[ValidationCheck] = []
    vendors = db.query(Vendor).all()

    matched_vendor: Optional[Vendor] = None
    match_method = "none"

    if extracted.vendor_tax_id:
        norm_tax = extracted.vendor_tax_id.strip().upper()
        for v in vendors:
            if v.tax_id.strip().upper() == norm_tax:
                matched_vendor = v
                match_method = "tax_id"
                break

    if matched_vendor is None and extracted.vendor_name:
        norm_name = _normalize_text(extracted.vendor_name)
        for v in vendors:
            candidates = [v.name] + json.loads(v.aliases_json or "[]")
            for cand in candidates:
                norm_cand = _normalize_text(cand)
                if norm_name == norm_cand or (norm_name and (norm_name in norm_cand or norm_cand in norm_name)):
                    matched_vendor = v
                    match_method = "name_or_alias"
                    break
            if matched_vendor:
                break

    if matched_vendor is None:
        checks.append(
            ValidationCheck(
                rule_code="VENDOR_EXISTS",
                rule_name="Approved Vendor Lookup",
                category="VENDOR",
                severity="FAIL",
                expected_value="Registered vendor in procurement master",
                actual_value=extracted.vendor_name or "missing",
                message=f"Vendor '{extracted.vendor_name or 'Unknown'}' could not be matched to an approved vendor record.",
            )
        )
        return None, checks

    checks.append(
        ValidationCheck(
            rule_code="VENDOR_EXISTS",
            rule_name="Approved Vendor Lookup",
            category="VENDOR",
            severity="PASS",
            expected_value="Registered vendor",
            actual_value=f"{matched_vendor.name} ({matched_vendor.vendor_code})",
            message=f"Vendor matched via {match_method} to {matched_vendor.name} ({matched_vendor.vendor_code}).",
        )
    )

    if matched_vendor.status != "ACTIVE":
        is_suspended = matched_vendor.status == "SUSPENDED"
        checks.append(
            ValidationCheck(
                rule_code="VENDOR_STATUS",
                rule_name="Vendor Compliance Status",
                category="VENDOR",
                severity="FAIL",
                expected_value="ACTIVE",
                actual_value=matched_vendor.status,
                message=f"Vendor {matched_vendor.vendor_code} is currently '{matched_vendor.status}' and cannot be auto-approved.",
                details={"hard_reject": is_suspended, "vendor_status": matched_vendor.status},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="VENDOR_STATUS",
                rule_name="Vendor Compliance Status",
                category="VENDOR",
                severity="PASS",
                expected_value="ACTIVE",
                actual_value="ACTIVE",
                message=f"Vendor {matched_vendor.vendor_code} is ACTIVE and cleared for payment.",
            )
        )

    return matched_vendor, checks


def match_purchase_order(
    extracted: LLMExtractedInvoice,
    matched_vendor: Optional[Vendor],
    db: Session,
) -> Tuple[Optional[PurchaseOrder], List[ValidationCheck], List[LineItemComparisonOut]]:
    """Stage 6: PO_MATCHING — PO lookup, status, vendor consistency, currency, remaining balance & line-item matching."""
    checks: List[ValidationCheck] = []
    comparisons: List[LineItemComparisonOut] = []

    if not extracted.po_number or not extracted.po_number.strip():
        checks.append(
            ValidationCheck(
                rule_code="PO_EXISTS",
                rule_name="Purchase Order Reference",
                category="PO_MATCH",
                severity="FAIL",
                expected_value="Valid PO Number (e.g. PO-2026-XXXX)",
                actual_value="Missing",
                message="Invoice does not specify a Purchase Order (PO) number.",
            )
        )
        return None, checks, comparisons

    po_num = extracted.po_number.strip().upper()
    po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_num).first()
    if po is None:
        checks.append(
            ValidationCheck(
                rule_code="PO_EXISTS",
                rule_name="Purchase Order Reference",
                category="PO_MATCH",
                severity="FAIL",
                expected_value="Existing PO in procurement system",
                actual_value=po_num,
                message=f"Referenced PO '{po_num}' does not exist in the procurement database.",
            )
        )
        return None, checks, comparisons

    checks.append(
        ValidationCheck(
            rule_code="PO_EXISTS",
            rule_name="Purchase Order Reference",
            category="PO_MATCH",
            severity="PASS",
            expected_value="Existing PO",
            actual_value=po.po_number,
            message=f"Matched invoice reference to {po.po_number} ({po.department}).",
        )
    )

    # PO status check
    allowed_statuses = {"OPEN", "PARTIALLY_INVOICED"} if settings.allow_split_po_invoices else {"OPEN"}
    if po.status not in allowed_statuses:
        checks.append(
            ValidationCheck(
                rule_code="PO_STATUS",
                rule_name="Purchase Order Status",
                category="PO_MATCH",
                severity="FAIL",
                expected_value=", ".join(sorted(allowed_statuses)),
                actual_value=po.status,
                message=f"PO {po.po_number} has status '{po.status}' and cannot accept new invoices.",
                details={"hard_reject": po.status in {"CLOSED", "CANCELLED"}},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="PO_STATUS",
                rule_name="Purchase Order Status",
                category="PO_MATCH",
                severity="PASS",
                expected_value=", ".join(sorted(allowed_statuses)),
                actual_value=po.status,
                message=f"PO {po.po_number} status is '{po.status}'.",
            )
        )

    # Vendor-to-PO consistency
    if matched_vendor is not None:
        if po.vendor_id != matched_vendor.id:
            po_vendor = po.vendor.name if po.vendor else f"vendor_id={po.vendor_id}"
            checks.append(
                ValidationCheck(
                    rule_code="VENDOR_PO_CONSISTENCY",
                    rule_name="Vendor-to-PO Ownership",
                    category="PO_MATCH",
                    severity="FAIL",
                    expected_value=po_vendor,
                    actual_value=matched_vendor.name,
                    message=f"PO {po.po_number} belongs to '{po_vendor}', not '{matched_vendor.name}'.",
                )
            )
        else:
            checks.append(
                ValidationCheck(
                    rule_code="VENDOR_PO_CONSISTENCY",
                    rule_name="Vendor-to-PO Ownership",
                    category="PO_MATCH",
                    severity="PASS",
                    expected_value=matched_vendor.name,
                    actual_value=matched_vendor.name,
                    message=f"Invoice vendor matches PO {po.po_number} owner ({matched_vendor.name}).",
                )
            )

    # Currency consistency
    inv_currency = (extracted.currency or (matched_vendor.default_currency if matched_vendor else "") or "").upper()
    if not inv_currency or inv_currency != po.currency.upper():
        checks.append(
            ValidationCheck(
                rule_code="CURRENCY_CONSISTENCY",
                rule_name="Currency Consistency",
                category="PO_MATCH",
                severity="FAIL",
                expected_value=po.currency,
                actual_value=inv_currency or "Missing",
                message=f"Invoice currency '{inv_currency or 'missing'}' does not match PO currency '{po.currency}'.",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="CURRENCY_CONSISTENCY",
                rule_name="Currency Consistency",
                category="PO_MATCH",
                severity="PASS",
                expected_value=po.currency,
                actual_value=inv_currency,
                message=f"Currency '{inv_currency}' matches PO currency.",
            )
        )

    # PO amount & remaining balance + tolerance
    if extracted.total_amount is not None:
        remaining = round(po.remaining_amount, 2)
        overage = round(extracted.total_amount - remaining, 2)
        overage_pct = round((overage / remaining) * 100.0, 2) if remaining > 0 else (100.0 if overage > 0 else 0.0)

        if overage <= 0:
            checks.append(
                ValidationCheck(
                    rule_code="PO_AMOUNT_BALANCE",
                    rule_name="PO Amount & Remaining Balance",
                    category="PO_MATCH",
                    severity="PASS",
                    expected_value=f"<= ${remaining:,.2f} {po.currency}",
                    actual_value=f"${extracted.total_amount:,.2f} {po.currency}",
                    message=f"Invoice total (${extracted.total_amount:,.2f}) is within remaining PO balance (${remaining:,.2f}).",
                    details={"remaining_amount": remaining, "overage_amount": 0.0, "overage_percent": 0.0},
                )
            )
        elif overage_pct <= settings.amount_tolerance_percent and overage <= settings.amount_tolerance_absolute:
            checks.append(
                ValidationCheck(
                    rule_code="PO_AMOUNT_BALANCE",
                    rule_name="PO Amount & Remaining Balance",
                    category="PO_MATCH",
                    severity="WARNING",
                    expected_value=f"<= ${remaining:,.2f} (+{settings.amount_tolerance_percent}% / ${settings.amount_tolerance_absolute:.2f} tol.)",
                    actual_value=f"${extracted.total_amount:,.2f} (+${overage:,.2f} / +{overage_pct:.2f}%)",
                    message=(
                        f"Invoice exceeds remaining PO balance by ${overage:,.2f} ({overage_pct:.2f}%), "
                        "which is within configured AP tolerance."
                    ),
                    details={"remaining_amount": remaining, "overage_amount": overage, "overage_percent": overage_pct},
                )
            )
        else:
            hard_reject = overage_pct > settings.hard_reject_overage_percent
            checks.append(
                ValidationCheck(
                    rule_code="PO_AMOUNT_BALANCE",
                    rule_name="PO Amount & Remaining Balance",
                    category="PO_MATCH",
                    severity="FAIL",
                    expected_value=f"<= ${remaining:,.2f} (+{settings.amount_tolerance_percent}% / ${settings.amount_tolerance_absolute:.2f} tol.)",
                    actual_value=f"${extracted.total_amount:,.2f} (+${overage:,.2f} / +{overage_pct:.2f}%)",
                    message=(
                        f"Invoice total (${extracted.total_amount:,.2f}) exceeds remaining PO balance (${remaining:,.2f}) "
                        f"by ${overage:,.2f} ({overage_pct:.2f}%), breaching tolerance "
                        f"({settings.amount_tolerance_percent}% / ${settings.amount_tolerance_absolute:.2f})."
                    ),
                    details={
                        "remaining_amount": remaining,
                        "overage_amount": overage,
                        "overage_percent": overage_pct,
                        "hard_reject": hard_reject,
                    },
                )
            )

    # Line-item matching
    po_items = list(po.line_items)
    line_issues: List[str] = []

    if not extracted.line_items:
        line_issues.append("No itemized line items extracted from invoice to reconcile against PO lines.")
    else:
        for idx, inv_li in enumerate(extracted.line_items, start=1):
            inv_sku = (inv_li.sku or "").strip().upper()
            inv_desc_norm = _normalize_text(inv_li.description)

            matched_po_li = None
            if inv_sku:
                for p_li in po_items:
                    if (p_li.sku or "").strip().upper() == inv_sku:
                        matched_po_li = p_li
                        break

            if matched_po_li is None and inv_desc_norm:
                inv_tokens = set(inv_desc_norm.split())
                best_score = 0.0
                for p_li in po_items:
                    po_tokens = set(_normalize_text(p_li.description).split())
                    if not po_tokens:
                        continue
                    overlap = len(inv_tokens & po_tokens) / max(len(inv_tokens | po_tokens), 1)
                    if overlap > best_score and overlap >= 0.45:
                        best_score = overlap
                        matched_po_li = p_li

            if matched_po_li is None:
                line_issues.append(f"Line {idx} ('{inv_li.description}') did not match any PO line item.")
                comparisons.append(
                    LineItemComparisonOut(
                        invoice_line_number=idx,
                        invoice_description=inv_li.description,
                        invoice_sku=inv_li.sku,
                        invoice_quantity=inv_li.quantity,
                        invoice_unit_price=inv_li.unit_price,
                        invoice_line_total=inv_li.line_total,
                        match_status="UNMATCHED",
                        notes="No matching SKU or description found on PO.",
                    )
                )
                continue

            rem_qty = round(matched_po_li.quantity - matched_po_li.invoiced_quantity, 4)
            qty_ok = inv_li.quantity is not None and inv_li.quantity <= (rem_qty + 1e-6)

            price_ok = True
            if inv_li.unit_price is not None and matched_po_li.unit_price > 0:
                price_diff_pct = abs(inv_li.unit_price - matched_po_li.unit_price) / matched_po_li.unit_price * 100.0
                price_ok = price_diff_pct <= settings.line_item_price_tolerance_percent

            if not qty_ok:
                status = "QTY_EXCEEDED"
                note = f"Invoiced qty ({inv_li.quantity}) exceeds remaining PO qty ({rem_qty:g})."
                line_issues.append(f"Line {idx} ({matched_po_li.sku or matched_po_li.description}): {note}")
            elif not price_ok:
                status = "PRICE_VARIANCE"
                note = f"Unit price (${inv_li.unit_price:,.2f}) differs from PO unit price (${matched_po_li.unit_price:,.2f})."
                line_issues.append(f"Line {idx} ({matched_po_li.sku or matched_po_li.description}): {note}")
            else:
                status = "MATCHED"
                note = "Matched PO SKU, unit price, and remaining quantity."

            comparisons.append(
                LineItemComparisonOut(
                    invoice_line_number=idx,
                    invoice_description=inv_li.description,
                    invoice_sku=inv_li.sku,
                    invoice_quantity=inv_li.quantity,
                    invoice_unit_price=inv_li.unit_price,
                    invoice_line_total=inv_li.line_total,
                    matched_po_line_number=matched_po_li.line_number,
                    po_sku=matched_po_li.sku,
                    po_description=matched_po_li.description,
                    po_quantity=matched_po_li.quantity,
                    po_remaining_quantity=rem_qty,
                    po_unit_price=matched_po_li.unit_price,
                    po_line_total=matched_po_li.line_total,
                    match_status=status,
                    notes=note,
                )
            )

    if line_issues:
        checks.append(
            ValidationCheck(
                rule_code="PO_LINE_ITEM_MATCH",
                rule_name="PO Line-Item Reconciliation",
                category="LINE_ITEM",
                severity="FAIL",
                expected_value="All invoice lines match PO lines (qty & unit price)",
                actual_value=f"{len(line_issues)} discrepancy(s)",
                message=" ".join(line_issues),
                details={"issues": line_issues},
            )
        )
    else:
        checks.append(
            ValidationCheck(
                rule_code="PO_LINE_ITEM_MATCH",
                rule_name="PO Line-Item Reconciliation",
                category="LINE_ITEM",
                severity="PASS",
                expected_value=f"{len(extracted.line_items)} line(s) matched",
                actual_value=f"{len(extracted.line_items)} / {len(extracted.line_items)} matched",
                message="All invoice line items matched PO line items in SKU, quantity, and unit price.",
            )
        )

    return po, checks, comparisons


def check_duplicates(
    extracted: LLMExtractedInvoice,
    matched_vendor: Optional[Vendor],
    *,
    current_run_id: str,
    file_hash: str,
    db: Session,
) -> Tuple[bool, Optional[str], List[Dict[str, Any]], List[ValidationCheck]]:
    """Stage 7: DUPLICATE_CHECK — detects duplicate PDF hash or duplicate (vendor + invoice_number) against prior active runs."""
    prior_runs = (
        db.query(InvoiceProcessingRun)
        .filter(
            InvoiceProcessingRun.id != current_run_id,
            InvoiceProcessingRun.status == "COMPLETED",
            InvoiceProcessingRun.decision.in_(["APPROVED", "REVIEW_REQUIRED"]),
        )
        .all()
    )

    matches: List[Dict[str, Any]] = []
    inv_num_norm = (extracted.invoice_number or "").strip().upper()
    vendor_norm = _normalize_text(matched_vendor.name if matched_vendor else extracted.vendor_name)

    for run in prior_runs:
        reasons: List[str] = []
        if file_hash and run.file_hash == file_hash:
            reasons.append("EXACT_FILE_HASH")

        prior_data: Optional[ExtractedInvoiceData] = run.extracted_data
        if inv_num_norm and prior_data and prior_data.invoice_number:
            prior_inv_norm = prior_data.invoice_number.strip().upper()
            if prior_inv_norm == inv_num_norm:
                same_vendor = False
                if matched_vendor and run.matched_vendor_id == matched_vendor.id:
                    same_vendor = True
                elif vendor_norm and _normalize_text(prior_data.vendor_name) == vendor_norm:
                    same_vendor = True
                if same_vendor:
                    reasons.append("VENDOR_AND_INVOICE_NUMBER")

        if reasons:
            matches.append(
                {
                    "run_id": run.id,
                    "filename": run.filename,
                    "prior_decision": run.decision,
                    "prior_created_at": run.created_at.isoformat() if run.created_at else None,
                    "invoice_number": prior_data.invoice_number if prior_data else None,
                    "total_amount": prior_data.total_amount if prior_data else None,
                    "match_reasons": reasons,
                }
            )

    if matches:
        first = matches[0]
        checks = [
            ValidationCheck(
                rule_code="DUPLICATE_INVOICE",
                rule_name="Duplicate Invoice Detection",
                category="DUPLICATE",
                severity="FAIL",
                expected_value="Unique invoice submission",
                actual_value=f"Matches run {first['run_id']} ({', '.join(first['match_reasons'])})",
                message=(
                    f"Duplicate invoice detected: matches prior run {first['run_id']} "
                    f"(Invoice {first.get('invoice_number')}, decision {first['prior_decision']}) "
                    f"via {', '.join(first['match_reasons'])}."
                ),
                details={"hard_reject": True, "matches": matches},
            )
        ]
        return True, first["run_id"], matches, checks

    checks = [
        ValidationCheck(
            rule_code="DUPLICATE_INVOICE",
            rule_name="Duplicate Invoice Detection",
            category="DUPLICATE",
            severity="PASS",
            expected_value="No prior matching invoice",
            actual_value="Unique",
            message="No duplicate file hash or vendor + invoice number found in historical runs.",
        )
    ]
    return False, None, [], checks
