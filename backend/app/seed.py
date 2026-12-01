from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models import (
    ExtractedInvoiceData,
    InvoiceProcessingRun,
    POLineItem,
    PurchaseOrder,
    StageExecutionLog,
    ValidationResult,
    Vendor,
)
from app.schemas import WORKFLOW_STAGES


SEED_VENDORS = [
    {
        "vendor_code": "VND-1001",
        "name": "Northstar Office Supplies Inc.",
        "aliases": ["Northstar Office Supplies", "Northstar Supplies"],
        "tax_id": "US-EIN-84-2910441",
        "status": "ACTIVE",
        "default_currency": "USD",
        "payment_terms": "NET_30",
        "contact_email": "billing@northstaroffice.example.com",
    },
    {
        "vendor_code": "VND-1002",
        "name": "Apex Cloud Infrastructure Ltd.",
        "aliases": ["Apex Cloud", "Apex Cloud Infrastructure"],
        "tax_id": "US-EIN-91-4402819",
        "status": "ACTIVE",
        "default_currency": "USD",
        "payment_terms": "NET_30",
        "contact_email": "ar@apexcloud.example.com",
    },
    {
        "vendor_code": "VND-1003",
        "name": "Meridian Logistics & Freight LLC",
        "aliases": ["Meridian Logistics", "Meridian Freight"],
        "tax_id": "US-EIN-73-5120987",
        "status": "ACTIVE",
        "default_currency": "USD",
        "payment_terms": "NET_45",
        "contact_email": "invoices@meridianfreight.example.com",
    },
    {
        "vendor_code": "VND-1004",
        "name": "Vanguard Security Systems Corp.",
        "aliases": ["Vanguard Security", "Vanguard Security Systems"],
        "tax_id": "US-EIN-62-8831094",
        "status": "ACTIVE",
        "default_currency": "USD",
        "payment_terms": "NET_30",
        "contact_email": "accounts@vanguardsec.example.com",
    },
    {
        "vendor_code": "VND-1005",
        "name": "Solstice Industrial Hardware Co.",
        "aliases": ["Solstice Industrial", "Solstice Hardware"],
        "tax_id": "US-EIN-55-1903421",
        "status": "ON_HOLD",
        "default_currency": "USD",
        "payment_terms": "NET_15",
        "contact_email": "finance@solsticeind.example.com",
    },
]

