import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  FileCheck2,
  FileUp,
  Loader2,
  Play,
  Sparkles,
} from 'lucide-react';
import { api } from '../api/client';
import { DecisionBadge } from '../components/Badges';
import type { HealthStatus, SampleInvoice } from '../types/invoice';
import { formatBytes } from '../utils/format';

export function NewInvoicePage() {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [providerOverride, setProviderOverride] = useState<string>('');
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [launchingSample, setLaunchingSample] = useState<string | null>(null);

  const [samples, setSamples] = useState<SampleInvoice[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);

  useEffect(() => {
    api.getSamples().then(setSamples).catch(() => setSamples([]));
    api.getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  const validateAndSelectFile = (file: File | undefined) => {
    setUploadError(null);
    if (!file) return;
    const isPdf = file.name.toLowerCase().endsWith('.pdf') || file.type === 'application/pdf';
    if (!isPdf) {
      setSelectedFile(null);
      setUploadError('Invalid file type. Please select a PDF (.pdf) invoice document.');
      return;
    }
    if (file.size === 0) {
      setSelectedFile(file);
      setUploadError('Warning: This PDF file is 0 bytes and will be rejected during PDF extraction.');
    }
    if (file.size > 15 * 1024 * 1024) {
      setSelectedFile(null);
      setUploadError('File exceeds the 15 MB upload limit.');
      return;
    }
    setSelectedFile(file);
  };

  const handleUploadSubmit = async () => {
    if (!selectedFile) {
      setUploadError('Please select a PDF invoice file before starting processing.');
      return;
    }
    setSubmitting(true);
    setUploadError(null);
    try {
      const run = await api.uploadInvoice(selectedFile, providerOverride || undefined);
      navigate(`/runs/${run.id}`);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRunSample = async (sampleKey: string) => {
    setLaunchingSample(sampleKey);
    setUploadError(null);
    try {
      const run = await api.runDemoInvoice(sampleKey, providerOverride || undefined);
      navigate(`/runs/${run.id}`);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Failed to start demo invoice run.');
      setLaunchingSample(null);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">Process New Invoice</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Upload a vendor PDF or run a prepared edge-case invoice through the live 9-stage AP pipeline
        </p>
      </div>

      {/* Upload Card */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-6 space-y-5">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            validateAndSelectFile(e.dataTransfer.files?.[0]);
          }}
          onClick={() => fileInputRef.current?.click()}
          className={`rounded-xl border-2 border-dashed p-8 text-center transition-colors cursor-pointer ${
            dragActive
              ? 'border-slate-900 bg-slate-50'
              : 'border-slate-300 hover:border-slate-400 hover:bg-slate-50/50'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            className="hidden"
            onChange={(e) => validateAndSelectFile(e.target.files?.[0])}
          />
          {selectedFile ? (
            <div className="flex flex-col items-center gap-2">
              <FileCheck2 className="h-10 w-10 text-emerald-600" />
              <div className="text-sm font-semibold text-slate-900">{selectedFile.name}</div>
              <div className="text-xs text-slate-500">
                {formatBytes(selectedFile.size)} · Ready for ingestion
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setSelectedFile(null);
                  setUploadError(null);
                }}
                className="text-xs font-medium text-slate-500 underline hover:text-slate-800 cursor-pointer"
              >
                Choose a different file
              </button>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <FileUp className="h-10 w-10 text-slate-400" />
              <div className="text-sm font-semibold text-slate-900">
                Drop an invoice PDF here, or click to browse
              </div>
              <div className="text-xs text-slate-500">
                Supports digital PDFs (PyMuPDF) and scanned image PDFs (RapidOCR fallback) up to 15 MB
              </div>
            </div>
          )}
        </div>

        {uploadError && (
          <div className="rounded-lg bg-rose-50 border border-rose-200 px-4 py-3 text-xs text-rose-800 flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" />
            <span>{uploadError}</span>
          </div>
        )}

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-1">
          <div className="flex items-center gap-3">
            <label htmlFor="provider-select" className="text-xs font-medium text-slate-600">
              Extraction Provider:
            </label>
            <select
              id="provider-select"
              value={providerOverride}
              onChange={(e) => setProviderOverride(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-900"
            >
              <option value="">
                Default ({health?.llm_provider || 'env configured'})
              </option>
              <option value="local_structured">local_structured (Offline Deterministic)</option>
              <option value="gemini">gemini (Google Gemini API)</option>
              <option value="openai">openai (OpenAI API)</option>
              <option value="openai_compatible">openai_compatible (Custom Endpoint)</option>
            </select>
          </div>

          <button
            type="button"
            onClick={handleUploadSubmit}
            disabled={!selectedFile || submitting}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Starting Workflow...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Start Processing
              </>
            )}
          </button>
        </div>
      </div>

      {/* Demo / Edge-Case Invoices */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-slate-700" />
              Prepared Demo & Edge-Case Invoices
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Each button dispatches a real PDF generated on the backend through the live processing pipeline
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {samples.map((s) => {
            const isLaunching = launchingSample === s.key;
            return (
              <div
                key={s.key}
                className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs flex flex-col justify-between gap-4"
              >
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                      {s.scenario}
                    </span>
                    <DecisionBadge decision={s.expected_decision} />
                  </div>
                  <h3 className="text-sm font-semibold text-slate-900">{s.title}</h3>
                  <p className="text-xs text-slate-600 leading-relaxed">{s.description}</p>
                  <ul className="space-y-1 text-[11px] text-slate-500 list-disc pl-4">
                    {s.highlights.map((h, i) => (
                      <li key={i}>{h}</li>
                    ))}
                  </ul>
                </div>

                <button
                  type="button"
                  disabled={launchingSample !== null}
                  onClick={() => handleRunSample(s.key)}
                  className="w-full inline-flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-900 hover:bg-slate-900 hover:text-white transition-colors disabled:opacity-50 cursor-pointer"
                >
                  {isLaunching ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Launching Run...
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" />
                      Run {s.scenario}
                    </>
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
