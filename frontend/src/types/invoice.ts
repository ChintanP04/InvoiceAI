export type DecisionType = 'PENDING' | 'APPROVED' | 'REVIEW_REQUIRED' | 'REJECTED';
export type RunStatusType = 'QUEUED' | 'PROCESSING' | 'COMPLETED' | 'FAILED';
export type StageStatusType = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'WARNING' | 'FAILED' | 'SKIPPED';
export type SeverityType = 'PASS' | 'WARNING' | 'FAIL';

export interface POLineItem {
  id: number;
  line_number: number;
  sku: string | null;
  description: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  invoiced_quantity: number;
}

export interface Vendor {
  id: number;
  vendor_code: string;
  name: string;
  aliases: string[];
  tax_id: string;
  status: string;
  default_currency: string;
  payment_terms: string;
  contact_email: string | null;
}

export interface PurchaseOrder {
  id: number;
  po_number: string;
  vendor_id: number;
  vendor_name: string | null;
  vendor_code: string | null;
  currency: string;
  total_amount: number;
  invoiced_amount: number;
  remaining_amount: number;
  status: string;
  issue_date: string;
  department: string;
  notes: string | null;
  line_items: POLineItem[];
}

export interface StageLog {
  id: number;
  stage_name: string;
  stage_order: number;
  status: StageStatusType;
  started_at: string | null;
  ended_at: string | null;
  duration_ms: number | null;
  output: Record<string, unknown>;
  error_message: string | null;
}

export interface ValidationResult {
  id: number;
  rule_code: string;
  rule_name: string;
  category: string;
  severity: SeverityType;
  expected_value: string | null;
  actual_value: string | null;
  message: string;
  details: Record<string, unknown>;
}

export interface ExtractedLineItem {
  line_number: number | null;
  sku: string | null;
  description: string;
  quantity: number | null;
  unit_price: number | null;
  line_total: number | null;
}

export interface ExtractedData {
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  vendor_name: string | null;
  vendor_tax_id: string | null;
  po_number: string | null;
  currency: string | null;
  subtotal: number | null;
  tax_amount: number | null;
  total_amount: number | null;
  line_items: ExtractedLineItem[];
  raw_text_preview: string | null;
  extraction_confidence: number;
  field_confidences: Record<string, number>;
  uncertainty_flags: string[];
}

export interface LineItemComparison {
  invoice_line_number: number;
  invoice_description: string;
  invoice_sku: string | null;
  invoice_quantity: number | null;
  invoice_unit_price: number | null;
  invoice_line_total: number | null;
  matched_po_line_number: number | null;
  po_sku: string | null;
  po_description: string | null;
  po_quantity: number | null;
  po_remaining_quantity: number | null;
  po_unit_price: number | null;
  po_line_total: number | null;
  match_status: 'MATCHED' | 'PRICE_VARIANCE' | 'QTY_EXCEEDED' | 'UNMATCHED';
  notes: string;
}

export interface DuplicateMatch {
  run_id: string;
  filename: string;
  prior_decision: string;
  prior_created_at: string | null;
  invoice_number: string | null;
  total_amount: number | null;
  match_reasons: string[];
}

export interface RunSummary {
  id: string;
  filename: string;
  file_hash: string;
  file_size_bytes: number;
  status: RunStatusType;
  decision: DecisionType;
  decision_summary: string | null;
  recommended_action: string | null;
  extraction_method: string;
  llm_provider_used: string | null;
  is_duplicate: boolean;
  duplicate_of_run_id: string | null;
  invoice_number: string | null;
  vendor_name: string | null;
  po_number: string | null;
  total_amount: number | null;
  currency: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface RunDetail extends RunSummary {
  decision_reasons: string[];
  page_count: number;
  matched_vendor: Vendor | null;
  matched_po: PurchaseOrder | null;
  extracted_data: ExtractedData | null;
  stage_logs: StageLog[];
  validation_results: ValidationResult[];
  line_item_comparisons: LineItemComparison[];
  duplicate_matches: DuplicateMatch[];
}

export interface DashboardStats {
  total_runs: number;
  approved_count: number;
  review_required_count: number;
  rejected_count: number;
  processing_count: number;
  failed_count: number;
  total_approved_amount: number;
  recent_runs: RunSummary[];
}

export interface SampleInvoice {
  key: string;
  title: string;
  scenario: string;
  expected_decision: DecisionType;
  filename: string;
  description: string;
  highlights: string[];
}

export interface RulesConfig {
  amount_tolerance_percent: number;
  amount_tolerance_absolute: number;
  hard_reject_overage_percent: number;
  arithmetic_tolerance: number;
  line_item_price_tolerance_percent: number;
  min_extraction_confidence: number;
  allow_split_po_invoices: boolean;
  llm_provider: string;
  llm_allow_local_fallback: boolean;
}

export interface HealthStatus {
  status: string;
  app_name: string;
  environment: string;
  database_ok: boolean;
  ocr_available: boolean;
  ocr_engine: string;
  llm_provider: string;
  llm_configured: boolean;
  sample_count: number;
}
