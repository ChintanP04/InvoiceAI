from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.sample_generator import ensure_sample_pdfs
from app.schemas import LLMExtractedInvoice, LLMExtractedLineItem
from app.seed import seed_database
from app.services.decision_engine import evaluate_decision
from app.services.llm_provider import GeminiProvider, OpenAICompatibleProvider, run_structured_extraction
from app.services.pdf_extractor import extract_text_from_pdf
from app.services.validation_engine import (
    check_duplicates,
    match_purchase_order,
    validate_extracted_data,
    verify_vendor,
)


def _fresh_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    seed_database(db)
    return db


def _run_pipeline_rules(sample_key: str, db):
    samples = ensure_sample_pdfs()
    pdf_res = extract_text_from_pdf(samples[sample_key])
    assert pdf_res.success is True, f"PDF extraction failed for {sample_key}: {pdf_res.error}"

    llm_res = run_structured_extraction(
        pdf_res.text,
        ocr_used=pdf_res.ocr_used,
        ocr_confidence=pdf_res.ocr_confidence,
        override_provider="local_structured",
    )
    assert llm_res.success is True and llm_res.data is not None, f"Extraction failed: {llm_res.error}"
    data = llm_res.data

    checks = validate_extracted_data(data, ocr_used=pdf_res.ocr_used, ocr_confidence=pdf_res.ocr_confidence)
    vendor, v_checks = verify_vendor(data, db)
    checks.extend(v_checks)
    po, po_checks, comparisons = match_purchase_order(data, vendor, db)
    checks.extend(po_checks)
    is_dup, dup_id, dup_matches, dup_checks = check_duplicates(
        data, vendor, current_run_id="test-run", file_hash="test-hash", db=db
    )
    checks.extend(dup_checks)

    decision = evaluate_decision(
        checks=checks,
        invoice_number=data.invoice_number,
        vendor_name=vendor.name if vendor else data.vendor_name,
        po_number=po.po_number if po else data.po_number,
        total_amount=data.total_amount,
        currency=data.currency,
    )
    return data, checks, comparisons, is_dup, dup_id, decision


def test_all_sample_edge_cases():
    db = _fresh_memory_db()
    try:
        # 1. Valid happy path -> APPROVED
        data1, _, _, _, _, dec1 = _run_pipeline_rules("valid_happy_path", db)
        assert data1.invoice_number == "INV-2026-4410"
        assert dec1.decision == "APPROVED"

        # 2. Scanned OCR PDF -> APPROVED
        data2, _, _, _, _, dec2 = _run_pipeline_rules("scanned_ocr", db)
        assert data2.invoice_number == "INV-2026-7732"
        assert data2.po_number == "PO-2026-1003"
        assert dec2.decision == "APPROVED"

        # 3. Over PO tolerance -> REVIEW_REQUIRED
        data3, checks3, comps3, _, _, dec3 = _run_pipeline_rules("over_po_tolerance", db)
        assert data3.total_amount == 6048.00
        assert dec3.decision == "REVIEW_REQUIRED"
        assert any(c.rule_code == "PO_AMOUNT_BALANCE" and c.severity == "FAIL" for c in checks3)
        assert any(c.match_status == "QTY_EXCEEDED" for c in comps3)

        # 4. Missing & ambiguous fields -> REVIEW_REQUIRED
        data4, checks4, _, _, _, dec4 = _run_pipeline_rules("missing_fields", db)
        assert data4.invoice_number is None
        assert data4.po_number is None
        assert dec4.decision == "REVIEW_REQUIRED"
        assert any(c.rule_code == "REQ_FIELDS" and c.severity == "FAIL" for c in checks4)
        assert any(c.rule_code == "DATE_FORMAT" and c.severity == "FAIL" for c in checks4)

        # 5. Duplicate invoice -> REJECTED
        data5, checks5, _, is_dup5, dup_id5, dec5 = _run_pipeline_rules("duplicate_invoice", db)
        assert data5.invoice_number == "INV-2026-0891"
        assert is_dup5 is True
        assert dup_id5 == "run-baseline-inv-2026-0891"
        assert dec5.decision == "REJECTED"

        # 6. Split PO tranche 2 -> APPROVED
        data6, _, _, is_dup6, _, dec6 = _run_pipeline_rules("split_po_tranche2", db)
        assert data6.invoice_number == "INV-2026-0944"
        assert is_dup6 is False
        assert dec6.decision == "APPROVED"
    finally:
        db.close()


def test_llm_provider_failures_are_graceful():
    # Missing API key returns structured error rather than raising
    openai_p = OpenAICompatibleProvider(base_url="https://api.openai.com/v1", api_key="", model="gpt-4o-mini")
    res1 = openai_p.extract_invoice("Sample text")
    assert res1.success is False
    assert "OPENAI_API_KEY" in (res1.error or "")

    gemini_p = GeminiProvider(api_key="", model="gemini-2.5-flash")
    res2 = gemini_p.extract_invoice("Sample text")
    assert res2.success is False
    assert "GEMINI_API_KEY" in (res2.error or "")

    dec = evaluate_decision(checks=[], llm_error=res2.error)
    assert dec.decision == "REVIEW_REQUIRED"


def test_arithmetic_mismatch_and_negative_amount():
    bad_arith = LLMExtractedInvoice(
        invoice_number="INV-999",
        invoice_date="2026-11-20",
        vendor_name="Northstar Office Supplies Inc.",
        po_number="PO-2026-1001",
        currency="USD",
        subtotal=100.00,
        tax_amount=10.00,
        total_amount=250.00,  # Mismatch!
        line_items=[LLMExtractedLineItem(description="Item", quantity=1, unit_price=100.00, line_total=100.00)],
        extraction_confidence=0.95,
    )
    checks = validate_extracted_data(bad_arith)
    assert any(c.rule_code == "ARITHMETIC_CONSISTENCY" and c.severity == "FAIL" for c in checks)
    assert evaluate_decision(checks=checks).decision == "REVIEW_REQUIRED"

    neg_inv = LLMExtractedInvoice(
        invoice_number="INV-NEG",
        invoice_date="2026-11-20",
        vendor_name="Northstar Office Supplies Inc.",
        total_amount=-50.00,
        extraction_confidence=0.95,
    )
    neg_checks = validate_extracted_data(neg_inv)
    assert evaluate_decision(checks=neg_checks).decision == "REJECTED"
