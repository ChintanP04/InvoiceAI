from __future__ import annotations

import pymupdf

from app.sample_generator import ensure_sample_pdfs
from app.services.pdf_extractor import extract_text_from_pdf


def test_digital_and_scanned_pdf_extraction():
    samples = ensure_sample_pdfs()

    # 1. Digital PDF should use PyMuPDF native text extraction
    digital_res = extract_text_from_pdf(samples["valid_happy_path"])
    assert digital_res.success is True
    assert digital_res.method == "PYMUPDF_TEXT"
    assert digital_res.ocr_used is False
    assert "INV-2026-4410" in digital_res.text
    assert "PO-2026-1001" in digital_res.text

    # 2. Confirm scanned PDF actually has 0 native text chars in PyMuPDF
    doc = pymupdf.open(samples["scanned_ocr"])
    raw_native = "".join(p.get_text("text") for p in doc).strip()
    doc.close()
    assert raw_native == ""

    # 3. Scanned PDF should trigger OCR fallback and extract invoice text
    scanned_res = extract_text_from_pdf(samples["scanned_ocr"])
    assert scanned_res.success is True
    assert scanned_res.method == "OCR_FALLBACK"
    assert scanned_res.ocr_used is True
    assert scanned_res.ocr_confidence is not None and scanned_res.ocr_confidence > 0.5
    assert "Meridian" in scanned_res.text
    assert "PO-2026-1003" in scanned_res.text or "1003" in scanned_res.text


def test_corrupt_and_empty_pdf_handling(tmp_path):
    empty_pdf = tmp_path / "empty.pdf"
    empty_pdf.write_bytes(b"")
    empty_res = extract_text_from_pdf(empty_pdf)
    assert empty_res.success is False
    assert empty_res.error is not None

    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"NOT A REAL PDF FILE 12345")
    corrupt_res = extract_text_from_pdf(corrupt_pdf)
    assert corrupt_res.success is False
    assert corrupt_res.error is not None

    # Blank single-page PDF (no text, no image content)
    blank_pdf = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(blank_pdf)
    doc.close()
    blank_res = extract_text_from_pdf(blank_pdf)
    assert blank_res.success is False
    assert blank_res.error is not None
