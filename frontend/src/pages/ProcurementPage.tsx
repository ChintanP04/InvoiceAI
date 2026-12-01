import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { PurchaseOrder, RulesConfig, Vendor } from '../types/invoice';
import { formatCurrency } from '../utils/format';

export function ProcurementPage() {
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [pos, setPos] = useState<PurchaseOrder[]>([]);
  const [rules, setRules] = useState<RulesConfig | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([api.getVendors(), api.getPurchaseOrders(), api.getRules()])
      .then(([v, p, r]) => {
        setVendors(v);
        setPos(p);
        setRules(r);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return <div className="py-20 text-center text-sm text-slate-500">Loading procurement master data...</div>;
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          Procurement Dataset & Decision Rules
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Live SQLite vendor directory, open PO balances (updated on approval), and deterministic thresholds
        </p>
      </div>

      {/* Configurable Rules */}
      {rules && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">
            Active Deterministic Policy Configuration (Env-Driven)
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 text-xs">
            <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
              <div className="text-slate-500">PO Overage Tolerance</div>
              <div className="mt-1 font-semibold text-slate-900">
                {rules.amount_tolerance_percent}% / ${rules.amount_tolerance_absolute}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
              <div className="text-slate-500">Hard Reject Overage</div>
              <div className="mt-1 font-semibold text-slate-900">
                &gt; {rules.hard_reject_overage_percent}%
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
              <div className="text-slate-500">Arithmetic Tolerance</div>
              <div className="mt-1 font-semibold text-slate-900">${rules.arithmetic_tolerance}</div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
              <div className="text-slate-500">Min AI Confidence</div>
              <div className="mt-1 font-semibold text-slate-900">
                {(rules.min_extraction_confidence * 100).toFixed(0)}%
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Purchase Orders */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100">
          <h2 className="text-sm font-semibold text-slate-900">Purchase Orders</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">PO Number</th>
                <th className="px-4 py-3 text-left">Vendor</th>
                <th className="px-4 py-3 text-left">Department</th>
                <th className="px-4 py-3 text-right">Total</th>
                <th className="px-4 py-3 text-right">Invoiced</th>
                <th className="px-4 py-3 text-right">Remaining</th>
                <th className="px-4 py-3 text-left">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {pos.map((po) => (
                <tr key={po.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                    {po.po_number}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">{po.vendor_name}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">{po.department}</td>
                  <td className="px-4 py-3 text-right font-mono text-xs text-slate-900">
                    {formatCurrency(po.total_amount, po.currency)}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs text-slate-600">
                    {formatCurrency(po.invoiced_amount, po.currency)}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-emerald-700">
                    {formatCurrency(po.remaining_amount, po.currency)}
                  </td>
                  <td className="px-4 py-3">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                      {po.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Vendors */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100">
          <h2 className="text-sm font-semibold text-slate-900">Approved Vendors Master</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Code</th>
                <th className="px-4 py-3 text-left">Vendor Name</th>
                <th className="px-4 py-3 text-left">Tax ID</th>
                <th className="px-4 py-3 text-left">Terms</th>
                <th className="px-4 py-3 text-left">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {vendors.map((v) => (
                <tr key={v.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                    {v.vendor_code}
                  </td>
                  <td className="px-4 py-3 text-xs font-medium text-slate-900">{v.name}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600">{v.tax_id}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600">
                    {v.payment_terms} · {v.default_currency}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                        v.status === 'ACTIVE'
                          ? 'bg-emerald-50 text-emerald-700'
                          : 'bg-amber-50 text-amber-800'
                      }`}
                    >
                      {v.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
