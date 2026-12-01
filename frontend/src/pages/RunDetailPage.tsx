import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  Radio,
} from 'lucide-react';
import { api } from '../api/client';
import { RunStatusBadge } from '../components/Badges';
import { PipelineTimeline } from '../components/PipelineTimeline';
import {
  DecisionBanner,
  DuplicateDetectionPanel,
  ExtractedFieldsCard,
  LineItemComparisonTable,
  PurchaseOrderPanel,
  ValidationTable,
} from '../components/RunTables';
import type { RunDetail } from '../types/invoice';
import { formatBytes, formatDateTime } from '../utils/format';

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const [run, setRun] = useState<RunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showPdfPreview, setShowPdfPreview] = useState(false);

  useEffect(() => {
    if (!runId) return;
    let active = true;
    let closeSse: (() => void) | null = null;
    let pollTimer: number | null = null;

    setLoading(true);
    api
      .getRunDetail(runId)
      .then((initial) => {
        if (!active) return;
        setRun(initial);
        setError(null);
        setLoading(false);

        if (initial.status === 'QUEUED' || initial.status === 'PROCESSING') {
          closeSse = api.subscribeRunEvents(
            runId,
            (updated) => {
              if (active) setRun(updated);
            },
            () => {
              // Fallback polling if SSE closes early
              if (active && pollTimer === null) {
                pollTimer = window.setInterval(() => {
                  api
                    .getRunDetail(runId)
                    .then((fresh) => {
                      if (!active) return;
                      setRun(fresh);
                      if (fresh.status === 'COMPLETED' || fresh.status === 'FAILED') {
                        if (pollTimer !== null) window.clearInterval(pollTimer);
                      }
                    })
                    .catch(() => {});
                }, 1000);
              }
            }
          );
        }
      })
      .catch((err: Error) => {
        if (!active) return;
        setError(err.message);
        setLoading(false);
      });

    return () => {
      active = false;
      if (closeSse) closeSse();
      if (pollTimer !== null) window.clearInterval(pollTimer);
    };
  }, [runId]);

  const handleDownloadJson = () => {
    if (!run) return;
    const blob = new Blob([JSON.stringify(run, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${run.id}_audit_report.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !run) {
    return (
      <div className="py-20 flex flex-col items-center gap-3 text-sm text-slate-500">
        <Loader2 className="h-6 w-6 animate-spin text-slate-700" />
        <span>Loading processing run...</span>
      </div>
    );
  }

  if (error || !run) {
    return (
      <div className="space-y-4">
        <Link to="/history" className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Run History
        </Link>
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
          {error || 'Processing run not found.'}
        </div>
      </div>
    );
  }

  const isLive = run.status === 'PROCESSING' || run.status === 'QUEUED';

  return (
    <div className="space-y-6">
      {/* Breadcrumb & Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-xs text-slate-500 mb-1">
            <Link to="/history" className="hover:text-slate-900 inline-flex items-center gap-1">
              <ArrowLeft className="h-3.5 w-3.5" /> Run History
            </Link>
            <span>/</span>
            <span className="font-mono">{run.id}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-bold tracking-tight text-slate-900">
              {run.extracted_data?.invoice_number || run.filename}
            </h1>
            <RunStatusBadge status={run.status} />
            {isLive && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
                <Radio className="h-3 w-3 animate-pulse" />
                Live Processing View
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            File: <span className="font-mono">{run.filename}</span> ({formatBytes(run.file_size_bytes)}) ·
            Method: <span className="font-mono">{run.extraction_method}</span> ·
            Provider: <span className="font-mono">{run.llm_provider_used || 'pending'}</span> ·
            Started {formatDateTime(run.created_at)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowPdfPreview((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <FileText className="h-3.5 w-3.5" />
            {showPdfPreview ? 'Hide PDF' : 'Preview PDF'}
          </button>
          <a
            href={api.getRunPdfUrl(run.id)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <ExternalLink className="h-3.5 w-3.5" />
            Open PDF
          </a>
          <button
            type="button"
            onClick={handleDownloadJson}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5" />
            Export Audit JSON
          </button>
        </div>
      </div>

      {/* Explicit processing failure alert if present */}
      {run.error_message && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900 flex items-start gap-2.5">
          <AlertCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Processing Error Recorded: </span>
            {run.error_message}
          </div>
        </div>
      )}

      {/* Optional inline PDF viewer */}
      {showPdfPreview && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 text-xs font-medium text-slate-600 flex justify-between">
            <span>Original Uploaded PDF ({run.filename})</span>
            <span className="font-mono text-slate-400">SHA-256: {run.file_hash.slice(0, 16)}...</span>
          </div>
          <iframe
            title="Invoice PDF Preview"
            src={api.getRunPdfUrl(run.id)}
            className="w-full h-[520px]"
          />
        </div>
      )}

      {/* Final Decision Banner */}
      <DecisionBanner run={run} />

      {/* Live 9-Stage Workflow Timeline */}
      <PipelineTimeline stages={run.stage_logs} />

      {/* Extracted Fields + PO Summary Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <ExtractedFieldsCard data={run.extracted_data} />
        </div>
        <div className="space-y-6">
          <PurchaseOrderPanel vendor={run.matched_vendor} po={run.matched_po} />
          <DuplicateDetectionPanel
            isDuplicate={run.is_duplicate}
            matches={run.duplicate_matches}
          />
        </div>
      </div>

      {/* Line Item Comparison */}
      <LineItemComparisonTable
        comparisons={run.line_item_comparisons}
        currency={run.extracted_data?.currency || run.matched_po?.currency || 'USD'}
      />

      {/* Field-level & Rule Validation Table */}
      <ValidationTable results={run.validation_results} />
    </div>
  );
}
