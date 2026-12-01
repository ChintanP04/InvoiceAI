import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  MinusCircle,
  XCircle,
} from 'lucide-react';
import type { DecisionType, RunStatusType, SeverityType, StageStatusType } from '../types/invoice';

export function DecisionBadge({ decision }: { decision: DecisionType }) {
  switch (decision) {
    case 'APPROVED':
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
          <CheckCircle2 className="h-3.5 w-3.5" />
          APPROVED
        </span>
      );
    case 'REVIEW_REQUIRED':
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-inset ring-amber-600/20">
          <AlertTriangle className="h-3.5 w-3.5" />
          REVIEW REQUIRED
        </span>
      );
    case 'REJECTED':
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700 ring-1 ring-inset ring-rose-600/20">
          <XCircle className="h-3.5 w-3.5" />
          REJECTED
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700 ring-1 ring-inset ring-slate-500/20">
          <Clock className="h-3.5 w-3.5" />
          PENDING
        </span>
      );
  }
}

export function RunStatusBadge({ status }: { status: RunStatusType }) {
  switch (status) {
    case 'COMPLETED':
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
          Completed
        </span>
      );
    case 'PROCESSING':
    case 'QUEUED':
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">
          <Loader2 className="h-3 w-3 animate-spin" />
          Processing
        </span>
      );
    case 'FAILED':
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">
          Failed
        </span>
      );
  }
}

export function StageStatusBadge({ status }: { status: StageStatusType }) {
  switch (status) {
    case 'COMPLETED':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
          <CheckCircle2 className="h-3.5 w-3.5" /> Completed
        </span>
      );
    case 'RUNNING':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-blue-600">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Running
        </span>
      );
    case 'WARNING':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-700">
          <AlertTriangle className="h-3.5 w-3.5" /> Warning
        </span>
      );
    case 'FAILED':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-700">
          <XCircle className="h-3.5 w-3.5" /> Failed
        </span>
      );
    case 'SKIPPED':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-400">
          <MinusCircle className="h-3.5 w-3.5" /> Skipped
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-400">
          <Clock className="h-3.5 w-3.5" /> Pending
        </span>
      );
  }
}

export function SeverityBadge({ severity }: { severity: SeverityType }) {
  switch (severity) {
    case 'PASS':
      return (
        <span className="inline-flex items-center rounded bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">
          PASS
        </span>
      );
    case 'WARNING':
      return (
        <span className="inline-flex items-center rounded bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800">
          WARNING
        </span>
      );
    case 'FAIL':
      return (
        <span className="inline-flex items-center rounded bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700">
          FAIL
        </span>
      );
  }
}
