import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FilePlus2,
  Layers,
  XCircle,
} from 'lucide-react';
import { api } from '../api/client';
import { DecisionBadge, RunStatusBadge } from '../components/Badges';
import type { DashboardStats } from '../types/invoice';
import { formatCurrency, formatDateTime } from '../utils/format';

export function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    api
      .getDashboard()
      .then((data) => {
        setStats(data);
        setError(null);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  if (loading && !stats) {
    return (
      <div className="py-20 text-center text-sm text-slate-500">
        Loading Accounts Payable dashboard...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800 flex items-center justify-between">
        <span>Failed to load dashboard: {error}</span>
        <button
          type="button"
          onClick={load}
          className="rounded-lg bg-white border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-800 hover:bg-rose-100 cursor-pointer"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!stats) return null;

  const cards = [
    {
      label: 'Total Runs',
      value: stats.total_runs,
      sub: `${stats.processing_count} currently active`,
      icon: Layers,
      accent: 'text-slate-700 bg-slate-100',
    },
    {
      label: 'Approved Invoices',
      value: stats.approved_count,
      sub: `${formatCurrency(stats.total_approved_amount)} cleared`,
      icon: CheckCircle2,
      accent: 'text-emerald-700 bg-emerald-50',
    },
    {
      label: 'Review Required',
      value: stats.review_required_count,
      sub: 'Awaiting AP verification',
      icon: AlertTriangle,
      accent: 'text-amber-700 bg-amber-50',
    },
    {
      label: 'Rejected Invoices',
      value: stats.rejected_count,
      sub: 'Duplicates & hard policy blocks',
      icon: XCircle,
      accent: 'text-rose-700 bg-rose-50',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Accounts Payable Overview
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Real-time invoice ingestion, PO matching, and deterministic approval status
          </p>
        </div>
        <Link
          to="/new"
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 transition-colors"
        >
          <FilePlus2 className="h-4 w-4" />
          Process New Invoice
        </Link>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <div
              key={c.label}
              className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs flex items-start justify-between"
            >
              <div>
                <div className="text-xs font-medium uppercase tracking-wider text-slate-500">
                  {c.label}
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{c.value}</div>
                <div className="mt-1 text-xs text-slate-500">{c.sub}</div>
              </div>
              <div className={`rounded-lg p-2.5 ${c.accent}`}>
                <Icon className="h-5 w-5" />
              </div>
            </div>
          );
        })}
      </div>

      {/* Processing Status Bar */}
      {(stats.processing_count > 0 || stats.failed_count > 0) && (
        <div className="bg-white rounded-xl border border-slate-200 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-slate-700">
            <Activity className="h-4 w-4 text-blue-600" />
            <span>
              Pipeline Status: <strong>{stats.processing_count}</strong> running ·{' '}
              <strong>{stats.failed_count}</strong> system errors
            </span>
          </div>
          <Link to="/history" className="font-semibold text-slate-900 hover:underline">
            View all runs →
          </Link>
        </div>
      )}

      {/* Recent Processing History */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Recent Processing History</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Click any run to inspect extracted fields, PO variance, and stage logs
            </p>
          </div>
          <Link
            to="/history"
            className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700 hover:text-slate-900"
          >
            All Runs <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {stats.recent_runs.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No invoices processed yet. Click <strong>Process New Invoice</strong> to upload a PDF or
            launch a demo scenario.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left">Invoice / File</th>
                  <th className="px-4 py-3 text-left">Vendor</th>
                  <th className="px-4 py-3 text-left">PO #</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                  <th className="px-4 py-3 text-left">Status</th>
                  <th className="px-4 py-3 text-left">Decision</th>
                  <th className="px-4 py-3 text-left">Processed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {stats.recent_runs.map((run) => (
                  <tr key={run.id} className="hover:bg-slate-50/80 transition-colors">
                    <td className="px-4 py-3">
                      <Link
                        to={`/runs/${run.id}`}
                        className="font-semibold text-slate-900 hover:text-blue-600 block"
                      >
                        {run.invoice_number || run.filename}
                      </Link>
                      <span className="text-[11px] font-mono text-slate-400">
                        {run.filename} · {run.extraction_method}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {run.vendor_name || <span className="text-slate-400 italic">Unmatched</span>}
                    </td>
                    <td className="px-4 py-3 text-xs font-mono text-slate-700">
                      {run.po_number || '—'}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-slate-900">
                      {formatCurrency(run.total_amount, run.currency || 'USD')}
                    </td>
                    <td className="px-4 py-3">
                      <RunStatusBadge status={run.status} />
                    </td>
                    <td className="px-4 py-3">
                      <DecisionBadge decision={run.decision} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                      {formatDateTime(run.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
