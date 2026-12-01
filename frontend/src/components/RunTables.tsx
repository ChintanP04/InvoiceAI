import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  CopyCheck,
  FileSearch,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import type {
  DuplicateMatch,
  ExtractedData,
  LineItemComparison,
  PurchaseOrder,
  RunDetail,
  ValidationResult,
  Vendor,
} from '../types/invoice';
import { formatCurrency, formatDateTime } from '../utils/format';
import { DecisionBadge, SeverityBadge } from './Badges';

export function DecisionBanner({ run }: { run: RunDetail }) {
  const styles: Record<string, string> = {
    APPROVED: 'bg-emerald-50 border-emerald-200 text-emerald-950',
    REVIEW_REQUIRED: 'bg-amber-50 border-amber-200 text-amber-950',
    REJECTED: 'bg-rose-50 border-rose-200 text-rose-950',
    PENDING: 'bg-slate-100 border-slate-200 text-slate-900',
  };

  const Icon =
    run.decision === 'APPROVED'
      ? CheckCircle2
      : run.decision === 'REVIEW_REQUIRED'
        ? AlertTriangle
        : run.decision === 'REJECTED'
          ? XCircle
          : FileSearch;

  const iconColor =
    run.decision === 'APPROVED'
      ? 'text-emerald-600'
      : run.decision === 'REVIEW_REQUIRED'
        ? 'text-amber-600'
        : run.decision === 'REJECTED'
          ? 'text-rose-600'
          : 'text-slate-500';

  return (
    <div className={`rounded-xl border p-5 ${styles[run.decision] ?? styles.PENDING}`}>
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <Icon className={`h-6 w-6 mt-0.5 shrink-0 ${iconColor}`} />
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <DecisionBadge decision={run.decision} />
              <span className="text-xs font-medium opacity-75">
                Deterministic AP Policy Outcome
              </span>
            </div>
            <p className="text-sm font-semibold leading-snug">
              {run.decision_summary || 'Workflow is currently executing...'}
            </p>
            {run.decision_reasons.length > 0 && (
              <ul className="space-y-1 text-xs opacity-90 list-disc pl-4">
                {run.decision_reasons.map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            )}
            {run.recommended_action && (
              <div className="pt-1 text-xs font-medium">
                <span className="uppercase tracking-wider opacity-70 mr-1.5">Next Action:</span>
                {run.recommended_action}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ExtractedFieldsCard({ data }: { data: ExtractedData | null }) {
  if (!data) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-5 text-sm text-slate-500">
        No structured invoice fields extracted yet.
      </div>
    );
  }

  const fields = [
    { label: 'Invoice Number', value: data.invoice_number, key: 'invoice_number' },
    { label: 'Invoice Date', value: data.invoice_date, key: 'invoice_date' },
    { label: 'Due Date', value: data.due_date, key: 'due_date' },
    { label: 'Vendor Name', value: data.vendor_name, key: 'vendor_name' },
    { label: 'Vendor Tax ID', value: data.vendor_tax_id, key: 'vendor_tax_id' },
    { label: 'PO Reference', value: data.po_number, key: 'po_number' },
    { label: 'Currency', value: data.currency, key: 'currency' },
    { label: 'Subtotal', value: formatCurrency(data.subtotal, data.currency || 'USD'), key: 'subtotal' },
    { label: 'Tax Amount', value: formatCurrency(data.tax_amount, data.currency || 'USD'), key: 'tax_amount' },
    { label: 'Total Amount', value: formatCurrency(data.total_amount, data.currency || 'USD'), key: 'total_amount' },
  ];

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs">
      <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Extracted Invoice Fields</h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Validated against strict Pydantic schema (LLM never fabricates missing fields)
          </p>
        </div>
        <span className="inline-flex items-center rounded-md bg-slate-100 px-2.5 py-1 text-xs font-mono font-medium text-slate-700">
          Confidence: {(data.extraction_confidence * 100).toFixed(0)}%
        </span>
      </div>

      {data.uncertainty_flags.length > 0 && (
        <div className="mx-5 mt-4 rounded-lg bg-amber-50 border border-amber-200 px-3.5 py-2.5 text-xs text-amber-900 space-y-1">
          <div className="font-semibold flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
            Extraction Uncertainty Flags
          </div>
          <ul className="list-disc pl-4 space-y-0.5">
            {data.uncertainty_flags.map((flag, idx) => (
              <li key={idx}>{flag}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
        {fields.map((f) => {
          const conf = data.field_confidences?.[f.key];
          const isMissing = !f.value || f.value === '—';
          return (
            <div key={f.key} className="rounded-lg border border-slate-100 bg-slate-50/70 px-3.5 py-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                  {f.label}
                </span>
                {conf !== undefined && (
                  <span className="text-[11px] font-mono text-slate-400">
                    {(conf * 100).toFixed(0)}%
                  </span>
                )}
              </div>
              <div
                className={`mt-1 text-sm font-semibold ${
                  isMissing ? 'text-rose-600 italic' : 'text-slate-900'
                }`}
              >
                {isMissing ? 'Missing / Not Provided' : f.value}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function PurchaseOrderPanel({
  vendor,
  po,
}: {
  vendor: Vendor | null;
  po: PurchaseOrder | null;
}) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs">
      <div className="px-5 py-4 border-b border-slate-100">
        <h3 className="text-sm font-semibold text-slate-900">Procurement & PO Match</h3>
        <p className="text-xs text-slate-500 mt-0.5">
          Matched master vendor record and purchase order balances
        </p>
      </div>

      <div className="p-5 space-y-4">
        <div className="rounded-lg border border-slate-200 p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Verified Vendor
          </div>
          {vendor ? (
            <div className="mt-1.5 space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-slate-900">{vendor.name}</span>
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                    vendor.status === 'ACTIVE'
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-amber-50 text-amber-800'
                  }`}
                >
                  {vendor.status}
                </span>
              </div>
              <div className="text-xs text-slate-500 font-mono">
                {vendor.vendor_code} · {vendor.tax_id} · {vendor.payment_terms}
              </div>
            </div>
          ) : (
            <div className="mt-1.5 text-xs text-rose-600 font-medium">
              No approved vendor matched in procurement master.
            </div>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Purchase Order
          </div>
          {po ? (
            <div className="mt-1.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold font-mono text-slate-900">{po.po_number}</span>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                  {po.status}
                </span>
              </div>
              <div className="text-xs text-slate-500">
                {po.department} · Issued {po.issue_date}
              </div>
              <div className="grid grid-cols-3 gap-2 pt-1 border-t border-slate-100 text-xs">
                <div>
                  <div className="text-slate-400">PO Total</div>
                  <div className="font-semibold text-slate-900">
                    {formatCurrency(po.total_amount, po.currency)}
                  </div>
                </div>
                <div>
                  <div className="text-slate-400">Invoiced</div>
                  <div className="font-semibold text-slate-900">
                    {formatCurrency(po.invoiced_amount, po.currency)}
                  </div>
                </div>
                <div>
                  <div className="text-slate-400">Remaining</div>
                  <div className="font-semibold text-emerald-700">
                    {formatCurrency(po.remaining_amount, po.currency)}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="mt-1.5 text-xs text-rose-600 font-medium">
              No matching Purchase Order found in procurement database.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function ValidationTable({ results }: { results: ValidationResult[] }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Field-Level & Business Rule Checks</h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Every deterministic check executed before decision evaluation
          </p>
        </div>
        <span className="text-xs font-mono text-slate-500">{results.length} rules evaluated</span>
      </div>

      {results.length === 0 ? (
        <div className="p-6 text-center text-sm text-slate-500">
          No validation checks recorded for this run.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Rule</th>
                <th className="px-4 py-3 text-left">Category</th>
                <th className="px-4 py-3 text-left">Result</th>
                <th className="px-4 py-3 text-left">Expected</th>
                <th className="px-4 py-3 text-left">Observed</th>
                <th className="px-4 py-3 text-left">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {results.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50/60">
                  <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">
                    <div>{r.rule_name}</div>
                    <div className="text-[11px] font-mono text-slate-400">{r.rule_code}</div>
                  </td>
                  <td className="px-4 py-3 text-xs font-mono text-slate-600">{r.category}</td>
                  <td className="px-4 py-3">
                    <SeverityBadge severity={r.severity} />
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600 max-w-48">
                    {r.expected_value || '—'}
                  </td>
                  <td className="px-4 py-3 text-xs font-medium text-slate-800 max-w-48">
                    {r.actual_value || '—'}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600 max-w-md">{r.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function LineItemComparisonTable({
  comparisons,
  currency = 'USD',
}: {
  comparisons: LineItemComparison[];
  currency?: string;
}) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100">
        <h3 className="text-sm font-semibold text-slate-900">Line-Item Comparison (Invoice vs PO)</h3>
        <p className="text-xs text-slate-500 mt-0.5">
          SKU, quantity remaining, and unit price reconciliation
        </p>
      </div>

      {comparisons.length === 0 ? (
        <div className="p-6 text-center text-sm text-slate-500">
          No line-item PO comparison available for this run.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Invoice Item</th>
                <th className="px-4 py-3 text-right">Inv Qty × Price</th>
                <th className="px-4 py-3 text-right">Inv Total</th>
                <th className="px-4 py-3 text-left">Matched PO Line</th>
                <th className="px-4 py-3 text-right">PO Rem Qty × Price</th>
                <th className="px-4 py-3 text-left">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {comparisons.map((c) => {
                const badgeClass =
                  c.match_status === 'MATCHED'
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'bg-rose-50 text-rose-700';
                return (
                  <tr key={c.invoice_line_number} className="hover:bg-slate-50/60">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{c.invoice_description}</div>
                      {c.invoice_sku && (
                        <div className="text-[11px] font-mono text-slate-400">{c.invoice_sku}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs text-slate-700">
                      {c.invoice_quantity ?? '—'} × {formatCurrency(c.invoice_unit_price, currency)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-slate-900">
                      {formatCurrency(c.invoice_line_total, currency)}
                    </td>
                    <td className="px-4 py-3">
                      {c.po_description ? (
                        <div>
                          <div className="text-xs font-medium text-slate-900">{c.po_description}</div>
                          <div className="text-[11px] font-mono text-slate-400">
                            Line #{c.matched_po_line_number} · {c.po_sku}
                          </div>
                        </div>
                      ) : (
                        <span className="text-xs text-rose-600">Unmatched</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs text-slate-700">
                      {c.po_remaining_quantity !== null
                        ? `${c.po_remaining_quantity} × ${formatCurrency(c.po_unit_price, currency)}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex rounded px-2 py-0.5 text-xs font-semibold ${badgeClass}`}>
                        {c.match_status}
                      </span>
                      <div className="text-[11px] text-slate-500 mt-1">{c.notes}</div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function DuplicateDetectionPanel({
  isDuplicate,
  matches,
}: {
  isDuplicate: boolean;
  matches: DuplicateMatch[];
}) {
  return (
    <div
      className={`rounded-xl border p-5 ${
        isDuplicate ? 'bg-rose-50/60 border-rose-200' : 'bg-white border-slate-200'
      }`}
    >
      <div className="flex items-center gap-2">
        {isDuplicate ? (
          <ShieldAlert className="h-5 w-5 text-rose-600" />
        ) : (
          <CopyCheck className="h-5 w-5 text-emerald-600" />
        )}
        <h3 className="text-sm font-semibold text-slate-900">Duplicate Invoice Check</h3>
      </div>

      {!isDuplicate ? (
        <p className="mt-2 text-xs text-slate-600">
          No duplicate file hash (SHA-256) or matching (Vendor + Invoice Number) found across previously
          processed runs.
        </p>
      ) : (
        <div className="mt-3 space-y-2.5">
          <p className="text-xs font-medium text-rose-800">
            This invoice matches {matches.length} prior processed submission(s) and is blocked from payment:
          </p>
          {matches.map((m) => (
            <div
              key={m.run_id}
              className="rounded-lg bg-white border border-rose-200 p-3 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2"
            >
              <div>
                <div className="font-semibold text-slate-900">
                  {m.invoice_number || m.filename} · {formatCurrency(m.total_amount)}
                </div>
                <div className="text-slate-500 mt-0.5">
                  Prior Run <span className="font-mono">{m.run_id}</span> · Decision:{' '}
                  <strong>{m.prior_decision}</strong> · {formatDateTime(m.prior_created_at)}
                </div>
                <div className="text-rose-700 font-mono text-[11px] mt-0.5">
                  Match signals: {m.match_reasons.join(', ')}
                </div>
              </div>
              <Link
                to={`/runs/${m.run_id}`}
                className="shrink-0 rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
              >
                Inspect Original Run
              </Link>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
