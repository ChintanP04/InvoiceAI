export function formatCurrency(amount: number | null | undefined, currency = 'USD'): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return '—';
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: currency || 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `$${amount.toFixed(2)} ${currency}`;
  }
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatBytes(bytes: number): string {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const STAGE_LABELS: Record<string, { title: string; subtitle: string }> = {
  RECEIVED: { title: 'Received', subtitle: 'PDF ingested & SHA-256 hashed' },
  PDF_EXTRACTION: { title: 'PDF Extraction', subtitle: 'PyMuPDF text / RapidOCR fallback' },
  AI_EXTRACTION: { title: 'AI Extraction', subtitle: 'Structured JSON schema parsing' },
  DATA_VALIDATION: { title: 'Data Validation', subtitle: 'Required fields, dates & arithmetic' },
  VENDOR_VERIFICATION: { title: 'Vendor Verification', subtitle: 'Master lookup & active status' },
  PO_MATCHING: { title: 'PO Matching', subtitle: 'Balance, tolerance & line items' },
  DUPLICATE_CHECK: { title: 'Duplicate Check', subtitle: 'File hash & vendor+invoice check' },
  DECISION: { title: 'Decision Engine', subtitle: 'Deterministic AP policy rules' },
  COMPLETED: { title: 'Completed', subtitle: 'Audit logs & state persisted' },
};
