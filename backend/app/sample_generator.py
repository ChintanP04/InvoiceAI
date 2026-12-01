from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pymupdf
from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from app.config import settings


@dataclass(frozen=True)
class SampleSpec:
    key: str
    title: str
    scenario: str
    expected_decision: str
    filename: str
    description: str
    highlights: List[str]


SAMPLE_SPECS: List[SampleSpec] = [
    SampleSpec(
        key="valid_happy_path",
        title="Northstar Office Supplies — Clean Match",
        scenario="Happy Path",
        expected_decision="APPROVED",
        filename="invoice_valid_northstar.pdf",
        description="Digital PDF matching PO-2026-1001 line items, vendor, currency, tax arithmetic, and remaining PO balance.",
        highlights=[
            "Machine-readable PDF (PyMuPDF)",
            "Exact 2-line match to PO-2026-1001",
            "Total $4,212.00 within open PO balance",
        ],
    ),
    SampleSpec(
        key="scanned_ocr",
        title="Meridian Logistics — Scanned Image PDF (OCR)",
        scenario="OCR Fallback",
        expected_decision="APPROVED",
        filename="invoice_scanned_meridian.pdf",
        description="Image-only scanned invoice (0 embedded text characters). Forces RapidOCR fallback before LLM extraction and PO-2026-1003 matching.",
        highlights=[
            "Zero selectable text layer -> OCR fallback triggered",
            "Matches Meridian Logistics & PO-2026-1003",
            "Total $3,132.00 approved after OCR verification",
        ],
    ),
    SampleSpec(
        key="over_po_tolerance",
        title="Vanguard Security — Exceeds PO Tolerance",
        scenario="Over-PO Variance",
        expected_decision="REVIEW_REQUIRED",
        filename="invoice_over_po_vanguard.pdf",
        description="Invoice for $6,048.00 against PO-2026-1004 ($5,400.00 remaining) — includes an unapproved +12% rush surcharge and extra unit.",
        highlights=[
            "12.0% over PO-2026-1004 remaining balance (tolerance: 2.0%)",
            "Unmatched / over-billed line-item variance detected",
            "Routed to REVIEW_REQUIRED for AP manager escalation",
        ],
    ),
    SampleSpec(
        key="missing_fields",
        title="Northstar — Missing Invoice # & Ambiguous Date",
        scenario="Incomplete / Ambiguous",
        expected_decision="REVIEW_REQUIRED",
        filename="invoice_missing_fields.pdf",
        description="Vendor submitted a draft invoice missing the Invoice Number, PO Number reference, and containing an ambiguous date ('TBD').",
        highlights=[
            "Missing required fields: invoice_number, po_number",
            "Invalid/ambiguous invoice_date ('TBD')",
            "Never auto-approved; flagged for vendor follow-up",
        ],
    ),
    SampleSpec(
        key="duplicate_invoice",
        title="Apex Cloud — Duplicate Invoice (INV-2026-0891)",
        scenario="Duplicate Detection",
        expected_decision="REJECTED",
        filename="invoice_duplicate_apex.pdf",
        description="Resubmission of INV-2026-0891 ($6,750.00) from Apex Cloud Infrastructure Ltd., already approved on 2026-11-10.",
        highlights=[
            "Matches historical approved run for Vendor + INV-2026-0891",
            "Hard-failure duplicate rule triggered",
            "Automatically REJECTED to prevent double payment",
        ],
    ),
    SampleSpec(
        key="split_po_tranche2",
        title="Apex Cloud — Split PO Tranche 2 (INV-2026-0944)",
        scenario="Partial / Split PO",
        expected_decision="APPROVED",
        filename="invoice_split_tranche2_apex.pdf",
        description="Second monthly tranche ($6,750.00) billing the remaining 50% balance of partially invoiced PO-2026-1002 ($13,500.00 total).",
        highlights=[
            "Unique invoice INV-2026-0944 against partially invoiced PO-2026-1002",
            "Validates against remaining PO balance ($6,750.00) & remaining qty",
            "Demonstrates split-PO billing support",
        ],
    ),
    SampleSpec(
        key="arithmetic_mismatch",
        title="Northstar — Arithmetic & Total Mismatch",
        scenario="Arithmetic Error",
        expected_decision="REVIEW_REQUIRED",
        filename="invoice_arithmetic_mismatch.pdf",
        description="Line items ($3,900.00) + tax ($312.00) equal $4,212.00, but the printed invoice total is $4,500.00 ($288.00 discrepancy).",
        highlights=[
            "Subtotal + tax ($4,212.00) != printed total ($4,500.00)",
            "Exceeds arithmetic tolerance ($0.05)",
            "Flagged for REVIEW_REQUIRED before payment",
        ],
    ),
    SampleSpec(
        key="unknown_vendor",
        title="Summit Peak Consulting — Unregistered Vendor",
        scenario="Unknown Vendor",
        expected_decision="REVIEW_REQUIRED",
        filename="invoice_unknown_vendor.pdf",
        description="Invoice from 'Summit Peak Consulting LLC', which is not present in the approved Vendor Master.",
        highlights=[
            "Vendor not found in approved Vendor Master",
            "PO-2026-1001 belongs to a different vendor",
            "Escalated to REVIEW_REQUIRED for vendor onboarding",
        ],
    ),
    SampleSpec(
        key="hard_reject_overage",
        title="Vanguard Security — Extreme Over-Billing (+40%)",
        scenario="Hard Reject Overage",
        expected_decision="REJECTED",
        filename="invoice_hard_reject_vanguard.pdf",
        description="Invoice for $7,560.00 against PO-2026-1004 ($5,400.00 remaining) — +40.0% overage exceeds the 25% hard-reject threshold.",
        highlights=[
            "+40.0% over PO-2026-1004 remaining balance",
            "Exceeds 25.0% hard-reject overage policy",
            "Automatically REJECTED without manual review",
        ],
    ),
]


