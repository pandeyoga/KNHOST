import { Check } from "lucide-react";
import { STATUS, STEPS } from "./grnApi";
import StatusBadge from "../../../components/StatusBadge";

// FIX-8 (KN_37 §8) — lencana status GRN = StatusBadge baku (ikon + teks + warna token; label ranah "grn" di
// kosakata tunggal `utils/statusVocab.js`, istilah sama persis).
export function GrnStatusBadge({ status, testId }) {
  return <StatusBadge status={status} domain="grn" testId={testId} />;
}

// UAT 24 Okt (audit UI tahap 2) — dokumen Ditutup dulu menampilkan langkah "5 Ditutup" sebagai langkah AKTIF (bukan
// selesai); dokumen Dibatalkan/Ditolak tidak bertanda apa pun di stepper. Kini Ditutup = semua langkah selesai,
// Dibatalkan/Ditolak = lencana merah/abu di ujung stepper.
const TERMINAL = { cancelled: "Dibatalkan", rejected: "Ditolak" };
export function GrnStepper({ status }) {
  const idx = status === "closed" ? STEPS.length
    : STEPS.indexOf(status === "closing" ? "reconcile" : status === "reading" ? "draft" : status);
  return (
    <ol data-testid="grn-stepper" className="flex max-w-full items-center gap-1 overflow-x-auto whitespace-nowrap text-fs-12 font-semibold">
      {STEPS.map((s, i) => {
        const done = idx > i, cur = idx === i;
        return (
          <li key={s} className="flex items-center gap-1">
            <span className={`flex h-5 w-5 items-center justify-center rounded-full border ${done ? "border-kn-success-text bg-kn-success-solid text-white" : cur ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider text-kn-text-2"}`}>
              {done ? <Check size={11} /> : i + 1}
            </span>
            <span className={cur ? "text-kn-action" : done ? "text-kn-success-text" : "text-kn-text-2"}>{STATUS[s].label}</span>
            {i < STEPS.length - 1 && <span className="mx-1 h-px w-5 bg-kn-neutral-soft" />}
          </li>
        );
      })}
      {TERMINAL[status] && (
        <li className="ml-1 flex items-center" data-testid="grn-stepper-terminal">
          <StatusBadge status={status} domain="grn" label={TERMINAL[status]} />
        </li>
      )}
    </ol>
  );
}

export function Field({ label, children, hint }) {
  return (
    <label className="block text-fs-12 font-semibold text-kn-neutral">
      <span className="mb-1 block">{label}</span>
      {children}
      {hint && <span className="mt-0.5 block text-fs-12 font-normal text-kn-text-2">{hint}</span>}
    </label>
  );
}

export function ErrorBox({ text, testId = "grn-error" }) {
  if (!text) return null;
  return <p data-testid={testId} className="rounded-lg border border-kn-divider bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text">{text}</p>;
}

// UAT 24 Okt (P16.1) — isian GRN = `.field` design-system (dulu kelas 12px buatan sendiri).
export const inputCls = "field";
