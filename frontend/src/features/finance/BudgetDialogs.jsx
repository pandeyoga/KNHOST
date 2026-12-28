/**
 * BudgetDialogs — PK-39 (FY-12) · pop-up pagu anggaran (dipisah dari BudgetParts supaya berkas < 500 baris).
 *
 *  · `BudgetHistoryModal` — "Riwayat Pagu": GET /finance/budgets/{id}/history (terbaru dulu). Kolom Waktu · Oleh ·
 *    Perubahan · Alasan. Memuat / galat / kosong ("Belum ada perubahan.") dibedakan.
 *  · `BudgetEditModal` — ubah nominal pagu + "Alasan perubahan" (opsional) → masuk riwayat pagu (sebelum/sesudah).
 *  · `BudgetDetailModal` (G7-L5) — rincian satu pagu: angka, dokumen penyumbang komitmen & realisasi, catatan, dan aksinya
 *    (Riwayat, Ubah, Hapus) — dibuka dari klik baris.
 * Warna lewat token `kn-*`, huruf ≥ 12 px, tabel baku `data-table` di `table-wrap`.
 */
import { useCallback, useEffect, useState } from "react";
import { History, Pencil, Trash2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FormModal from "../../components/FormModal";
import MoneyInput from "../../components/MoneyInput";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import { sourceLabel } from "./glSourceLabels";
import { angkaRp } from "./ReportTable";

const BULAN = ["Tahunan", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
  "Oktober", "November", "Desember"];
const periodeText = (s) => `${BULAN[Number(s?.month) || 0] || "—"} ${s?.year || ""}`.trim();

/** Kalimat perubahan satu baris riwayat (nominal, periode, catatan). */
export function historyChange(h) {
  const b = h?.before || {};
  const a = h?.after || {};
  if (h?.action === "created") return `Dibuat · ${formatCurrency(a.amount)} · ${periodeText(a)}`;
  if (h?.action === "deleted") return `Dihapus · ${formatCurrency(b.amount)} · ${periodeText(b)}`;
  const parts = [];
  if (Number(b.amount) !== Number(a.amount)) parts.push(`Nominal ${formatCurrency(b.amount)} → ${formatCurrency(a.amount)}`);
  if (Number(b.month) !== Number(a.month) || Number(b.year) !== Number(a.year)) {
    parts.push(`Periode ${periodeText(b)} → ${periodeText(a)}`);
  }
  if ((b.note || "") !== (a.note || "")) parts.push("Catatan diubah");
  return parts.join(" · ") || "Disimpan tanpa perubahan nilai";
}

export function BudgetHistoryModal({ row, onClose }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setError(""); setRows(null);
    try {
      const r = await axios.get(`${API}/finance/budgets/${row.id}/history`);
      setRows(Array.isArray(r.data) ? r.data : []);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat riwayat pagu.")); setRows([]); }
  }, [row.id]);
  useEffect(() => { load(); }, [load]);

  return (
    <DetailPopup open onClose={onClose} testId="budget-history" title="Riwayat pagu"
      subtitle={`${row.label || row.key} (${row.key}), ${periodeText({ month: row.month, year: row.year || "" })}${row.entity_name ? `, ${row.entity_name}` : ""}`}>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="budget-history-error" />
      {(rows === null || !error) && (
        <ResponsiveTable testId="budget-history-table" rows={rows || []} loading={rows === null} rowTestId={(h) => `budget-history-row-${h.action}`}
          empty={<EmptyState compact testId="budget-history-empty" title="Belum ada perubahan." />}
          columns={[
            { key: "at", header: "Waktu", mobile: "title", render: (h) => formatDateTime(h.at) },
            { key: "by", header: "Oleh", mobile: "subtitle" },
            { key: "ubah", header: "Perubahan", wrap: true, render: historyChange },
            { key: "reason", header: "Alasan", wrap: true },
          ]} />
      )}
    </DetailPopup>
  );
}

