/**
 * myApprovalsParts — potongan tampilan panel **Matriks divisi** (dulu layar "Persetujuan Saya", PS-20 / D-14).
 */
import { FileCheck2, Layers3, ShoppingBag, ClipboardCheck, Factory } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { formatCurrency } from "../../utils/formatters";
import { actorLabel } from "../../utils/actorLabel";
import { roleLabel } from "../../config/roles";

export const STAGE_META = {
  design_acc: { label: "ACC Desain", icon: FileCheck2 },
  sample_acc: { label: "ACC Sample", icon: Layers3 },
  po_custom: { label: "PO Custom", icon: ShoppingBag },
  purchase_request: { label: "Permintaan Pembelian", icon: ClipboardCheck },
  makloon_claim: { label: "Klaim Selisih Makloon", icon: Factory },
};

// Audit UI 24 Okt (001) — catatan jejak keputusan sample kadang berisi KODE alasan (backend menulis
// `reason_code` sebagai catatan bila catatan kosong — routers/rnd.py `amx.record(... note=payload.note or
// payload.reason_code)`). Label sama dengan `DECISION_REASONS` di services/rnd_sample_service.py.
const DECISION_REASON_LABEL = {
  warna_paling_dekat: "Warna paling dekat dengan target",
  mutu_terbaik: "Mutu/handfeel terbaik",
  harga_terbaik: "Harga terbaik pada mutu setara",
  lead_time: "Lead time paling cepat",
  kapasitas: "Kapasitas produksi memadai",
  permintaan_pelanggan: "Diminta pelanggan",
};
const noteLabel = (n) => DECISION_REASON_LABEL[String(n || "").trim()] || n;

export function fmtDate(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("id-ID",
      { day: "2-digit", month: "short", year: "2-digit" });
  } catch { return "—"; }
}

function fmtWaktu(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("id-ID",
      { timeZone: "Asia/Jakarta", day: "2-digit", month: "short",
        hour: "2-digit", minute: "2-digit" });
  } catch { return "—"; }
}

/** Rantai tingkat persetujuan (mis. Manajer lalu Direksi) sebagai teks: "1. Manajer ✓, 2. Direksi". */
const levelText = (t) => String(t || "").replace(/\bManager\b/g, "Manajer").replace(/\bOwner\b/g, "Pemilik");
export function ChainPills({ chain = [], level = 1, total = 1, label = "" }) {
  if (!chain.length) return <span>{level} dari {total}{label ? ` (${levelText(label)})` : ""}</span>;
  return (
    <span>
      {chain.map((lv, i) => (
        <span key={lv.level} className={lv.status === "approved" ? "text-kn-success-text" : undefined}>
          {i ? ", " : ""}{lv.level}. {levelText(lv.label)}{lv.status === "approved" ? " ✓" : ""}
        </span>
      ))}
    </span>
  );
}

/** Aturan matriks yang sedang berlaku (penegakan, cakupan, pemisahan tugas, batas Direksi, peran saya) dalam satu baris. */
export function EnforcementPills({ cfg = {}, actorRole }) {
  return (
    <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="my-approvals-enforcement">
      Penegakan: {cfg.mode_label || "—"} · Cakupan: {cfg.scope_label || "—"} · Pemisahan tugas: {cfg.sod ? "aktif" : "nonaktif"} ·
      {" "}PO custom ke Direksi mulai {formatCurrency(cfg.po_custom_direksi_min || 0)} · Anda: {actorRole || "—"}
    </p>
  );
}

const KOLOM_JEJAK = [
  { key: "doc_number", header: "Dokumen", mobile: "title", render: (r) => <span className="font-semibold">{r.doc_number || "—"}</span> },
  { key: "stage_label", header: "Tahap", mobile: "subtitle", render: (r) => `${r.stage_label || ""} (tingkat ${r.level})` },
  { key: "actor_name", header: "Oleh", lebar: 190,
    render: (r) => `${actorLabel(r.actor_name)}${r.actor_role ? ` (${roleLabel(r.actor_role)})` : ""}` },
  { key: "outcome", header: "Hasil", mobile: "badge", render: (r) => <StatusBadge tone={r.violation ? "danger" : "success"} label={r.outcome || r.action} /> },
  { key: "note", header: "Catatan", lebar: 220, render: (r) => noteLabel(r.note) },
  { key: "created_at", header: "Waktu", align: "right", render: (r) => fmtWaktu(r.created_at) },
];

/** Jejak persetujuan (siapa memutus apa, termasuk percobaan yang ditolak sistem). */
export function ApprovalLogSection({ rows = [], onlyViolations, onToggleViolations }) {
  const d = useDaftarLokal(rows, null, { pageSize: 10, reset: String(onlyViolations) });
  return (
    <section className="mt-6">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-fs-14 font-semibold text-kn-text">Jejak persetujuan</h3>
        <label className="flex min-h-touch items-center gap-2 text-fs-13 text-kn-text sm:min-h-0">
          <input type="checkbox" checked={onlyViolations} data-testid="my-approvals-log-violations"
            onChange={(e) => onToggleViolations(e.target.checked)} />
          Hanya percobaan yang ditolak
        </label>
      </div>
      <ResponsiveTable testId="my-approvals-log" columns={KOLOM_JEJAK} rows={d.pageRows} what="jejak"
        empty={<EmptyState compact testId="my-approvals-log-state" title="Belum ada jejak keputusan." />}
        footer={rows.length > 10 && (
          <PaginationBar {...d.pager} testId="my-approvals-log-pager" label="keputusan" pageSizeOptions={[10, 20, 50]}
            exportConfig={{ filename: "jejak-persetujuan", rows: d.pageRows, fetchAll: async () => rows, columns: [
              { key: "created_at", header: "Waktu", type: "datetime" }, { key: "stage_label", header: "Tahap" }, { key: "level", header: "Tingkat" },
              { key: "doc_number", header: "Dokumen" }, { header: "Oleh", get: (r) => actorLabel(r.actor_name, "") },
              { header: "Hasil", get: (r) => r.outcome || r.action || "" }, { header: "Catatan", get: (r) => noteLabel(r.note) || "" }] }} />
        )} />
    </section>
  );
}