SEED_PURCHASE_ORDERS = [
    {
        "po_number": "PO-2026-1001",
        "vendor_code": "VND-1001",
        "currency": "USD",
        "total_amount": 4212.00,
        "invoiced_amount": 0.00,
        "remaining_amount": 4212.00,
        "status": "OPEN",
        "issue_date": "2026-10-15",
        "department": "Workplace Operations",
        "notes": "Q4 ergonomic workstations & conference room hardware",
        "line_items": [
            {
                "line_number": 1,
                "sku": "NS-CHAIR-PRO",
                "description": "Ergonomic Mesh Task Chair Pro",
                "quantity": 6.0,
                "unit_price": 450.00,
                "line_total": 2700.00,
                "invoiced_quantity": 0.0,
            },
            {
                "line_number": 2,
                "sku": "NS-DOCK-USBC",
                "description": "Dual-4K USB-C Docking Station",
                "quantity": 6.0,
                "unit_price": 200.00,
                "line_total": 1200.00,
                "invoiced_quantity": 0.0,
            },
        ],
    },
    {
        "po_number": "PO-2026-1002",
        "vendor_code": "VND-1002",
        "currency": "USD",
        "total_amount": 13500.00,
        "invoiced_amount": 6750.00,
        "remaining_amount": 6750.00,
        "status": "PARTIALLY_INVOICED",
        "issue_date": "2026-10-01",
        "department": "Platform Engineering",
        "notes": "Q4 Kubernetes cluster & managed observability reservation (2 monthly tranches)",
        "line_items": [
            {
                "line_number": 1,
                "sku": "APX-K8S-NODE",
                "description": "Managed Kubernetes Compute Cluster (Monthly)",
                "quantity": 2.0,
                "unit_price": 4500.00,
                "line_total": 9000.00,
                "invoiced_quantity": 1.0,
            },
            {
                "line_number": 2,
                "sku": "APX-OBS-TIER2",
                "description": "Enterprise Telemetry & Log Retention Pack",
                "quantity": 2.0,
                "unit_price": 1750.00,
                "line_total": 3500.00,
                "invoiced_quantity": 1.0,
            },
        ],
    },
    {
        "po_number": "PO-2026-1003",
        "vendor_code": "VND-1003",
        "currency": "USD",
        "total_amount": 3132.00,
        "invoiced_amount": 0.00,
        "remaining_amount": 3132.00,
        "status": "OPEN",
        "issue_date": "2026-11-02",
        "department": "Supply Chain",
        "notes": "Regional distribution center pallet transport",
        "line_items": [
            {
                "line_number": 1,
                "sku": "MLF-PALLET-STD",
                "description": "Temperature-Controlled Freight Pallet Transit",
                "quantity": 12.0,
                "unit_price": 185.00,
                "line_total": 2220.00,
                "invoiced_quantity": 0.0,
            },
            {
                "line_number": 2,
                "sku": "MLF-CUSTOMS-CLR",
                "description": "Bonded Customs Clearance & Handling",
                "quantity": 4.0,
                "unit_price": 170.00,
                "line_total": 680.00,
                "invoiced_quantity": 0.0,
            },
        ],
    },
    {
        "po_number": "PO-2026-1004",
        "vendor_code": "VND-1004",
        "currency": "USD",
        "total_amount": 5400.00,
        "invoiced_amount": 0.00,
        "remaining_amount": 5400.00,
        "status": "OPEN",
        "issue_date": "2026-11-05",
        "department": "Corporate Security",
        "notes": "Annual SOC2 penetration test and badge access hardware",
        "line_items": [
            {
                "line_number": 1,
                "sku": "VGS-AUDIT-SOC2",
                "description": "Annual Penetration Test & Security Assessment",
                "quantity": 1.0,
                "unit_price": 3800.00,
                "line_total": 3800.00,
                "invoiced_quantity": 0.0,
            },
            {
                "line_number": 2,
                "sku": "VGS-READER-NFC",
                "description": "NFC Smart Door Access Controller",
                "quantity": 4.0,
                "unit_price": 300.00,
                "line_total": 1200.00,
                "invoiced_quantity": 0.0,
            },
        ],
    },
    {
        "po_number": "PO-2026-1005",
        "vendor_code": "VND-1005",
        "currency": "USD",
        "total_amount": 2160.00,
        "invoiced_amount": 0.00,
        "remaining_amount": 2160.00,
        "status": "OPEN",
        "issue_date": "2026-10-28",
        "department": "Facilities",
        "notes": "Warehouse safety sensor kit (vendor currently under compliance review)",
        "line_items": [
            {
                "line_number": 1,
                "sku": "SIH-SENS-KIT",
                "description": "Industrial Thermal Sensor Kit",
                "quantity": 10.0,
                "unit_price": 200.00,
                "line_total": 2000.00,
                "invoiced_quantity": 0.0,
            },
        ],
    },
]


