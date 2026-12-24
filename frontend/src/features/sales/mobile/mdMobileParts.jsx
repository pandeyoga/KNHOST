/**
 * Potongan kecil bersama layar HP MD (`MobileMdViews`, `MobileMdBeli`, `MobileMdProducts`).
 * G7-L2 — lencana, pesan, dan isian memakai komponen baku; barisan tombol saringan diganti satu tombol "Saring" (`SaringHp`).
 */
import { ArrowLeft } from "lucide-react";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import StatusBadge from "../../../components/StatusBadge";
import { badgeGroup } from "../../sales_admin/workDeskApi";
import { useSubpageBack } from "./subpageBack";

export const list = (d) => (Array.isArray(d) ? d : d?.items || []);
export const fmtDate = (s) => (s ? new Date(s).toLocaleDateString("id-ID", { day: "2-digit", month: "short", year: "numeric" }) : "-");
export const fmtTgl = (s) => (s ? new Date(s).toLocaleDateString("id-ID", { day: "2-digit", month: "short" }) : "");

/** Kelompok nada meja kerja → nada lencana baku. */
export const NADA = { danger: "danger", warn: "warning", ok: "success", info: "info", mute: "neutral" };
export const Pill = ({ label, tone = "mute", testId }) => <StatusBadge tone={NADA[badgeGroup(tone)] || "neutral"} label={label} testId={testId} />;

/** Kembali dari rincian ke daftar: dipegang kepala layar HP; tombolnya sendiri hanya digambar di luar kerangka HP. */
export const Back = ({ label, onClick, testId, judul }) => (useSubpageBack(onClick, true, judul || "") ? null
  : <button type="button" className="m-subpage-back" onClick={onClick} data-testid={testId}><ArrowLeft size={17} /> {label}</button>);

export const Field = ({ label, req, hint, children }) => (
  <label className="block">
    <span className="field-label">{label}{req ? " *" : " (opsional)"}</span>
    {children}
    {hint ? <span className="mt-1 block text-fs-12 text-kn-text-2">{hint}</span> : null}
  </label>
);

export const Notice = ({ msg, testId, onDismiss }) => (!msg ? null
  : msg.ok ? <OkNotice message={msg.text} testId={testId} onDismiss={onDismiss} /> : <ErrorNotice message={msg.text} testId={testId} onDismiss={onDismiss} />);

/** Satu bagian kartu di rincian HP: judul kecil lalu isinya. */
export const Kotak = ({ judul, children, testId, className = "" }) => (
  <section className={`m-card p-4 text-fs-14 ${className}`} data-testid={testId}>
    {judul && <h3 className="mb-2 text-fs-14 font-semibold">{judul}</h3>}
    {children}
  </section>
);
