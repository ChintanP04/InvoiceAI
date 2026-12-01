from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


WORKFLOW_STAGES: List[str] = [
    "RECEIVED",
    "PDF_EXTRACTION",
    "AI_EXTRACTION",
    "DATA_VALIDATION",
    "VENDOR_VERIFICATION",
    "PO_MATCHING",
    "DUPLICATE_CHECK",
    "DECISION",
    "COMPLETED",
]


class LLMExtractedLineItem(BaseModel):
    line_number: Optional[int] = None
    sku: Optional[str] = None
    description: str = Field(default="")
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    line_total: Optional[float] = None

    @field_validator("description", mode="before")
    @classmethod
    def _clean_description(cls, value: Any) -> str:
        return str(value).strip() if value is not None else ""


class LLMExtractedInvoice(BaseModel):
    """Strict schema enforced on LLM JSON extraction output."""

    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    po_number: Optional[str] = None
    currency: Optional[str] = None
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    line_items: List[LLMExtractedLineItem] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    field_confidences: Dict[str, float] = Field(default_factory=dict)
    uncertainty_flags: List[str] = Field(default_factory=list)

    @field_validator("currency", mode="before")
    @classmethod
    def _normalize_currency(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        s = str(value).strip().upper()
        if s in {"$", "US$", "USD$"}:
            return "USD"
        if s in {"€", "EURO"}:
            return "EUR"
        if s in {"£", "GBP£"}:
            return "GBP"
        return s or None


class POLineItemOut(BaseModel):
    id: int
    line_number: int
    sku: Optional[str] = None
    description: str
    quantity: float
    unit_price: float
    line_total: float
    invoiced_quantity: float


class VendorOut(BaseModel):
    id: int
    vendor_code: str
    name: str
    aliases: List[str]
    tax_id: str
    status: str
    default_currency: str
    payment_terms: str
    contact_email: Optional[str] = None


class PurchaseOrderOut(BaseModel):
    id: int
    po_number: str
    vendor_id: int
    vendor_name: Optional[str] = None
    vendor_code: Optional[str] = None
    currency: str
    total_amount: float
    invoiced_amount: float
    remaining_amount: float
    status: str
    issue_date: str
    department: str
    notes: Optional[str] = None
    line_items: List[POLineItemOut] = Field(default_factory=list)


class StageLogOut(BaseModel):
    id: int
    stage_name: str
    stage_order: int
    status: str
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    output: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None


class ValidationResultOut(BaseModel):
    id: int
    rule_code: str
    rule_name: str
    category: str
    severity: str
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)


class ExtractedDataOut(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    po_number: Optional[str] = None
    currency: Optional[str] = None
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    line_items: List[Dict[str, Any]] = Field(default_factory=list)
    raw_text_preview: Optional[str] = None
    extraction_confidence: float = 0.0
    field_confidences: Dict[str, float] = Field(default_factory=dict)
    uncertainty_flags: List[str] = Field(default_factory=list)


class LineItemComparisonOut(BaseModel):
    invoice_line_number: int
    invoice_description: str
    invoice_sku: Optional[str] = None
    invoice_quantity: Optional[float] = None
    invoice_unit_price: Optional[float] = None
    invoice_line_total: Optional[float] = None
    matched_po_line_number: Optional[int] = None
    po_sku: Optional[str] = None
    po_description: Optional[str] = None
    po_quantity: Optional[float] = None
    po_remaining_quantity: Optional[float] = None
    po_unit_price: Optional[float] = None
    po_line_total: Optional[float] = None
    match_status: str  # MATCHED | PRICE_VARIANCE | QTY_EXCEEDED | UNMATCHED
    notes: str


class RunSummaryOut(BaseModel):
    id: str
    filename: str
    file_hash: str
    file_size_bytes: int
    status: str
    decision: str
    decision_summary: Optional[str] = None
    recommended_action: Optional[str] = None
    extraction_method: str
    llm_provider_used: Optional[str] = None
    is_duplicate: bool
    duplicate_of_run_id: Optional[str] = None
    invoice_number: Optional[str] = None
    vendor_name: Optional[str] = None
    po_number: Optional[str] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class RunDetailOut(RunSummaryOut):
    decision_reasons: List[str] = Field(default_factory=list)
    page_count: int = 0
    matched_vendor: Optional[VendorOut] = None
    matched_po: Optional[PurchaseOrderOut] = None
    extracted_data: Optional[ExtractedDataOut] = None
    stage_logs: List[StageLogOut] = Field(default_factory=list)
    validation_results: List[ValidationResultOut] = Field(default_factory=list)
    line_item_comparisons: List[LineItemComparisonOut] = Field(default_factory=list)
    duplicate_matches: List[Dict[str, Any]] = Field(default_factory=list)


class DashboardStatsOut(BaseModel):
    total_runs: int
    approved_count: int
    review_required_count: int
    rejected_count: int
    processing_count: int
    failed_count: int
    total_approved_amount: float
    recent_runs: List[RunSummaryOut]


class SampleInvoiceOut(BaseModel):
    key: str
    title: str
    scenario: str
    expected_decision: str
    filename: str
    description: str
    highlights: List[str]


class RulesConfigOut(BaseModel):
    amount_tolerance_percent: float
    amount_tolerance_absolute: float
    hard_reject_overage_percent: float
    arithmetic_tolerance: float
    line_item_price_tolerance_percent: float
    min_extraction_confidence: float
    allow_split_po_invoices: bool
    llm_provider: str
    llm_allow_local_fallback: bool


class HealthOut(BaseModel):
    status: str
    app_name: str
    environment: str
    database_ok: bool
    ocr_available: bool
    ocr_engine: str
    llm_provider: str
    llm_configured: bool
    sample_count: int