function DaftarDokumen({ judul, docs, kosong, testId }) {
  return (
    <section data-testid={testId}>
      <h4 className="mb-1 text-fs-14 font-bold">{judul}</h4>
      <ResponsiveTable rows={docs || []} rowKey={(d, i) => `${d.ref || d.source_type}-${i}`} empty={<EmptyState compact title={kosong} />}
        columns={[
          { key: "ref", header: "Dokumen", mobile: "title", render: (d) => d.ref || sourceLabel(d.source_type) },
          { key: "jenis", header: "Jenis", mobile: "subtitle", render: (d) => (d.source_type ? sourceLabel(d.source_type) : "") },
          { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (d) => angkaRp(d.amount) },
        ]} />
    </section>
  );
}

export function BudgetDetailModal({ row, onClose, onEdit, onHistory, onDelete, lencana = null, akhiran = "", error = "", onDismissError }) {
  const angka = [["Anggaran", row.budget], ["Komitmen", row.committed], ["Realisasi", row.actual], ["Sisa", row.remaining]];
  return (
    <DetailPopup open onClose={onClose} error={error} onDismissError={onDismissError} testId="budget-detail" title={row.label || row.key} badges={lencana}
      subtitle={`${row.key}, ${periodeText({ month: row.month, year: row.year || "" })}${row.entity_name ? `, ${row.entity_name}` : ""}`}
      footer={(
        <div className="flex flex-wrap justify-end gap-2">
          <Button jenis="bahaya" icon={Trash2} testId={`budget-detail-delete${akhiran}`} onClick={() => onDelete(row)}>Hapus</Button>
          <Button icon={History} testId={`budget-detail-history${akhiran}`} onClick={() => onHistory(row)}>Riwayat</Button>
          <Button jenis="utama" icon={Pencil} testId={`budget-detail-edit${akhiran}`} onClick={() => onEdit(row)}>Ubah pagu</Button>
        </div>
      )}>
      <div className="space-y-4 text-fs-13">
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {angka.map(([label, v]) => (
            <div key={label}><dt className="text-kn-text-2">{label}</dt>
              <dd className={`text-fs-16 font-bold tabular-nums ${v < 0 ? "text-kn-danger-text" : ""}`}>{formatCurrency(v)}</dd></div>
          ))}
        </dl>
        {row.note && <p><span className="text-kn-text-2">Catatan: </span>{row.note}</p>}
        <DaftarDokumen testId={`budget-cdocs${akhiran}`} judul="Dokumen yang mengikat anggaran" docs={row.commitment_docs} kosong="Tidak ada pesanan atau pengajuan yang masih terbuka." />
        <DaftarDokumen testId={`budget-adocs${akhiran}`} judul="Dokumen realisasi" docs={row.actual_docs} kosong="Belum ada realisasi." />
      </div>
    </DetailPopup>
  );
}

export function BudgetEditModal({ row, busy = false, error = "", onSubmit, onCancel }) {
  const [amount, setAmount] = useState(String(row?.budget ?? ""));
  const [reason, setReason] = useState("");
  return (
    <FormModal open onClose={onCancel} size="md" icon={Pencil} testId="budget-edit-form"
      title={`Ubah pagu · ${row?.label || row?.key || ""}`}
      subtitle={`${row?.key || ""} · ${periodeText({ month: row?.month, year: row?.year || "" })}${row?.entity_name ? ` · ${row.entity_name}` : ""}`}
      onSubmit={() => onSubmit(row, Number(amount), reason.trim())} busy={busy} error={error} submitLabel="Simpan"
      submitDisabled={!amount || Number(amount) <= 0}
      submitTestId="budget-edit-submit" cancelTestId="budget-edit-cancel">
      <div className="grid gap-3">
        <div>
          <label className="field-label" htmlFor="budget-edit-amount">Nominal pagu (Rp) *</label>
          <MoneyInput testId="budget-edit-amount" className="field" value={amount} onChange={(v) => setAmount(v)} />
          <p className="mt-1 text-fs-12 text-kn-text-2">Sebelumnya {formatCurrency(row?.budget)}.</p>
        </div>
        <div>
          <label className="field-label" htmlFor="budget-edit-reason">Alasan perubahan (opsional)</label>
          <textarea id="budget-edit-reason" data-testid="budget-edit-reason" className="field" rows={2}
            value={reason} placeholder="Mis. revisi triwulan" onChange={(e) => setReason(e.target.value)} />
        </div>
      </div>
    </FormModal>
  );
}
