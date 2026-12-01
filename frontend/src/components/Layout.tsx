import { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Database,
  FilePlus2,
  FileText,
  History,
  LayoutDashboard,
  RotateCcw,
} from 'lucide-react';
import { api } from '../api/client';
import type { HealthStatus } from '../types/invoice';

interface LayoutProps {
  children: React.ReactNode;
  onDemoReset?: () => void;
}

export function Layout({ children, onDemoReset }: LayoutProps) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [resetting, setResetting] = useState(false);

  useEffect(() => {
    api.getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  const handleReset = async () => {
    setResetting(true);
    try {
      await api.resetDemo();
      if (onDemoReset) onDemoReset();
      else window.location.reload();
    } finally {
      setResetting(false);
    }
  };

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
      isActive
        ? 'bg-slate-900 text-white'
        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
    }`;

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="w-full lg:w-64 bg-white border-b lg:border-b-0 lg:border-r border-slate-200 flex flex-col justify-between shrink-0">
        <div>
          <div className="px-5 py-5 border-b border-slate-100 flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-slate-900 text-white flex items-center justify-center shrink-0">
              <FileText className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-slate-900">InvoiceFlow AI</div>
              <div className="text-[11px] font-medium text-slate-500">AP Automation Workspace</div>
            </div>
          </div>

          <nav className="p-3 space-y-1 flex flex-row lg:flex-col overflow-x-auto gap-1 lg:gap-0">
            <NavLink to="/" end className={navClass}>
              <LayoutDashboard className="h-4 w-4 shrink-0" />
              <span>Dashboard</span>
            </NavLink>
            <NavLink to="/new" className={navClass}>
              <FilePlus2 className="h-4 w-4 shrink-0" />
              <span>New Invoice</span>
            </NavLink>
            <NavLink to="/history" className={navClass}>
              <History className="h-4 w-4 shrink-0" />
              <span>Run History</span>
            </NavLink>
            <NavLink to="/procurement" className={navClass}>
              <Database className="h-4 w-4 shrink-0" />
              <span>POs & Rules</span>
            </NavLink>
          </nav>
        </div>

        <div className="hidden lg:block p-4 border-t border-slate-100 space-y-3">
          {health && (
            <div className="rounded-lg bg-slate-50 border border-slate-200/80 p-3 text-xs space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-slate-500 font-medium">Backend API</span>
                <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                  {health.database_ok ? 'Healthy' : 'Degraded'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Extractor</span>
                <span className="font-mono text-[11px] text-slate-700">{health.llm_provider}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">OCR Engine</span>
                <span className="font-mono text-[11px] text-slate-700">
                  {health.ocr_available ? health.ocr_engine : 'disabled'}
                </span>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={handleReset}
            disabled={resetting}
            className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            <RotateCcw className={`h-3.5 w-3.5 ${resetting ? 'animate-spin' : ''}`} />
            {resetting ? 'Resetting...' : 'Reset Demo Dataset'}
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 min-w-0">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">{children}</div>
      </main>
    </div>
  );
}
