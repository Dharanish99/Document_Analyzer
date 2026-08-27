import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import {
  Building2,
  FileSpreadsheet,
  FileText,
  FileCode,
  Image as ImageIcon,
  Radio,
  Check,
  ChevronRight,
  ArrowLeft,
  Sparkles,
  CheckCircle2,
  AlertCircle,
  Database,
  ArrowRight,
  RefreshCw,
} from "lucide-react";

type Step = "setup" | "connect" | "mapping" | "scan";

export default function Onboarding() {
  const navigate = useNavigate();
  const [step, setStep] = useState<Step>("setup");

  // Step 1 State
  const [businessName, setBusinessName] = useState("Acme Global Systems");
  const [businessType, setBusinessType] = useState("SaaS / B2B Tech");
  const [companySize, setCompanySize] = useState("50-250 employees");
  const [revenueModel, setRevenueModel] = useState("Subscription & Usage");
  const [currency, setCurrency] = useState("INR (₹)");

  // Step 2 State
  const [selectedFormat, setSelectedFormat] = useState<string>("csv");
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([
    "invoices_2026_q2.csv",
    "payments_gateway_dump.xlsx",
    "vendor_contracts_acme.pdf",
  ]);

  // Step 3 Mapping State
  const [mapping, setMapping] = useState<{ [key: string]: string }>({
    "Invoice Number": "invoice_id",
    "Client Name": "customer_id",
    "Gross Amount": "amount_paise",
    "Invoice Date": "invoice_ts",
    "Applied Discount": "discount_pct",
  });

  // Step 4 Scanning Progress
  const [scanProgress, setScanProgress] = useState(0);
  const [scanStep, setScanStep] = useState(0);

  const scanSteps = [
    "Importing 24,751 financial records...",
    "Normalizing currency into whole-paise integers...",
    "Building event graph log (Invoices → Payments → Renewals)...",
    "Running deterministic conformance engine...",
    "Evaluating 14 process-break heuristic rules...",
    "Generating counterfactual recovery recommendations...",
    "Scan Complete! 17 leakage alerts generated (₹18.4L at risk).",
  ];

  const startScan = () => {
    setStep("scan");
    let currentProgress = 0;
    let stepIdx = 0;
    const interval = setInterval(() => {
      currentProgress += 16;
      if (currentProgress >= 100) {
        currentProgress = 100;
        clearInterval(interval);
      }
      setScanProgress(currentProgress);
      if (stepIdx < scanSteps.length - 1) {
        stepIdx += 1;
        setScanStep(stepIdx);
      }
    }, 600);
  };

  return (
    <div className="min-h-screen bg-[var(--color-surface)] flex flex-col justify-between p-6 sm:p-10 relative">
      {/* Top Header */}
      <header className="max-w-5xl w-full mx-auto flex items-center justify-between pb-6 border-b border-[var(--color-border)]">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-white border border-black/[0.08] shadow-sm flex items-center justify-center p-1">
            <img src="/logo.png" alt="Revenue Process Twin" className="w-full h-full object-contain" />
          </div>
          <span className="font-display font-bold text-base text-[var(--color-ink)]">
            Revenue Process Twin
          </span>
        </div>

        {/* Step Indicator */}
        <div className="flex items-center gap-2 text-xs font-semibold">
          {[
            { id: "setup", label: "1. Business" },
            { id: "connect", label: "2. Connect Data" },
            { id: "mapping", label: "3. Schema Map" },
            { id: "scan", label: "4. Leak Scan" },
          ].map((s, idx) => {
            const isActive = step === s.id;
            const isCompleted =
              (s.id === "setup" && step !== "setup") ||
              (s.id === "connect" && (step === "mapping" || step === "scan")) ||
              (s.id === "mapping" && step === "scan");
            return (
              <div key={s.id} className="flex items-center gap-2">
                <span
                  className={`px-3 py-1 rounded-full text-[11px] transition-all ${
                    isActive
                      ? "bg-[var(--color-ink)] text-white font-bold"
                      : isCompleted
                      ? "bg-emerald-100 text-emerald-800 font-semibold"
                      : "bg-gray-200/70 text-gray-500"
                  }`}
                >
                  {isCompleted ? "✓ " : ""}
                  {s.label}
                </span>
                {idx < 3 && <ChevronRight size={12} className="text-gray-400" />}
              </div>
            );
          })}
        </div>
      </header>

      {/* Main Container */}
      <main className="max-w-3xl w-full mx-auto my-8 flex-1 flex flex-col justify-center">
        <AnimatePresence mode="wait">
          {/* STEP 1: BUSINESS SETUP */}
          {step === "setup" && (
            <motion.div
              key="setup"
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 20 }}
              className="bg-white p-8 rounded-2xl border border-[var(--color-border)] shadow-[var(--shadow-elevation-2)] space-y-6"
            >
              <div>
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[var(--color-accent-light)] text-[var(--color-accent)] text-xs font-semibold mb-2">
                  <Building2 size={13} />
                  Step 1 of 4
                </div>
                <h1 className="text-2xl font-bold text-[var(--color-ink)]">
                  Tell us about your business
                </h1>
                <p className="text-sm text-[var(--color-muted)] mt-1">
                  We customize process conformance rules based on your operating context.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div>
                  <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1.5">
                    Company / Organization Name
                  </label>
                  <input
                    type="text"
                    value={businessName}
                    onChange={(e) => setBusinessName(e.target.value)}
                    className="w-full px-3.5 py-2.5 text-sm border border-[var(--color-border)] rounded-xl outline-none focus:ring-2 focus:ring-[var(--color-accent)]"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1.5">
                    Business Model
                  </label>
                  <select
                    value={businessType}
                    onChange={(e) => setBusinessType(e.target.value)}
                    className="w-full px-3.5 py-2.5 text-sm border border-[var(--color-border)] rounded-xl outline-none focus:ring-2 focus:ring-[var(--color-accent)]"
                  >
                    <option>SaaS / B2B Tech</option>
                    <option>E-commerce / D2C</option>
                    <option>Telecom & Media</option>
                    <option>Subscription Services</option>
                    <option>Enterprise Services & Consulting</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1.5">
                    Company Size
                  </label>
                  <select
                    value={companySize}
                    onChange={(e) => setCompanySize(e.target.value)}
                    className="w-full px-3.5 py-2.5 text-sm border border-[var(--color-border)] rounded-xl outline-none focus:ring-2 focus:ring-[var(--color-accent)]"
                  >
                    <option>1-10 employees</option>
                    <option>11-50 employees</option>
                    <option>50-250 employees</option>
                    <option>250+ enterprise</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1.5">
                    Primary Currency
                  </label>
                  <select
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value)}
                    className="w-full px-3.5 py-2.5 text-sm border border-[var(--color-border)] rounded-xl outline-none focus:ring-2 focus:ring-[var(--color-accent)]"
                  >
                    <option>INR (₹) - Indian Rupee (Paise math enabled)</option>
                    <option>USD ($) - US Dollar</option>
                    <option>EUR (€) - Euro</option>
                  </select>
                </div>
              </div>

              <div className="pt-4 border-t border-[var(--color-border)] flex items-center justify-end">
                <button
                  onClick={() => setStep("connect")}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[var(--color-ink)] text-white font-semibold text-sm hover:bg-black transition-all shadow-md"
                >
                  Continue to Connect Data
                  <ChevronRight size={16} />
                </button>
              </div>
            </motion.div>
          )}

          {/* STEP 2: CONNECT DATA */}
          {step === "connect" && (
            <motion.div
              key="connect"
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 20 }}
              className="bg-white p-8 rounded-2xl border border-[var(--color-border)] shadow-[var(--shadow-elevation-2)] space-y-6"
            >
              <div>
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[var(--color-accent-light)] text-[var(--color-accent)] text-xs font-semibold mb-2">
                  <Database size={13} />
                  Step 2 of 4
                </div>
                <h1 className="text-2xl font-bold text-[var(--color-ink)]">
                  Connect your financial data sources
                </h1>
                <p className="text-sm text-[var(--color-muted)] mt-1">
                  Upload spreadsheets, PDF invoices, DOCX contracts, photos/OCR, or select live webhooks.
                </p>
              </div>

              {/* Source Format Selector */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  { id: "csv", label: "CSV / Excel", icon: FileSpreadsheet },
                  { id: "pdf", label: "PDF / Invoices", icon: FileText },
                  { id: "ocr", label: "Image / Scans", icon: ImageIcon },
                  { id: "stream", label: "Live Stream", icon: Radio },
                ].map((fmt) => (
                  <button
                    key={fmt.id}
                    onClick={() => setSelectedFormat(fmt.id)}
                    className={`p-3.5 rounded-xl border text-left flex flex-col gap-2 transition-all ${
                      selectedFormat === fmt.id
                        ? "border-[var(--color-accent)] bg-[var(--color-accent-light)]/40 shadow-sm"
                        : "border-[var(--color-border)] hover:bg-gray-50"
                    }`}
                  >
                    <fmt.icon
                      size={20}
                      className={
                        selectedFormat === fmt.id
                          ? "text-[var(--color-accent)]"
                          : "text-gray-400"
                      }
                    />
                    <span className="text-xs font-semibold text-[var(--color-ink)]">
                      {fmt.label}
                    </span>
                  </button>
                ))}
              </div>

              {/* Drag & Drop Box */}
              <div className="border-2 border-dashed border-gray-200 rounded-2xl p-8 text-center bg-gray-50/50 hover:bg-gray-50 transition-colors">
                <div className="w-12 h-12 rounded-xl bg-white border border-gray-200 shadow-sm flex items-center justify-center mx-auto mb-3 text-[var(--color-accent)]">
                  <FileCode size={24} />
                </div>
                <h3 className="text-sm font-semibold text-[var(--color-ink)]">
                  Drag & drop your files here, or click to browse
                </h3>
                <p className="text-xs text-[var(--color-muted)] mt-1">
                  Supports .csv, .xlsx, .pdf, .docx, .png, .jpg (Max 50MB per batch)
                </p>
              </div>

              {/* Attached files list */}
              <div className="space-y-2">
                <div className="text-xs font-semibold text-[var(--color-muted)]">
                  Attached files for this ingestion job:
                </div>
                {uploadedFiles.map((file, i) => (
                  <div
                    key={i}
                    className="p-3 bg-white border border-[var(--color-border)] rounded-xl flex items-center justify-between text-xs"
                  >
                    <div className="flex items-center gap-2.5">
                      <FileSpreadsheet size={16} className="text-[var(--color-accent)]" />
                      <span className="font-semibold text-[var(--color-ink)]">{file}</span>
                    </div>
                    <span className="text-emerald-600 font-semibold bg-emerald-50 px-2 py-0.5 rounded">
                      Ready to parse
                    </span>
                  </div>
                ))}
              </div>

              <div className="pt-4 border-t border-[var(--color-border)] flex items-center justify-between">
                <button
                  onClick={() => setStep("setup")}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--color-muted)] hover:text-[var(--color-ink)]"
                >
                  <ArrowLeft size={14} /> Back
                </button>
                <button
                  onClick={() => setStep("mapping")}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[var(--color-ink)] text-white font-semibold text-sm hover:bg-black transition-all shadow-md"
                >
                  Inspect & Map Fields
                  <ChevronRight size={16} />
                </button>
              </div>
            </motion.div>
          )}

          {/* STEP 3: SCHEMA MAPPING & REVIEW */}
          {step === "mapping" && (
            <motion.div
              key="mapping"
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 20 }}
              className="bg-white p-8 rounded-2xl border border-[var(--color-border)] shadow-[var(--shadow-elevation-2)] space-y-6"
            >
              <div>
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[var(--color-accent-light)] text-[var(--color-accent)] text-xs font-semibold mb-2">
                  <Sparkles size={13} />
                  Step 3 of 4 · Automatic Schema Mapper
                </div>
                <h1 className="text-2xl font-bold text-[var(--color-ink)]">
                  Verify canonical revenue field mappings
                </h1>
                <p className="text-sm text-[var(--color-muted)] mt-1">
                  Our ingestion gateway automatically mapped source fields into the canonical database schema.
                </p>
              </div>

              {/* Validation Banner */}
              <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between text-xs">
                <div className="flex items-center gap-3">
                  <CheckCircle2 size={18} className="text-emerald-600 flex-shrink-0" />
                  <div>
                    <span className="font-bold text-emerald-950 block">
                      Data Quality Score: 98.4% Valid
                    </span>
                    <span className="text-emerald-700">
                      24,751 valid records · 0 orphaned keys · Whole-paise integers initialized
                    </span>
                  </div>
                </div>
                <span className="px-2.5 py-1 bg-white text-emerald-800 font-bold rounded-md border border-emerald-200 shadow-2xs">
                  PASSED
                </span>
              </div>

              {/* Mapping Table */}
              <div className="border border-[var(--color-border)] rounded-xl overflow-hidden text-xs">
                <table className="w-full text-left">
                  <thead className="bg-[var(--color-surface-2)] border-b border-[var(--color-border)] font-semibold text-[var(--color-muted)]">
                    <tr>
                      <th className="p-3">Source Column (Original)</th>
                      <th className="p-3">Mapped Canonical Field</th>
                      <th className="p-3">Detected Data Type</th>
                      <th className="p-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {Object.entries(mapping).map(([source, target]) => (
                      <tr key={source} className="hover:bg-gray-50/60">
                        <td className="p-3 font-semibold text-[var(--color-ink)]">{source}</td>
                        <td className="p-3 font-mono text-[var(--color-accent)]">{target}</td>
                        <td className="p-3 text-gray-500">
                          {target.includes("ts")
                            ? "Timestamp (ISO)"
                            : target.includes("paise")
                            ? "Integer (Paise)"
                            : "String (Text)"}
                        </td>
                        <td className="p-3">
                          <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                            <Check size={13} /> Auto-Mapped
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="pt-4 border-t border-[var(--color-border)] flex items-center justify-between">
                <button
                  onClick={() => setStep("connect")}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--color-muted)] hover:text-[var(--color-ink)]"
                >
                  <ArrowLeft size={14} /> Back
                </button>
                <button
                  onClick={startScan}
                  className="inline-flex items-center gap-2 px-7 py-3 rounded-xl bg-[var(--color-ink)] text-white font-semibold text-sm hover:bg-black transition-all shadow-md"
                >
                  Run Process Twin Scan
                  <Sparkles size={16} />
                </button>
              </div>
            </motion.div>
          )}

          {/* STEP 4: INITIAL SCANNING SIMULATION */}
          {step === "scan" && (
            <motion.div
              key="scan"
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              className="bg-white p-10 rounded-2xl border border-[var(--color-border)] shadow-[var(--shadow-elevation-2)] text-center space-y-6"
            >
              <div className="w-16 h-16 rounded-2xl bg-[var(--color-accent-light)] text-[var(--color-accent)] flex items-center justify-center mx-auto shadow-sm">
                <RefreshCw size={32} className="animate-spin" />
              </div>

              <div>
                <h1 className="text-2xl font-bold text-[var(--color-ink)]">
                  Analyzing Revenue Process Twin...
                </h1>
                <p className="text-sm text-[var(--color-muted)] mt-1">
                  Scanning contract pricing rules, invoice integrity, and payment timing events.
                </p>
              </div>

              {/* Progress Bar */}
              <div className="space-y-2">
                <div className="w-full bg-gray-100 rounded-full h-3 overflow-hidden">
                  <motion.div
                    className="bg-[var(--color-accent)] h-full rounded-full"
                    animate={{ width: `${scanProgress}%` }}
                    transition={{ duration: 0.3 }}
                  />
                </div>
                <div className="flex justify-between text-xs font-semibold text-[var(--color-muted)]">
                  <span>Progress: {scanProgress}%</span>
                  <span>{scanProgress === 100 ? "Completed" : "Processing..."}</span>
                </div>
              </div>

              {/* Live Log Stream */}
              <div className="p-4 bg-gray-950 text-emerald-400 font-mono text-xs rounded-xl text-left shadow-inner space-y-1.5 min-h-[140px]">
                {scanSteps.slice(0, scanStep + 1).map((msg, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <span className="text-gray-500">[{new Date().toLocaleTimeString()}]</span>
                    <span>{msg}</span>
                  </div>
                ))}
              </div>

              {scanProgress === 100 && (
                <motion.div
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="pt-4 flex flex-col items-center gap-3"
                >
                  <p className="text-sm text-[var(--color-muted)]">
                    Your workspace is ready. Upload your first dataset to begin detecting leakage.
                  </p>
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() => navigate("/data")}
                      className="inline-flex items-center gap-2 px-8 py-3.5 rounded-full bg-[var(--color-ink)] text-white font-bold text-sm hover:bg-black transition-all shadow-lg"
                    >
                      Upload Your First Dataset
                      <ArrowRight size={16} />
                    </button>
                    <button
                      onClick={() => navigate("/app")}
                      className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full border-2 border-[var(--color-border)] text-[var(--color-ink)] font-semibold text-sm hover:bg-gray-50 transition-all"
                    >
                      Skip to Dashboard
                    </button>
                  </div>
                </motion.div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </main>

      {/* Footer */}
      <footer className="max-w-5xl w-full mx-auto pt-6 border-t border-[var(--color-border)] flex items-center justify-between text-xs text-[var(--color-muted)]">
        <span>Revenue Process Twin Ingestion Gateway v2.4</span>
        <div className="flex items-center gap-4">
          <a href="#help" onClick={(e) => e.preventDefault()} className="hover:underline">Documentation</a>
          <a href="#security" onClick={(e) => e.preventDefault()} className="hover:underline">Security Standard</a>
        </div>
      </footer>
    </div>
  );
}
