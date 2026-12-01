import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Loader2,
  MinusCircle,
  XCircle,
} from 'lucide-react';
import type { StageLog, StageStatusType } from '../types/invoice';
import { STAGE_LABELS, formatDateTime } from '../utils/format';
import { StageStatusBadge } from './Badges';

function StageDot({ status }: { status: StageStatusType }) {
  switch (status) {
    case 'COMPLETED':
      return <CheckCircle2 className="h-5 w-5 text-emerald-600 bg-white" />;
    case 'RUNNING':
      return <Loader2 className="h-5 w-5 text-blue-600 animate-spin bg-white" />;
    case 'WARNING':
      return <AlertTriangle className="h-5 w-5 text-amber-600 bg-white" />;
    case 'FAILED':
      return <XCircle className="h-5 w-5 text-rose-600 bg-white" />;
    case 'SKIPPED':
      return <MinusCircle className="h-5 w-5 text-slate-300 bg-white" />;
    default:
      return <Clock className="h-5 w-5 text-slate-300 bg-white" />;
  }
}

export function PipelineTimeline({ stages }: { stages: StageLog[] }) {
  const [expandedStage, setExpandedStage] = useState<string | null>(null);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs">
      <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Workflow Execution Timeline</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            9 deterministic & AI stages with structured audit logs
          </p>
        </div>
        <span className="text-xs font-mono text-slate-500">
          {stages.filter((s) => ['COMPLETED', 'WARNING'].includes(s.status)).length} / {stages.length} stages
        </span>
      </div>

      <div className="divide-y divide-slate-100">
        {stages.map((stage) => {
          const meta = STAGE_LABELS[stage.stage_name] ?? {
            title: stage.stage_name,
            subtitle: '',
          };
          const isOpen = expandedStage === stage.stage_name;
          const hasDetails =
            Boolean(stage.error_message) || Object.keys(stage.output || {}).length > 0;

          return (
            <div key={stage.stage_name} className="px-5 py-3">
              <button
                type="button"
                onClick={() => hasDetails && setExpandedStage(isOpen ? null : stage.stage_name)}
                className="w-full flex items-center justify-between gap-3 text-left cursor-pointer"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <StageDot status={stage.status} />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono text-slate-400">
                        {String(stage.stage_order).padStart(2, '0')}
                      </span>
                      <span className="text-sm font-medium text-slate-900">{meta.title}</span>
                      <span className="hidden sm:inline text-xs text-slate-400">· {meta.subtitle}</span>
                    </div>
                    {stage.error_message && (
                      <p className="text-xs text-rose-600 mt-0.5 truncate">{stage.error_message}</p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {stage.duration_ms !== null && stage.duration_ms !== undefined && (
                    <span className="text-xs font-mono text-slate-400">{stage.duration_ms} ms</span>
                  )}
                  <StageStatusBadge status={stage.status} />
                  {hasDetails ? (
                    isOpen ? (
                      <ChevronDown className="h-4 w-4 text-slate-400" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-slate-400" />
                    )
                  ) : (
                    <span className="w-4" />
                  )}
                </div>
              </button>

              {isOpen && hasDetails && (
                <div className="mt-3 ml-8 rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs space-y-2">
                  <div className="flex flex-wrap gap-4 text-slate-500">
                    <span>Started: {formatDateTime(stage.started_at)}</span>
                    <span>Ended: {formatDateTime(stage.ended_at)}</span>
                  </div>
                  {stage.error_message && (
                    <div className="rounded bg-rose-50 border border-rose-200 px-3 py-2 text-rose-800">
                      <strong>Error:</strong> {stage.error_message}
                    </div>
                  )}
                  {Object.keys(stage.output || {}).length > 0 && (
                    <pre className="overflow-x-auto rounded bg-slate-900 text-slate-100 p-3 text-[11px] leading-relaxed">
                      {JSON.stringify(stage.output, null, 2)}
                    </pre>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
