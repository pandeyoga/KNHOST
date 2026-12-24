/** DesignBadges — label HOLD & label proofing R&D yang seragam di kartu daftar dan halaman detail. */
import { FlaskConical, PauseCircle, PackageCheck } from "lucide-react";
import { PROOFING_STATE_META } from "../rndMeta";

export function HoldBadge({ design, testId, size = "sm" }) {
  if (!design?.on_hold) return null;
  const pad = size === "lg" ? "px-2.5 py-1 text-fs-12" : "px-1.5 py-0.5 text-fs-12";
  return (
    <span data-testid={testId} title={`Ditahan oleh ${design.hold?.by || "—"} · ${design.hold?.reason || ""}`}
      className={`inline-flex shrink-0 items-center gap-1 rounded font-bold ${pad} bg-kn-warning-soft text-kn-warning-text ring-1 ring-kn-warning-text`}>
      <PauseCircle size={size === "lg" ? 12 : 10} /> Ditahan
    </span>
  );
}

const ORIGIN_STYLE = { special_order: "bg-kn-action-soft text-kn-action", redesign: "bg-kn-danger-soft text-kn-danger-text", internal: "bg-kn-neutral-soft text-kn-text-2" };

export function OriginBadge({ design, testId, size = "sm" }) {
  const o = design?.origin || "internal";
  const pad = size === "lg" ? "px-2.5 py-1 text-fs-12" : "px-1.5 py-0.5 text-fs-12";
  return (
    <span data-testid={testId} className={`inline-flex shrink-0 items-center rounded font-semibold ${pad} ${ORIGIN_STYLE[o] || ORIGIN_STYLE.internal}`}>
      {design?.origin_label || "Desain internal"}
    </span>
  );
}

export function ProofingBadge({ design, testId, size = "sm", showDetail = false }) {
  const p = design?.proofing || { state: "none" };
  const m = PROOFING_STATE_META[p.state] || PROOFING_STATE_META.none;
  const pad = size === "lg" ? "px-2.5 py-1 text-fs-12" : "px-1.5 py-0.5 text-fs-12";
  const Icon = p.state === "master" ? PackageCheck : FlaskConical;
  return (
    <span data-testid={testId} title={p.detail || m.label} style={{ background: m.bg, color: m.fg }}
      className={`inline-flex max-w-full shrink-0 items-center gap-1 truncate rounded font-semibold ${pad}`}>
      <Icon size={size === "lg" ? 12 : 10} className="shrink-0" />
      <span className="truncate">{m.label}{showDetail && p.state !== "none" ? ` · ${p.detail}` : ""}</span>
    </span>
  );
}