def seed_database(db: Session, force_reset_demo: bool = False) -> None:
    if force_reset_demo:
        db.query(ValidationResult).delete()
        db.query(StageExecutionLog).delete()
        db.query(ExtractedInvoiceData).delete()
        db.query(InvoiceProcessingRun).delete()
        db.query(POLineItem).delete()
        db.query(PurchaseOrder).delete()
        db.query(Vendor).delete()
        db.commit()

    vendor_by_code = {v.vendor_code: v for v in db.query(Vendor).all()}
    for v_data in SEED_VENDORS:
        if v_data["vendor_code"] not in vendor_by_code:
            vendor = Vendor(
                vendor_code=v_data["vendor_code"],
                name=v_data["name"],
                aliases_json=json.dumps(v_data["aliases"]),
                tax_id=v_data["tax_id"],
                status=v_data["status"],
                default_currency=v_data["default_currency"],
                payment_terms=v_data["payment_terms"],
                contact_email=v_data["contact_email"],
            )
            db.add(vendor)
            db.flush()
            vendor_by_code[vendor.vendor_code] = vendor

    po_by_number = {p.po_number: p for p in db.query(PurchaseOrder).all()}
    for po_data in SEED_PURCHASE_ORDERS:
        if po_data["po_number"] not in po_by_number:
            vendor = vendor_by_code[po_data["vendor_code"]]
            po = PurchaseOrder(
                po_number=po_data["po_number"],
                vendor_id=vendor.id,
                currency=po_data["currency"],
                total_amount=po_data["total_amount"],
                invoiced_amount=po_data["invoiced_amount"],
                remaining_amount=po_data["remaining_amount"],
                status=po_data["status"],
                issue_date=po_data["issue_date"],
                department=po_data["department"],
                notes=po_data["notes"],
            )
            db.add(po)
            db.flush()
            for item in po_data["line_items"]:
                db.add(
                    POLineItem(
                        po_id=po.id,
                        line_number=item["line_number"],
                        sku=item["sku"],
                        description=item["description"],
                        quantity=item["quantity"],
                        unit_price=item["unit_price"],
                        line_total=item["line_total"],
                        invoiced_quantity=item["invoiced_quantity"],
                    )
                )
            po_by_number[po.po_number] = po

    # Seed one historical APPROVED run so duplicate detection works immediately out of the box
    baseline_run_id = "run-baseline-inv-2026-0891"
    existing_baseline = db.query(InvoiceProcessingRun).filter_by(id=baseline_run_id).first()
    if not existing_baseline:
        apex_vendor = vendor_by_code["VND-1002"]
        po_1002 = po_by_number["PO-2026-1002"]
        seed_time = datetime(2026, 11, 10, 14, 22, 0, tzinfo=timezone.utc)
        synthetic_hash = hashlib.sha256(b"INV-2026-0891|Apex Cloud Infrastructure Ltd.|6750.00").hexdigest()

        run = InvoiceProcessingRun(
            id=baseline_run_id,
            filename="INV-2026-0891_ApexCloud_Oct.pdf",
            file_path="samples/invoice_duplicate_apex.pdf",
            file_hash=synthetic_hash,
            file_size_bytes=48210,
            status="COMPLETED",
            decision="APPROVED",
            decision_summary=(
                "Approved: Invoice INV-2026-0891 ($6,750.00 USD) from Apex Cloud Infrastructure Ltd. "
                "matched PO-2026-1002 (Tranche 1 of 2) with all validations passing."
            ),
            decision_reasons_json=json.dumps(
                [
                    "All required header fields and arithmetic checks passed ($6,250.00 subtotal + $500.00 tax = $6,750.00).",
                    "Vendor Apex Cloud Infrastructure Ltd. (VND-1002) is ACTIVE.",
                    "Invoice matched PO-2026-1002 within remaining balance.",
                    "No duplicate invoice detected.",
                ]
            ),
            recommended_action="Release payment per NET_30 terms; $6,750.00 remains open on PO-2026-1002.",
            matched_vendor_id=apex_vendor.id,
            matched_po_id=po_1002.id,
            is_duplicate=False,
            extraction_method="PYMUPDF_TEXT",
            page_count=1,
            llm_provider_used="seed_baseline",
            created_at=seed_time,
            completed_at=seed_time,
        )
        db.add(run)
        db.flush()

        line_items = [
            {
                "line_number": 1,
                "sku": "APX-K8S-NODE",
                "description": "Managed Kubernetes Compute Cluster (Monthly)",
                "quantity": 1.0,
                "unit_price": 4500.00,
                "line_total": 4500.00,
            },
            {
                "line_number": 2,
                "sku": "APX-OBS-TIER2",
                "description": "Enterprise Telemetry & Log Retention Pack",
                "quantity": 1.0,
                "unit_price": 1750.00,
                "line_total": 1750.00,
            },
        ]

        db.add(
            ExtractedInvoiceData(
                run_id=baseline_run_id,
                invoice_number="INV-2026-0891",
                invoice_date="2026-11-01",
                due_date="2026-12-01",
                vendor_name="Apex Cloud Infrastructure Ltd.",
                vendor_tax_id="US-EIN-91-4402819",
                po_number="PO-2026-1002",
                currency="USD",
                subtotal=6250.00,
                tax_amount=500.00,
                total_amount=6750.00,
                line_items_json=json.dumps(line_items),
                raw_text_preview="Apex Cloud Infrastructure Ltd. | Invoice INV-2026-0891 | PO-2026-1002 | Total $6,750.00",
                extraction_confidence=0.98,
                field_confidences_json=json.dumps(
                    {
                        "invoice_number": 0.99,
                        "invoice_date": 0.99,
                        "vendor_name": 0.99,
                        "po_number": 0.99,
                        "total_amount": 0.99,
                    }
                ),
                uncertainty_flags_json="[]",
                raw_llm_json=json.dumps({"source": "seeded_historical_tranche_1"}),
            )
        )

        for idx, stage in enumerate(WORKFLOW_STAGES, start=1):
            db.add(
                StageExecutionLog(
                    run_id=baseline_run_id,
                    stage_name=stage,
                    stage_order=idx,
                    status="COMPLETED",
                    started_at=seed_time,
                    ended_at=seed_time,
                    duration_ms=12,
                    output_json=json.dumps({"note": "Historical baseline run seeded for duplicate & split-PO validation"}),
                )
            )

        db.add(
            ValidationResult(
                run_id=baseline_run_id,
                rule_code="BASELINE_VERIFIED",
                rule_name="Historical Tranche 1 Baseline",
                category="PO_MATCH",
                severity="PASS",
                expected_value="<= $13,500.00",
                actual_value="$6,750.00",
                message="Historical baseline invoice approved against PO-2026-1002.",
            )
        )

    db.commit()
