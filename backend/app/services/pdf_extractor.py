from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple
import io

import pymupdf
from PIL import Image

from app.config import settings


@dataclass
class PDFExtractionResult:
    success: bool
    text: str
    page_count: int
    method: str  # PYMUPDF_TEXT | OCR_FALLBACK | HYBRID | NONE
    ocr_used: bool = False
    ocr_confidence: Optional[float] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


@lru_cache(maxsize=1)
def _get_rapidocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except Exception:
        return None


def is_ocr_available() -> Tuple[bool, str]:
    engine = _get_rapidocr_engine()
    if engine is not None:
        return True, "rapidocr-onnxruntime"
    return False, "unavailable"


def _run_ocr_on_image(img: Image.Image) -> Tuple[str, Optional[float], Optional[str]]:
    """Run OCR on a PIL Image using RapidOCR-ONNX (required; no optional fallback)."""
    engine = _get_rapidocr_engine()
    if engine is not None:
        try:
            import numpy as np

            arr = np.array(img.convert("RGB"))
            result, _ = engine(arr)
            if not result:
                return "", None, None
            # RapidOCR returns list of [box, text, confidence]
            # Sort by vertical center first, cluster into rows, then sort each row left-to-right
            items_with_pos = []
            confidences = []
            for item in result:
                box, text, conf = item[0], str(item[1]).strip(), float(item[2])
                if not text:
                    continue
                y_center = sum(pt[1] for pt in box) / 4.0
                x_left = min(pt[0] for pt in box)
                items_with_pos.append((y_center, x_left, text))
                confidences.append(conf)

            items_with_pos.sort(key=lambda t: t[0])

            rows: List[List[Tuple[float, float, str]]] = []
            for item in items_with_pos:
                if not rows or abs(item[0] - rows[-1][0][0]) > 14:
                    rows.append([item])
                else:
                    rows[-1].append(item)

            grouped_lines: List[str] = []
            for row in rows:
                row.sort(key=lambda t: t[1])
                grouped_lines.append("  ".join(t[2] for t in row))

            avg_conf = sum(confidences) / len(confidences) if confidences else None
            return "\n".join(grouped_lines), avg_conf, None
        except Exception as exc:
            return "", None, f"RapidOCR error: {exc}"

    return "", None, "OCR unavailable: rapidocr-onnxruntime engine could not be initialised."


def extract_text_from_pdf(file_path: str | Path) -> PDFExtractionResult:
    """
    Extract text from a PDF using PyMuPDF, automatically falling back to OCR
    when the document has little/no machine-readable text (scanned PDFs).
    """
    path = Path(file_path)
    if not path.exists():
        return PDFExtractionResult(
            success=False,
            text="",
            page_count=0,
            method="NONE",
            error=f"PDF file not found: {path}",
        )

    if path.stat().st_size == 0:
        return PDFExtractionResult(
            success=False,
            text="",
            page_count=0,
            method="NONE",
            error="Uploaded PDF file is empty (0 bytes).",
        )

    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        return PDFExtractionResult(
            success=False,
            text="",
            page_count=0,
            method="NONE",
            error=f"Invalid or corrupted PDF file: {exc}",
        )

    try:
        if doc.needs_pass:
            return PDFExtractionResult(
                success=False,
                text="",
                page_count=len(doc),
                method="NONE",
                error="PDF is password-protected / encrypted and cannot be processed automatically.",
            )

        page_count = len(doc)
        if page_count == 0:
            return PDFExtractionResult(
                success=False,
                text="",
                page_count=0,
                method="NONE",
                error="PDF contains zero pages.",
            )

        native_pages: List[str] = []
        for page in doc:
            native_pages.append((page.get_text("text") or "").strip())

        native_text = "\n\n".join(p for p in native_pages if p).strip()
        warnings: List[str] = []

        if len(native_text) >= settings.ocr_min_text_chars:
            return PDFExtractionResult(
                success=True,
                text=native_text,
                page_count=page_count,
                method="PYMUPDF_TEXT",
                ocr_used=False,
                warnings=warnings,
            )

        # Trigger OCR fallback for scanned / image-based PDFs
        warnings.append(
            f"Native PDF text below threshold ({len(native_text)} < {settings.ocr_min_text_chars} chars); "
            "invoking OCR fallback."
        )
        ocr_pages: List[str] = []
        ocr_confs: List[float] = []

        for page_idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=settings.ocr_render_dpi, alpha=False)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            ocr_text, page_conf, ocr_err = _run_ocr_on_image(img)
            if ocr_err:
                warnings.append(f"Page {page_idx} OCR warning: {ocr_err}")
            if ocr_text:
                ocr_pages.append(ocr_text)
            if page_conf is not None:
                ocr_confs.append(page_conf)

        combined_ocr = "\n\n".join(ocr_pages).strip()
        avg_ocr_conf = round(sum(ocr_confs) / len(ocr_confs), 3) if ocr_confs else None

        if not combined_ocr and not native_text:
            return PDFExtractionResult(
                success=False,
                text="",
                page_count=page_count,
                method="OCR_FALLBACK",
                ocr_used=True,
                ocr_confidence=avg_ocr_conf,
                warnings=warnings,
                error="Document appears blank or unreadable after both text extraction and OCR fallback.",
            )

        if combined_ocr and native_text:
            final_text = f"{native_text}\n\n{combined_ocr}".strip()
            method = "HYBRID"
        elif combined_ocr:
            final_text = combined_ocr
            method = "OCR_FALLBACK"
        else:
            final_text = native_text
            method = "PYMUPDF_TEXT"

        return PDFExtractionResult(
            success=True,
            text=final_text,
            page_count=page_count,
            method=method,
            ocr_used=True,
            ocr_confidence=avg_ocr_conf,
            warnings=warnings,
        )
    finally:
        doc.close()
