from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from pydantic import ValidationError

from app.config import settings
from app.schemas import LLMExtractedInvoice, LLMExtractedLineItem


SYSTEM_PROMPT = """You are an Accounts Payable invoice data extraction engine.
Extract structured invoice fields from the provided document text into strict JSON.

CRITICAL RELIABILITY RULES:
1. NEVER fabricate, guess, or infer missing fields (such as invoice_number, po_number, invoice_date, or totals).
   If a field is missing, redacted, or marked [NOT PROVIDED]/[MISSING]/[NOT SPECIFIED], return null for that field.
2. If a field has an ambiguous or non-date placeholder like "TBD" or "Upon Receipt", return that exact string or null and add a descriptive warning to uncertainty_flags.
3. Do NOT make any approval, rejection, or accounting decisions.
4. Provide realistic per-field confidence scores (0.0 to 1.0) and an overall extraction_confidence (0.0 to 1.0).
5. Return ONLY valid JSON matching the required schema:
{
  "invoice_number": string | null,
  "invoice_date": string | null,
  "due_date": string | null,
  "vendor_name": string | null,
  "vendor_tax_id": string | null,
  "po_number": string | null,
  "currency": string | null,
  "subtotal": number | null,
  "tax_amount": number | null,
  "total_amount": number | null,
  "line_items": [
    {
      "line_number": integer | null,
      "sku": string | null,
      "description": string,
      "quantity": number | null,
      "unit_price": number | null,
      "line_total": number | null
    }
  ],
  "extraction_confidence": number,
  "field_confidences": { "<field_name>": number },
  "uncertainty_flags": [string]
}"""


@dataclass
class LLMExtractionOutput:
    success: bool
    provider_name: str
    model_name: str
    data: Optional[LLMExtractedInvoice] = None
    raw_json: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_money(raw: str) -> Optional[float]:
    if not raw:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", raw)
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


class BaseLLMProvider(ABC):
    provider_name: str = "base"
    model_name: str = "unknown"

    @abstractmethod
    def extract_invoice(
        self,
        document_text: str,
        *,
        ocr_used: bool = False,
        ocr_confidence: Optional[float] = None,
    ) -> LLMExtractionOutput:
        raise NotImplementedError


