/**
 * UomConversionParts (FASE B) — bagian tampilan layar “Konversi Satuan”.
 * Dipisah dari view utama agar tiap file di bawah batas guardrail (<500 baris).
 */
import { stripInternalCodes } from "../../../utils/cleanText";
import { Pencil, Power } from "lucide-react";
import { IconButton } from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { SOURCE_LABEL } from "../../../hooks/useUomConversions";
import { formatDateTime, formatPct, formatDecimal } from "../../../utils/formatters";

// Label tampilan dari katalog server ("Faktor tetap (fisika/standar)" → "Faktor tetap").
// Kode mentah (fixed / gsm_width / length…) TIDAK boleh tampil ke pengguna.
const shortLabel = (list, value) => {
  const hit = (list || []).find((x) => x.value === value);
  return hit ? String(hit.label).split(" (")[0] : "";
};
const fmtNum = (v, digits = 6) => Number(v).toLocaleString("id-ID", { maximumFractionDigits: digits });
// Catatan otomatis "1 cm = 0.01 meter" hanya mengulang kolom Faktor → tidak ditampilkan lagi.
const isAutoNote = (text) => /^1\s+\S+\s*=\s*[\d.,]+\s+\S+$/.test(String(text || "").trim());

/** Satu baris ringkasan: jumlah aturan aktif per jenis dan toleransi selisih yang berlaku. */
export function RingkasanAturan({ rules, settings }) {
  const aktif = rules.filter((r) => r.status === "active");
  const jenis = (k) => aktif.filter((r) => r.kind === k).length;
  return (
    <p className="text-fs-14 text-kn-text-2" data-testid="uom-ringkasan">
      {aktif.length} aturan aktif dari {rules.length}: {jenis("fixed")} faktor tetap, {jenis("pack")} ukuran kemasan.
      {" "}Selisih diperingatkan di {formatDecimal(settings?.warn_pct ?? 0)}% dan ditolak di {formatDecimal(settings?.block_pct ?? 0)}%.
    </p>
  );
}

export function RuleTable({ rules, onEdit, onToggle, canEdit, busyId, loading = false, filtered = false, onReset, footer = null,
  kinds = [], dimensions = [], formulas = [] }) {
  return (
    <ResponsiveTable testId="uom-rules" what="aturan konversi" rows={rules} loading={loading} filtered={filtered} onReset={onReset} footer={footer}
      rowTestId={(r) => `uom-rule-row-${r.from_unit}-${r.to_unit}`} empty="Belum ada aturan konversi antar satuan." columns={[
        { key: "konversi", header: "Konversi", render: (r) => `${r.from_unit} ke ${r.to_unit}` },
        { key: "kind", header: "Jenis", mobile: "subtitle", render: (r) => shortLabel(kinds, r.kind) || "Lainnya" },
        { key: "factor", header: "Faktor", align: "right", render: (r) => (r.kind === "formula" ? (shortLabel(formulas, r.formula) || "Formula produk")
          : `1 ${r.from_unit} = ${fmtNum(r.factor, 8)} ${r.to_unit}`) },
        { key: "dimension", header: "Dimensi", render: (r) => shortLabel(dimensions, r.dimension) || "—" },
        { key: "note", header: "Catatan", wrap: true, render: (r) => {
          const isi = isAutoNote(r.note || r.label) ? "" : stripInternalCodes(r.note || r.label);
          return [isi, r.source === "standard" && "aturan standar"].filter(Boolean).join(", ") || "—";
        } },
        { key: "status", header: "Status", mobile: "badge", render: (r) => (r.status === "active" ? <StatusBadge tone="success" label="Aktif" /> : <StatusBadge tone="neutral" label="Nonaktif" />) },
      ]} actions={canEdit ? (r) => (
        <span className="inline-flex gap-1">
          <IconButton icon={Pencil} label={`Ubah aturan ${r.from_unit} ke ${r.to_unit}`} testId={`uom-rule-edit-${r.id}`} onClick={() => onEdit(r)} />
          <IconButton icon={Power} label={`${r.status === "active" ? "Nonaktifkan" : "Aktifkan"} aturan ${r.from_unit} ke ${r.to_unit}`} testId={`uom-rule-toggle-${r.id}`}
            disabled={busyId === r.id} onClick={() => onToggle(r)} />
        </span>
      ) : undefined} />
  );
}

export function UsageTable({ usage, loading = false }) {
  return (
    <ResponsiveTable testId="uom-usage" what="riwayat konversi" rows={usage} rowKey={(u, i) => i} loading={loading} rowTestId={(u, i) => `uom-usage-row-${i}`}
      empty="Belum ada riwayat konversi. Riwayat tercatat saat permintaan pembelian, pesanan pembelian, atau penerimaan memakai satuan selain satuan dasar barang." columns={[
        { key: "number", header: "Dokumen", render: (u) => <>{u.number || "—"}<span className="block text-fs-12 font-normal text-kn-text-2">{u.doc_type}</span></> },
        { key: "sku", header: "SKU", mobile: "subtitle" },
        /* G4-20 — angka id-ID (dulu "109.36" bertitik di samping faktor "1,093613"). */
        { key: "konversi", header: "Konversi", render: (u) => <>{fmtNum(u.doc_qty, 4)} {u.doc_uom} menjadi <b>{fmtNum(u.base_qty, 4)} {u.base_uom}</b></> },
        { key: "factor", header: "Faktor", align: "right", render: (u) => (u.factor == null ? "—" : fmtNum(u.factor)) },
        { key: "source", header: "Sumber", render: (u) => <>{SOURCE_LABEL[u.source] || "Lainnya"}{u.source_migrated && <span className="block text-fs-12 text-kn-text-2">dari data lama</span>}</> },
        { key: "variance", header: "Selisih", align: "right", render: (u) => (u.variance?.level && u.variance.level !== "ok" ? (
          <span className={u.variance.level === "block" ? "text-kn-danger-text" : "text-kn-warning-text"}>{formatPct(u.variance.variance_pct, 2)}{u.variance.overridden ? ", ditimpa" : ""}</span>
        ) : "—") },
        { key: "converted_at", header: "Waktu", render: (u) => formatDateTime(u.converted_at) },
      ]} />
  );
}
