from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import PurchaseOrder, Vendor
from app.sample_generator import SAMPLE_SPECS
from app.schemas import PurchaseOrderOut, RulesConfigOut, SampleInvoiceOut, VendorOut
from app.seed import seed_database
from app.services.workflow_runner import serialize_po, serialize_vendor

router = APIRouter(prefix="/api", tags=["procurement"])


@router.get("/vendors", response_model=List[VendorOut])
def list_vendors(db: Session = Depends(get_db)):
    vendors = db.query(Vendor).order_by(Vendor.vendor_code).all()
    return [serialize_vendor(v) for v in vendors]


@router.get("/purchase-orders", response_model=List[PurchaseOrderOut])
def list_purchase_orders(db: Session = Depends(get_db)):
    pos = (
        db.query(PurchaseOrder)
        .options(joinedload(PurchaseOrder.vendor), joinedload(PurchaseOrder.line_items))
        .order_by(PurchaseOrder.po_number)
        .all()
    )
    return [serialize_po(po) for po in pos]


@router.get("/samples", response_model=List[SampleInvoiceOut])
def list_samples():
    return [
        SampleInvoiceOut(
            key=s.key,
            title=s.title,
            scenario=s.scenario,
            expected_decision=s.expected_decision,
            filename=s.filename,
            description=s.description,
            highlights=s.highlights,
        )
        for s in SAMPLE_SPECS
    ]


@router.get("/rules", response_model=RulesConfigOut)
def get_rules_config():
    return RulesConfigOut(
        amount_tolerance_percent=settings.amount_tolerance_percent,
        amount_tolerance_absolute=settings.amount_tolerance_absolute,
        hard_reject_overage_percent=settings.hard_reject_overage_percent,
        arithmetic_tolerance=settings.arithmetic_tolerance,
        line_item_price_tolerance_percent=settings.line_item_price_tolerance_percent,
        min_extraction_confidence=settings.min_extraction_confidence,
        allow_split_po_invoices=settings.allow_split_po_invoices,
        llm_provider=settings.llm_provider,
        llm_allow_local_fallback=settings.llm_allow_local_fallback,
    )


@router.post("/demo/reset")
def reset_demo_data(db: Session = Depends(get_db)):
    seed_database(db, force_reset_demo=True)
    return {"status": "reset_complete"}