class OpenAICompatibleProvider(BaseLLMProvider):
    """Works with OpenAI API and any OpenAI-compatible chat completions endpoint."""

    def __init__(self, *, base_url: str, api_key: str, model: str, provider_name: str = "openai") -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model
        self.provider_name = provider_name

    def extract_invoice(
        self,
        document_text: str,
        *,
        ocr_used: bool = False,
        ocr_confidence: Optional[float] = None,
    ) -> LLMExtractionOutput:
        if not self.api_key and self.provider_name == "openai":
            return LLMExtractionOutput(
                success=False,
                provider_name=self.provider_name,
                model_name=self.model_name,
                error="OPENAI_API_KEY is not configured.",
            )
        if not self.base_url:
            return LLMExtractionOutput(
                success=False,
                provider_name=self.provider_name,
                model_name=self.model_name,
                error="LLM_BASE_URL is not configured for openai_compatible provider.",
            )

        user_prompt = (
            f"OCR Used: {ocr_used} (OCR Confidence: {ocr_confidence})\n\n"
            f"INVOICE DOCUMENT TEXT:\n{document_text[:18000]}"
        )
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: Dict[str, Any] = {
            "model": self.model_name,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            if resp.status_code >= 400:
                return LLMExtractionOutput(
                    success=False,
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    error=f"LLM API returned HTTP {resp.status_code}: {resp.text[:300]}",
                )
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
            raw_json = _strip_json_fences(content)
            parsed = LLMExtractedInvoice.model_validate_json(raw_json)
            return LLMExtractionOutput(
                success=True,
                provider_name=self.provider_name,
                model_name=self.model_name,
                data=parsed,
                raw_json=raw_json,
            )
        except (httpx.RequestError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
            return LLMExtractionOutput(
                success=False,
                provider_name=self.provider_name,
                model_name=self.model_name,
                error=f"{self.provider_name} extraction failed: {exc}",
            )


class GeminiProvider(BaseLLMProvider):
    """Google Gemini API provider using JSON responseMimeType."""

    def __init__(self, *, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model_name = model
        self.provider_name = "gemini"

    def extract_invoice(
        self,
        document_text: str,
        *,
        ocr_used: bool = False,
        ocr_confidence: Optional[float] = None,
    ) -> LLMExtractionOutput:
        if not self.api_key:
            return LLMExtractionOutput(
                success=False,
                provider_name=self.provider_name,
                model_name=self.model_name,
                error="GEMINI_API_KEY is not configured.",
            )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                f"OCR Used: {ocr_used} (OCR Confidence: {ocr_confidence})\n\n"
                                f"INVOICE DOCUMENT TEXT:\n{document_text[:18000]}"
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }

        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                resp = client.post(url, params={"key": self.api_key}, json=payload)
            if resp.status_code >= 400:
                return LLMExtractionOutput(
                    success=False,
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    error=f"Gemini API returned HTTP {resp.status_code}: {resp.text[:300]}",
                )
            body = resp.json()
            text_out = body["candidates"][0]["content"]["parts"][0]["text"]
            raw_json = _strip_json_fences(text_out)
            parsed = LLMExtractedInvoice.model_validate_json(raw_json)
            return LLMExtractionOutput(
                success=True,
                provider_name=self.provider_name,
                model_name=self.model_name,
                data=parsed,
                raw_json=raw_json,
            )
        except (httpx.RequestError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
            return LLMExtractionOutput(
                success=False,
                provider_name=self.provider_name,
                model_name=self.model_name,
                error=f"Gemini extraction failed: {exc}",
            )


class LocalStructuredProvider(BaseLLMProvider):
    """
    Deterministic structured text parser for offline/local execution without external API keys.
    Extracts only fields genuinely present in the PDF/OCR text and preserves uncertainty/missingness.
    """

    provider_name = "local_structured"
    model_name = "deterministic-layout-parser-v1"

    _PLACEHOLDERS = {"[NOT PROVIDED]", "[MISSING]", "[NOT SPECIFIED]", "N/A", "NONE", ""}

    def _extract_labeled_value(self, lines: List[str], label_patterns: List[str]) -> Optional[str]:
        for idx, line in enumerate(lines):
            for pat in label_patterns:
                m = re.search(rf"(?:^|\s{{2,}}){pat}\s*:\s*(.*)$", line, flags=re.IGNORECASE)
                if m:
                    tail = m.group(1).strip()
                    # Check if tail actually contains another label or is empty
                    if tail and not re.match(r"^(Invoice Date|Due Date|PO Number|Currency)\b", tail, re.I):
                        # Strip trailing unrelated labels if OCR merged columns
                        tail = re.split(
                            r"\s{2,}(?:Invoice Number|Invoice Date|Due Date|PO Number|Currency|BILL TO)\b",
                            tail,
                            maxsplit=1,
                            flags=re.IGNORECASE,
                        )[0].strip()
                        return None if tail.upper() in self._PLACEHOLDERS else tail
                    # Look ahead one line in vertical PDF text extraction
                    if idx + 1 < len(lines):
                        nxt = lines[idx + 1].strip()
                        if nxt and not re.search(
                            r"^(Invoice Number|Invoice Date|Due Date|PO Number|Currency|SKU|BILL TO|Tax(?:\s*\([^)]*\))?|Subtotal|Total\s*(?:Due|Amount)?)\s*:?$",
                            nxt,
                            flags=re.IGNORECASE,
                        ):
                            return None if nxt.upper() in self._PLACEHOLDERS else nxt
        return None

    def _extract_line_items(self, text: str) -> List[LLMExtractedLineItem]:
        items: List[LLMExtractedLineItem] = []
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

        # Pass 1: single-row line items (common in OCR or horizontal PDF rows)
        row_re = re.compile(
            r"^(?:(?P<sku>[A-Z]{2,6}-[A-Z0-9\-]+)\s+)?(?P<desc>.+?)\s+"
            r"(?P<qty>\d+(?:\.\d+)?)\s+\$?(?P<price>[\d,]+\.\d{2})\s+\$?(?P<total>[\d,]+\.\d{2})$"
        )
        matched_indices = set()
        for idx, ln in enumerate(lines):
            m = row_re.match(ln)
            if m and not re.search(r"^(Subtotal|Tax|Total Due)\b", ln, re.I):
                qty = float(m.group("qty"))
                price = _parse_money(m.group("price"))
                total = _parse_money(m.group("total"))
                items.append(
                    LLMExtractedLineItem(
                        line_number=len(items) + 1,
                        sku=m.group("sku"),
                        description=m.group("desc").strip(),
                        quantity=qty,
                        unit_price=price,
                        line_total=total,
                    )
                )
                matched_indices.add(idx)

        if items:
            return items

        # Pass 2: multi-line table block between SKU/LINE TOTAL header and Subtotal
        in_table = False
        table_tokens: List[str] = []
        for ln in lines:
            if re.search(r"^LINE TOTAL$", ln, re.I) or (
                "SKU" in ln.upper() and "LINE TOTAL" in ln.upper()
            ):
                in_table = True
                continue
            if in_table:
                if re.match(r"^Subtotal\b", ln, re.I):
                    break
                if ln.upper() in {"SKU", "DESCRIPTION", "QTY", "UNIT PRICE", "LINE TOTAL"}:
                    continue
                table_tokens.append(ln)

        # Parse groups ending with two consecutive money tokens (unit_price, line_total) preceded by qty
        i = 0
        while i < len(table_tokens):
            # Look for pattern: [sku_or_sku+desc], [desc?], qty, $unit_price, $line_total
            # Find next index where token[j] is qty, token[j+1] is $price, token[j+2] is $total
            found = False
            for j in range(i + 1, min(i + 5, len(table_tokens) - 2)):
                qty_match = re.fullmatch(r"\d+(?:\.\d+)?", table_tokens[j])
                p_match = re.fullmatch(r"\$?[\d,]+\.\d{2}", table_tokens[j + 1])
                t_match = re.fullmatch(r"\$?[\d,]+\.\d{2}", table_tokens[j + 2])
                if qty_match and p_match and t_match:
                    prefix_parts = table_tokens[i:j]
                    joined_prefix = " ".join(prefix_parts).strip()
                    sku = None
                    desc = joined_prefix
                    sku_m = re.match(r"^([A-Z]{2,6}-[A-Z0-9\-]+)\s+(.+)$", joined_prefix)
                    if sku_m:
                        sku = sku_m.group(1)
                        desc = sku_m.group(2).strip()
                    items.append(
                        LLMExtractedLineItem(
                            line_number=len(items) + 1,
                            sku=sku,
                            description=desc,
                            quantity=float(table_tokens[j]),
                            unit_price=_parse_money(table_tokens[j + 1]),
                            line_total=_parse_money(table_tokens[j + 2]),
                        )
                    )
                    i = j + 3
                    found = True
                    break
            if not found:
                i += 1

        return items

    def extract_invoice(
        self,
        document_text: str,
        *,
        ocr_used: bool = False,
        ocr_confidence: Optional[float] = None,
    ) -> LLMExtractionOutput:
        lines = [ln.strip() for ln in document_text.splitlines() if ln.strip()]
        uncertainty_flags: List[str] = []

        # Vendor name: first prominent line before address/Tax ID/INVOICE
        vendor_name: Optional[str] = None
        if lines:
            first_line = re.sub(r"\s{2,}INVOICE$", "", lines[0], flags=re.IGNORECASE).strip()
            if first_line and not re.match(r"^(INVOICE|BILL TO|Tax ID)", first_line, re.I):
                vendor_name = first_line

        tax_id_match = re.search(r"Tax\s*ID\s*:\s*([A-Z0-9\-]+)", document_text, re.IGNORECASE)
        vendor_tax_id = tax_id_match.group(1).strip() if tax_id_match else None

        invoice_number = self._extract_labeled_value(lines, [r"Invoice\s*(?:Number|No\.?|#)"])
        if invoice_number and invoice_number.upper().startswith("BILL TO"):
            invoice_number = None
        if invoice_number:
            m_inv = re.search(r"([A-Z]{2,6}-\d{4}-\d+|[A-Z0-9\-]{5,})", invoice_number)
            invoice_number = m_inv.group(1) if m_inv else invoice_number

        invoice_date = self._extract_labeled_value(lines, [r"Invoice\s*Date"])
        due_date = self._extract_labeled_value(lines, [r"Due\s*Date"])
        po_number = self._extract_labeled_value(lines, [r"(?:PO|Purchase\s*Order)\s*(?:Number|No\.?|#)"])
        if po_number:
            m_po = re.search(r"(PO-[A-Z0-9\-]+)", po_number, re.IGNORECASE)
            po_number = m_po.group(1).upper() if m_po else po_number

        currency_raw = self._extract_labeled_value(lines, [r"Currency"])
        currency = None
        if currency_raw:
            m_cur = re.search(r"\b(USD|EUR|GBP|CAD|AUD|INR)\b", currency_raw, re.IGNORECASE)
            currency = m_cur.group(1).upper() if m_cur else currency_raw

        subtotal_str = self._extract_labeled_value(lines, [r"Subtotal"])
        subtotal = _parse_money(subtotal_str or "")

        tax_str = self._extract_labeled_value(lines, [r"Tax(?:\s*\([^)]*\))?"])
        tax_amount = _parse_money(tax_str or "")

        total_str = self._extract_labeled_value(lines, [r"Total\s*(?:Due|Amount)?"])
        total_amount = _parse_money(total_str or "")
        if not currency and total_str:
            m_cur2 = re.search(r"\b(USD|EUR|GBP|CAD|AUD|INR)\b", total_str, re.IGNORECASE)
            if m_cur2:
                currency = m_cur2.group(1).upper()

        line_items = self._extract_line_items(document_text)

        if not invoice_number:
            uncertainty_flags.append("invoice_number missing or marked not provided in document")
        if not po_number:
            uncertainty_flags.append("po_number missing or not specified in document")
        if not invoice_date or invoice_date.upper() in {"TBD", "PENDING", "UPON RECEIPT"}:
            uncertainty_flags.append(f"invoice_date ambiguous or missing ({invoice_date})")
        if ocr_used and ocr_confidence is not None and ocr_confidence < 0.80:
            uncertainty_flags.append(f"OCR extraction confidence is moderate ({ocr_confidence:.2f})")

        field_confidences = {
            "invoice_number": 0.96 if invoice_number else 0.0,
            "invoice_date": 0.95 if (invoice_date and re.match(r"\d{4}-\d{2}-\d{2}", invoice_date)) else 0.25,
            "vendor_name": 0.95 if vendor_name else 0.0,
            "po_number": 0.96 if po_number else 0.0,
            "total_amount": 0.97 if total_amount is not None else 0.0,
        }
        present_scores = [v for v in field_confidences.values() if v > 0]
        base_conf = sum(present_scores) / max(len(field_confidences), 1)
        if ocr_used and ocr_confidence is not None:
            base_conf = min(base_conf, max(0.5, ocr_confidence))
        overall_conf = round(max(0.0, min(1.0, base_conf)), 3)

        extracted = LLMExtractedInvoice(
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            due_date=due_date,
            vendor_name=vendor_name,
            vendor_tax_id=vendor_tax_id,
            po_number=po_number,
            currency=currency,
            subtotal=subtotal,
            tax_amount=tax_amount,
            total_amount=total_amount,
            line_items=line_items,
            extraction_confidence=overall_conf,
            field_confidences=field_confidences,
            uncertainty_flags=uncertainty_flags,
        )
        return LLMExtractionOutput(
            success=True,
            provider_name=self.provider_name,
            model_name=self.model_name,
            data=extracted,
            raw_json=extracted.model_dump_json(indent=2),
            warnings=uncertainty_flags.copy(),
        )


def get_llm_provider(override_provider: Optional[str] = None) -> BaseLLMProvider:
    provider_key = (override_provider or settings.llm_provider or "local_structured").strip().lower()
    if provider_key == "openai":
        return OpenAICompatibleProvider(
            base_url="https://api.openai.com/v1",
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            provider_name="openai",
        )
    if provider_key == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
        )
    if provider_key == "openai_compatible":
        return OpenAICompatibleProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model or "gpt-4o-mini",
            provider_name="openai_compatible",
        )
    return LocalStructuredProvider()


def run_structured_extraction(
    document_text: str,
    *,
    ocr_used: bool = False,
    ocr_confidence: Optional[float] = None,
    override_provider: Optional[str] = None,
) -> LLMExtractionOutput:
    provider = get_llm_provider(override_provider=override_provider)
    result = provider.extract_invoice(
        document_text,
        ocr_used=ocr_used,
        ocr_confidence=ocr_confidence,
    )
    if not result.success and settings.llm_allow_local_fallback and provider.provider_name != "local_structured":
        fallback = LocalStructuredProvider().extract_invoice(
            document_text,
            ocr_used=ocr_used,
            ocr_confidence=ocr_confidence,
        )
        fallback.warnings.insert(
            0,
            f"Primary LLM provider '{provider.provider_name}' failed ({result.error}); "
            "executed configured local_structured fallback.",
        )
        return fallback
    return result