def _draw_invoice_pdf_bytes(
    *,
    vendor_name: str,
    vendor_address: str,
    vendor_tax_id: str,
    invoice_number: Optional[str],
    invoice_date: Optional[str],
    due_date: Optional[str],
    po_number: Optional[str],
    currency: str,
    line_items: List[Tuple[str, str, float, float, float]],  # sku, desc, qty, unit_price, total
    subtotal: float,
    tax_rate_label: str,
    tax_amount: float,
    total_amount: float,
    notes: str = "",
) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    width, height = LETTER

    # Top accent bar
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(0, height - 1.15 * inch, width, 1.15 * inch, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(0.65 * inch, height - 0.58 * inch, vendor_name)
    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.drawString(0.65 * inch, height - 0.80 * inch, vendor_address)
    c.drawString(0.65 * inch, height - 0.96 * inch, f"Tax ID: {vendor_tax_id}")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(width - 0.65 * inch, height - 0.62 * inch, "INVOICE")

    # Metadata box
    y = height - 1.55 * inch
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(0.65 * inch, y, "BILL TO:")
    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(0.65 * inch, y - 16, "Zamp Corp — Accounts Payable")
    c.drawString(0.65 * inch, y - 31, "548 Market Street, Suite 4100")
    c.drawString(0.65 * inch, y - 46, "San Francisco, CA 94104")

    meta_x_label = 4.35 * inch
    meta_x_val = width - 0.65 * inch
    meta_rows = [
        ("Invoice Number:", invoice_number if invoice_number else "[NOT PROVIDED]"),
        ("Invoice Date:", invoice_date if invoice_date else "[MISSING]"),
        ("Due Date:", due_date if due_date else "[MISSING]"),
        ("PO Number:", po_number if po_number else "[NOT SPECIFIED]"),
        ("Currency:", currency),
    ]
    for idx, (lbl, val) in enumerate(meta_rows):
        row_y = y - idx * 16
        c.setFont("Helvetica-Bold", 9.5)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(meta_x_label, row_y, lbl)
        c.setFont("Helvetica-Bold" if idx in (0, 3) else "Helvetica", 9.5)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawRightString(meta_x_val, row_y, val)

    # Line items table header
    table_top = y - 110
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.rect(0.65 * inch, table_top - 4, width - 1.3 * inch, 22, fill=1, stroke=0)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.line(0.65 * inch, table_top - 4, width - 0.65 * inch, table_top - 4)

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(0.65 * inch, table_top + 3, "SKU")
    c.drawString(1.98 * inch, table_top + 3, "DESCRIPTION")
    c.drawRightString(5.30 * inch, table_top + 3, "QTY")
    c.drawRightString(6.35 * inch, table_top + 3, "UNIT PRICE")
    c.drawRightString(width - 0.75 * inch, table_top + 3, "LINE TOTAL")

    row_y = table_top - 24
    for idx, (sku, desc, qty, unit_price, line_total) in enumerate(line_items):
        c.setFont("Helvetica", 9.5)
        c.setFillColor(colors.HexColor("#334155"))
        c.drawString(0.65 * inch, row_y, sku)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(1.98 * inch, row_y, desc[:46])
        c.drawRightString(5.30 * inch, row_y, f"{qty:.1f}")
        c.drawRightString(6.35 * inch, row_y, f"${unit_price:,.2f}")
        c.drawRightString(width - 0.75 * inch, row_y, f"${line_total:,.2f}")
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.line(0.65 * inch, row_y - 8, width - 0.65 * inch, row_y - 8)
        row_y -= 26

    # Totals block
    totals_y = row_y - 22
    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(5.20 * inch, totals_y, "Subtotal:")
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawRightString(width - 0.75 * inch, totals_y, f"${subtotal:,.2f}")

    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(5.20 * inch, totals_y - 18, f"Tax ({tax_rate_label}):")
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawRightString(width - 0.75 * inch, totals_y - 18, f"${tax_amount:,.2f}")

    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.line(5.15 * inch, totals_y - 27, width - 0.65 * inch, totals_y - 27)

    c.setFont("Helvetica-Bold", 11.5)
    c.drawString(5.20 * inch, totals_y - 44, "Total Due:")
    c.drawRightString(width - 0.75 * inch, totals_y - 44, f"${total_amount:,.2f} {currency}")

    if notes:
        c.setFont("Helvetica-Bold", 9)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(0.65 * inch, totals_y - 85, "Remittance & Notes:")
        c.setFont("Helvetica", 9)
        c.drawString(0.65 * inch, totals_y - 100, notes)

    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#94A3B8"))
    c.drawString(0.65 * inch, 0.55 * inch, "Generated for InvoiceFlow AI AP Automation Demo")

    c.showPage()
    c.save()
    return buf.getvalue()


def _convert_pdf_bytes_to_scanned_pdf(raw_pdf_bytes: bytes, dpi: int = 200) -> bytes:
    """Render a digital PDF into a slightly rotated/softened raster image-only PDF with zero text layer."""
    src_doc = pymupdf.open(stream=raw_pdf_bytes, filetype="pdf")
    out_doc = pymupdf.open()
    try:
        for page in src_doc:
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
            # Subtle realistic scan effect: slight deskew & paper warmth so OCR is genuinely exercised
            img = img.rotate(0.15, resample=Image.BICUBIC, fillcolor=(249, 250, 251))
            img_buf = io.BytesIO()
            img.save(img_buf, format="PNG")

            rect = page.rect
            new_page = out_doc.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(rect, stream=img_buf.getvalue())

        return out_doc.tobytes()
    finally:
        src_doc.close()
        out_doc.close()


def ensure_sample_pdfs() -> Dict[str, Path]:
    settings.ensure_directories()
    out_dir = settings.samples_dir
    generated: Dict[str, Path] = {}

    # 1. Valid happy path
    p1 = out_dir / "invoice_valid_northstar.pdf"
    p1.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Northstar Office Supplies Inc.",
            vendor_address="210 Commerce Way, Seattle, WA 98101",
            vendor_tax_id="US-EIN-84-2910441",
            invoice_number="INV-2026-4410",
            invoice_date="2026-11-18",
            due_date="2026-12-18",
            po_number="PO-2026-1001",
            currency="USD",
            line_items=[
                ("NS-CHAIR-PRO", "Ergonomic Mesh Task Chair Pro", 6, 450.00, 2700.00),
                ("NS-DOCK-USBC", "Dual-4K USB-C Docking Station", 6, 200.00, 1200.00),
            ],
            subtotal=3900.00,
            tax_rate_label="8.0%",
            tax_amount=312.00,
            total_amount=4212.00,
            notes="Terms: NET_30 | All goods delivered to Seattle HQ Floor 4.",
        )
    )
    generated["valid_happy_path"] = p1

    # 2. Scanned image-only OCR PDF
    digital_meridian = _draw_invoice_pdf_bytes(
        vendor_name="Meridian Logistics & Freight LLC",
        vendor_address="880 Harbor Blvd, Newark, NJ 07105",
        vendor_tax_id="US-EIN-73-5120987",
        invoice_number="INV-2026-7732",
        invoice_date="2026-11-19",
        due_date="2027-01-03",
        po_number="PO-2026-1003",
        currency="USD",
        line_items=[
            ("MLF-PALLET-STD", "Temperature-Controlled Freight Pallet Transit", 12, 185.00, 2220.00),
            ("MLF-CUSTOMS-CLR", "Bonded Customs Clearance & Handling", 4, 170.00, 680.00),
        ],
        subtotal=2900.00,
        tax_rate_label="8.0%",
        tax_amount=232.00,
        total_amount=3132.00,
        notes="Scanned Freight Bill of Lading attached. Terms: NET_45.",
    )
    p2 = out_dir / "invoice_scanned_meridian.pdf"
    p2.write_bytes(_convert_pdf_bytes_to_scanned_pdf(digital_meridian))
    generated["scanned_ocr"] = p2

    # 3. Over PO tolerance
    p3 = out_dir / "invoice_over_po_vanguard.pdf"
    p3.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Vanguard Security Systems Corp.",
            vendor_address="400 Cybernetics Pkwy, Austin, TX 78701",
            vendor_tax_id="US-EIN-62-8831094",
            invoice_number="INV-2026-9905",
            invoice_date="2026-11-20",
            due_date="2026-12-20",
            po_number="PO-2026-1004",
            currency="USD",
            line_items=[
                ("VGS-AUDIT-SOC2", "Annual Penetration Test & Security Assessment", 1, 3800.00, 3800.00),
                ("VGS-READER-NFC", "NFC Smart Door Access Controller", 6, 300.00, 1800.00),
            ],
            subtotal=5600.00,
            tax_rate_label="8.0%",
            tax_amount=448.00,
            total_amount=6048.00,
            notes="Includes 2 additional NFC readers requested on-site (+12% over PO-2026-1004).",
        )
    )
    generated["over_po_tolerance"] = p3

    # 4. Missing & ambiguous fields
    p4 = out_dir / "invoice_missing_fields.pdf"
    p4.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Northstar Office Supplies Inc.",
            vendor_address="210 Commerce Way, Seattle, WA 98101",
            vendor_tax_id="US-EIN-84-2910441",
            invoice_number=None,
            invoice_date="TBD",
            due_date=None,
            po_number=None,
            currency="USD",
            line_items=[
                ("NS-MISC-01", "Conference Room AV Cable Bundle", 4, 125.00, 500.00),
            ],
            subtotal=500.00,
            tax_rate_label="8.0%",
            tax_amount=40.00,
            total_amount=540.00,
            notes="Draft statement pending final PO reference and invoice numbering.",
        )
    )
    generated["missing_fields"] = p4

    # 5. Duplicate invoice
    p5 = out_dir / "invoice_duplicate_apex.pdf"
    p5.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Apex Cloud Infrastructure Ltd.",
            vendor_address="1200 Cloudfront Plaza, Denver, CO 80202",
            vendor_tax_id="US-EIN-91-4402819",
            invoice_number="INV-2026-0891",
            invoice_date="2026-11-01",
            due_date="2026-12-01",
            po_number="PO-2026-1002",
            currency="USD",
            line_items=[
                ("APX-K8S-NODE", "Managed Kubernetes Compute Cluster (Monthly)", 1, 4500.00, 4500.00),
                ("APX-OBS-TIER2", "Enterprise Telemetry & Log Retention Pack", 1, 1750.00, 1750.00),
            ],
            subtotal=6250.00,
            tax_rate_label="8.0%",
            tax_amount=500.00,
            total_amount=6750.00,
            notes="Tranche 1 of 2 — Re-sent copy from automated billing queue.",
        )
    )
    generated["duplicate_invoice"] = p5

    # 6. Split PO Tranche 2
    p6 = out_dir / "invoice_split_tranche2_apex.pdf"
    p6.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Apex Cloud Infrastructure Ltd.",
            vendor_address="1200 Cloudfront Plaza, Denver, CO 80202",
            vendor_tax_id="US-EIN-91-4402819",
            invoice_number="INV-2026-0944",
            invoice_date="2026-11-24",
            due_date="2026-12-24",
            po_number="PO-2026-1002",
            currency="USD",
            line_items=[
                ("APX-K8S-NODE", "Managed Kubernetes Compute Cluster (Monthly)", 1, 4500.00, 4500.00),
                ("APX-OBS-TIER2", "Enterprise Telemetry & Log Retention Pack", 1, 1750.00, 1750.00),
            ],
            subtotal=6250.00,
            tax_rate_label="8.0%",
            tax_amount=500.00,
            total_amount=6750.00,
            notes="Tranche 2 of 2 against PO-2026-1002 (final remaining balance).",
        )
    )
    generated["split_po_tranche2"] = p6

    # 7. Arithmetic mismatch
    p7 = out_dir / "invoice_arithmetic_mismatch.pdf"
    p7.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Northstar Office Supplies Inc.",
            vendor_address="450 Market Street, Suite 300, San Francisco, CA 94105",
            vendor_tax_id="US-EIN-84-2910482",
            invoice_number="INV-2026-0955",
            invoice_date="2026-11-25",
            due_date="2026-12-25",
            po_number="PO-2026-1001",
            currency="USD",
            line_items=[
                ("NS-ERG-CHR-01", "Ergonomic Mesh Task Chair", 6, 450.00, 2700.00),
                ("NS-DSK-STD-02", "Standing Desk Converter", 4, 300.00, 1200.00),
            ],
            subtotal=3900.00,
            tax_rate_label="8.0%",
            tax_amount=312.00,
            total_amount=4500.00,
            notes="Note: Printed total ($4,500.00) does not match subtotal + tax ($4,212.00).",
        )
    )
    generated["arithmetic_mismatch"] = p7

    # 8. Unknown vendor
    p8 = out_dir / "invoice_unknown_vendor.pdf"
    p8.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Summit Peak Consulting LLC",
            vendor_address="880 Alpine Way, Boulder, CO 80302",
            vendor_tax_id="US-EIN-77-9031124",
            invoice_number="INV-2026-0772",
            invoice_date="2026-11-26",
            due_date="2026-12-26",
            po_number="PO-2026-1001",
            currency="USD",
            line_items=[
                ("SPC-ADV-01", "Procurement Advisory Retainer", 1, 1000.00, 1000.00),
            ],
            subtotal=1000.00,
            tax_rate_label="8.0%",
            tax_amount=80.00,
            total_amount=1080.00,
            notes="New vendor — not yet onboarded in Vendor Master.",
        )
    )
    generated["unknown_vendor"] = p8

    # 9. Hard reject overage (+40%)
    p9 = out_dir / "invoice_hard_reject_vanguard.pdf"
    p9.write_bytes(
        _draw_invoice_pdf_bytes(
            vendor_name="Vanguard Security Systems",
            vendor_address="900 Perimeter Way, Austin, TX 78701",
            vendor_tax_id="US-EIN-73-5521094",
            invoice_number="INV-2026-0988",
            invoice_date="2026-11-27",
            due_date="2026-12-27",
            po_number="PO-2026-1004",
            currency="USD",
            line_items=[
                ("VGS-CAM-4K", "4K PoE Dome Security Camera", 14, 450.00, 6300.00),
                ("VGS-NVR-16", "16-Channel Network Video Recorder", 1, 700.00, 700.00),
            ],
            subtotal=7000.00,
            tax_rate_label="8.0%",
            tax_amount=560.00,
            total_amount=7560.00,
            notes="Includes +40% unapproved quantity expansion beyond PO-2026-1004.",
        )
    )
    generated["hard_reject_overage"] = p9

    return generated
