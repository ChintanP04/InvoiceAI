from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vendor_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    aliases_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    tax_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)  # ACTIVE | ON_HOLD | SUSPENDED
    default_currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    payment_terms: Mapped[str] = mapped_column(String(64), default="NET_30", nullable=False)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    purchase_orders: Mapped[List["PurchaseOrder"]] = relationship(back_populates="vendor", cascade="all, delete-orphan")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    invoiced_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    remaining_amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="OPEN", nullable=False)  # OPEN | PARTIALLY_INVOICED | CLOSED | CANCELLED
    issue_date: Mapped[str] = mapped_column(String(32), nullable=False)
    department: Mapped[str] = mapped_column(String(128), default="Operations", nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    vendor: Mapped["Vendor"] = relationship(back_populates="purchase_orders")
    line_items: Mapped[List["POLineItem"]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan", order_by="POLineItem.line_number"
    )


class POLineItem(Base):
    __tablename__ = "po_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sku: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(512), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    line_total: Mapped[float] = mapped_column(Float, nullable=False)
    invoiced_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="line_items")


class InvoiceProcessingRun(Base):
    __tablename__ = "invoice_processing_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", nullable=False, index=True)  # QUEUED | PROCESSING | COMPLETED | FAILED
    decision: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False, index=True)  # PENDING | APPROVED | REVIEW_REQUIRED | REJECTED
    decision_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decision_reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    recommended_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    matched_vendor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vendors.id"), nullable=True)
    matched_po_id: Mapped[Optional[int]] = mapped_column(ForeignKey("purchase_orders.id"), nullable=True)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duplicate_of_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    extraction_method: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_provider_used: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    matched_vendor: Mapped[Optional["Vendor"]] = relationship(foreign_keys=[matched_vendor_id])
    matched_po: Mapped[Optional["PurchaseOrder"]] = relationship(foreign_keys=[matched_po_id])
    extracted_data: Mapped[Optional["ExtractedInvoiceData"]] = relationship(
        back_populates="run", uselist=False, cascade="all, delete-orphan"
    )
    stage_logs: Mapped[List["StageExecutionLog"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="StageExecutionLog.stage_order"
    )
    validation_results: Mapped[List["ValidationResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="ValidationResult.id"
    )


class ExtractedInvoiceData(Base):
    __tablename__ = "extracted_invoice_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("invoice_processing_runs.id"), unique=True, nullable=False, index=True)

    invoice_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    invoice_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    due_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vendor_tax_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    currency: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    subtotal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tax_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    line_items_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    raw_text_preview: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extraction_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    field_confidences_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    uncertainty_flags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    raw_llm_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    run: Mapped["InvoiceProcessingRun"] = relationship(back_populates="extracted_data")


class StageExecutionLog(Base):
    __tablename__ = "stage_execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("invoice_processing_runs.id"), nullable=False, index=True)
    stage_name: Mapped[str] = mapped_column(String(64), nullable=False)
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # PENDING | RUNNING | COMPLETED | WARNING | FAILED | SKIPPED
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    run: Mapped["InvoiceProcessingRun"] = relationship(back_populates="stage_logs")


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("invoice_processing_runs.id"), nullable=False, index=True)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)  # SCHEMA | ARITHMETIC | VENDOR | PO_MATCH | LINE_ITEM | DUPLICATE
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # PASS | WARNING | FAIL
    expected_value: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actual_value: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    run: Mapped["InvoiceProcessingRun"] = relationship(back_populates="validation_results")
