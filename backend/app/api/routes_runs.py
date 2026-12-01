from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import SessionLocal, get_db
from app.models import InvoiceProcessingRun
from app.sample_generator import SAMPLE_SPECS, ensure_sample_pdfs
from app.schemas import DashboardStatsOut, RunDetailOut, RunSummaryOut
from app.services.workflow_runner import (
    event_bus,
    execute_workflow,
    initialize_run_record,
    load_run_with_relations,
    serialize_run_detail,
    serialize_run_summary,
)

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/dashboard", response_model=DashboardStatsOut)
def get_dashboard(db: Session = Depends(get_db)):
    runs = (
        db.query(InvoiceProcessingRun)
        .options(
            joinedload(InvoiceProcessingRun.extracted_data),
            joinedload(InvoiceProcessingRun.matched_vendor),
            joinedload(InvoiceProcessingRun.matched_po),
        )
        .order_by(desc(InvoiceProcessingRun.created_at))
        .all()
    )

    approved_amount = 0.0
    for r in runs:
        if r.decision == "APPROVED" and r.extracted_data and r.extracted_data.total_amount:
            approved_amount += r.extracted_data.total_amount

    return DashboardStatsOut(
        total_runs=len(runs),
        approved_count=sum(1 for r in runs if r.decision == "APPROVED"),
        review_required_count=sum(1 for r in runs if r.decision == "REVIEW_REQUIRED"),
        rejected_count=sum(1 for r in runs if r.decision == "REJECTED"),
        processing_count=sum(1 for r in runs if r.status in {"QUEUED", "PROCESSING"}),
        failed_count=sum(1 for r in runs if r.status == "FAILED"),
        total_approved_amount=round(approved_amount, 2),
        recent_runs=[serialize_run_summary(r) for r in runs[:10]],
    )


@router.get("/runs", response_model=List[RunSummaryOut])
def list_runs(
    decision: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(InvoiceProcessingRun)
        .options(
            joinedload(InvoiceProcessingRun.extracted_data),
            joinedload(InvoiceProcessingRun.matched_vendor),
            joinedload(InvoiceProcessingRun.matched_po),
        )
        .order_by(desc(InvoiceProcessingRun.created_at))
        .all()
    )

    results = [serialize_run_summary(r) for r in runs]
    if decision and decision.upper() != "ALL":
        results = [r for r in results if r.decision == decision.upper()]
    if status and status.upper() != "ALL":
        results = [r for r in results if r.status == status.upper()]
    if search and search.strip():
        q = search.strip().lower()
        results = [
            r
            for r in results
            if q in (r.filename or "").lower()
            or q in (r.invoice_number or "").lower()
            or q in (r.vendor_name or "").lower()
            or q in (r.po_number or "").lower()
            or q in r.id.lower()
        ]
    return results


@router.post("/runs/upload", response_model=RunDetailOut)
async def upload_and_process_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    llm_provider: Optional[str] = Form(default=None),
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    if not file.filename.lower().endswith(".pdf") and file.content_type not in {
        "application/pdf",
        "application/octet-stream",
    }:
        raise HTTPException(status_code=400, detail="Only PDF files (.pdf) are supported.")

    content = await file.read()
    max_bytes = settings.upload_max_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.upload_max_mb} MB.",
        )

    settings.ensure_directories()
    run_id = f"run-{uuid.uuid4().hex[:12]}"
    safe_name = Path(file.filename).name
    dest_path = settings.uploads_dir / f"{run_id}_{safe_name}"
    dest_path.write_bytes(content)

    file_hash = hashlib.sha256(content).hexdigest()
    run = initialize_run_record(
        db,
        run_id=run_id,
        filename=safe_name,
        file_path=str(dest_path),
        file_hash=file_hash,
        file_size_bytes=len(content),
    )

    if sync:
        execute_workflow(run_id, override_provider=llm_provider)
        db.expire_all()
        run = load_run_with_relations(db, run_id)  # type: ignore[assignment]
    else:
        background_tasks.add_task(execute_workflow, run_id, llm_provider)

    return serialize_run_detail(run)


@router.post("/runs/demo/{sample_key}", response_model=RunDetailOut)
def run_demo_invoice(
    sample_key: str,
    background_tasks: BackgroundTasks,
    llm_provider: Optional[str] = Query(default=None),
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    spec_map = {s.key: s for s in SAMPLE_SPECS}
    if sample_key not in spec_map:
        raise HTTPException(status_code=404, detail=f"Unknown sample key '{sample_key}'.")

    sample_paths = ensure_sample_pdfs()
    src_path = sample_paths[sample_key]
    content = src_path.read_bytes()

    run_id = f"run-{uuid.uuid4().hex[:12]}"
    dest_path = settings.uploads_dir / f"{run_id}_{src_path.name}"
    shutil.copy2(src_path, dest_path)

    file_hash = hashlib.sha256(content).hexdigest()
    run = initialize_run_record(
        db,
        run_id=run_id,
        filename=src_path.name,
        file_path=str(dest_path),
        file_hash=file_hash,
        file_size_bytes=len(content),
    )

    if sync:
        execute_workflow(run_id, override_provider=llm_provider)
        db.expire_all()
        run = load_run_with_relations(db, run_id)  # type: ignore[assignment]
    else:
        background_tasks.add_task(execute_workflow, run_id, llm_provider)

    return serialize_run_detail(run)


@router.get("/runs/{run_id}", response_model=RunDetailOut)
def get_run_detail(run_id: str, db: Session = Depends(get_db)):
    run = load_run_with_relations(db, run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    return serialize_run_detail(run)


@router.get("/runs/{run_id}/pdf")
def get_run_pdf(run_id: str, db: Session = Depends(get_db)):
    run = db.query(InvoiceProcessingRun).filter(InvoiceProcessingRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    p = Path(run.file_path)
    if not p.is_absolute():
        p = settings.resolved_storage_dir / p
    if not p.exists():
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")
    return FileResponse(path=str(p), media_type="application/pdf", filename=run.filename)


@router.get("/runs/{run_id}/events")
async def stream_run_events(run_id: str, db: Session = Depends(get_db)):
    run = load_run_with_relations(db, run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    initial_payload = serialize_run_detail(run).model_dump(mode="json")
    already_finished = run.status in {"COMPLETED", "FAILED"}

    async def event_generator():
        yield f"event: snapshot\ndata: {json.dumps(initial_payload)}\n\n"
        if already_finished:
            return

        loop = asyncio.get_running_loop()
        queue = event_bus.subscribe(run_id, loop)
        try:
            # Re-check DB after subscribing to close any race window before subscribe
            with SessionLocal() as check_db:
                fresh = load_run_with_relations(check_db, run_id)
                if fresh and fresh.status in {"COMPLETED", "FAILED"}:
                    fresh_payload = serialize_run_detail(fresh).model_dump(mode="json")
                    yield f"event: run_completed\ndata: {json.dumps(fresh_payload)}\n\n"
                    return

            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                    if msg["event"] in {"run_completed", "run_failed"}:
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(run_id, loop, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
