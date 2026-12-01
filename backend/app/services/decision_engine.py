from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from app.services.validation_engine import ValidationCheck


@dataclass
class DecisionOutput:
    decision: str  # APPROVED | REVIEW_REQUIRED | REJECTED
    summary: str
    reasons: List[str]
    recommended_action: str


def evaluate_decision(
    *,
    checks: List[ValidationCheck],
    pdf_error: Optional[str] = None,
    llm_error: Optional[str] = None,
    invoice_number: Optional[str] = None,
    vendor_name: Optional[str] = None,
    po_number: Optional[str] = None,
    total_amount: Optional[float] = None,
    currency: Optional[str] = None,
) -> DecisionOutput:
    """
    Deterministic AP decision policy. The LLM never participates in approval decisions.
    """
    # 1. Hard failures -> REJECTED
    if pdf_error:
        return DecisionOutput(
            decision="REJECTED",
            summary=f"Rejected: Document could not be ingested or parsed ({pdf_error}).",
            reasons=[f"PDF Ingestion Failure: {pdf_error}"],
            recommended_action="Request a valid, non-encrypted, readable PDF invoice from the vendor.",
        )

    fail_checks = [c for c in checks if c.severity == "FAIL"]
    warn_checks = [c for c in checks if c.severity == "WARNING"]

    hard_rejects = [c for c in fail_checks if c.details.get("hard_reject") is True]
    if hard_rejects:
        reasons = [c.message for c in hard_rejects] + [
            c.message for c in fail_checks if c not in hard_rejects
        ]
        is_dup = any(c.rule_code == "DUPLICATE_INVOICE" for c in hard_rejects)
        inv_label = invoice_number or "Unknown Invoice"
        if is_dup:
            summary = f"Rejected: {inv_label} flagged as a duplicate submission and blocked to prevent double payment."
            action = "Do not pay. Archive as duplicate and notify vendor billing if resubmitted in error."
        else:
            summary = f"Rejected: {inv_label} triggered hard policy violation ({hard_rejects[0].rule_name})."
            action = "Reject invoice back to vendor with cited policy violations."
        return DecisionOutput(
            decision="REJECTED",
            summary=summary,
            reasons=reasons,
            recommended_action=action,
        )

    # 2. LLM extraction failure or soft validation failures -> REVIEW_REQUIRED
    if llm_error:
        return DecisionOutput(
            decision="REVIEW_REQUIRED",
            summary=f"Review Required: Structured AI extraction failed ({llm_error}).",
            reasons=[f"AI Extraction Failure: {llm_error}"] + [c.message for c in fail_checks],
            recommended_action="Inspect document manually or retry extraction after verifying LLM API configuration.",
        )

    if fail_checks:
        reasons = [c.message for c in fail_checks]
        inv_label = invoice_number or "Unnumbered Invoice"
        summary = (
            f"Review Required: {inv_label} failed {len(fail_checks)} validation check(s) "
            f"({', '.join(c.rule_name for c in fail_checks[:3])})."
        )
        if any(c.rule_code == "PO_AMOUNT_BALANCE" for c in fail_checks):
            action = "Route to AP Manager / Budget Owner to approve PO overage amendment or request vendor credit memo."
        elif any(c.rule_code in {"REQ_FIELDS", "DATE_FORMAT", "PO_EXISTS"} for c in fail_checks):
            action = "Hold payment and contact vendor to supply missing or corrected invoice metadata / PO reference."
        else:
            action = "Assign to AP Analyst for manual verification before payment release."
        return DecisionOutput(
            decision="REVIEW_REQUIRED",
            summary=summary,
            reasons=reasons,
            recommended_action=action,
        )

    # 3. All checks passed (optionally with informational tolerance warnings) -> APPROVED
    reasons = [c.message for c in checks if c.severity in {"PASS", "WARNING"}]
    amt_str = f"${total_amount:,.2f} {currency or 'USD'}" if total_amount is not None else "verified amount"
    inv_label = invoice_number or "Invoice"
    vend_label = vendor_name or "approved vendor"
    po_label = po_number or "matched PO"

    if warn_checks:
        summary = (
            f"Approved (Within Tolerance): {inv_label} ({amt_str}) from {vend_label} "
            f"matched {po_label} with {len(warn_checks)} minor tolerance note(s)."
        )
    else:
        summary = (
            f"Approved: {inv_label} ({amt_str}) from {vend_label} "
            f"passed all schema, arithmetic, vendor, PO, and duplicate checks against {po_label}."
        )

    return DecisionOutput(
        decision="APPROVED",
        summary=summary,
        reasons=reasons,
        recommended_action=f"Schedule payment per vendor terms and update {po_label} invoiced balance.",
    )
