/**
 * PREP-A (K-OPN-06) — Perbaikan master produk lewat lembar kerja.
 * Alur: unduh lembar (semua produk yang terlihat + stok lama + dokumen terbuka + saran duplikat) → MD/klien
 * mengisi kolom tindakan → unggah = PRATINJAU (tidak menulis apa pun; galat per baris) → Terapkan = satu batch
 * berjejak → Batalkan (alasan wajib). SKU tidak pernah diubah; stok tidak dipindah (didaftarkan ulang dari fisik).
 * Izin: unduh `product.export`; pratinjau/terapkan/batalkan `product.update` (server tetap menegakkan).
 */
import { useCallback, useEffect, useState } from "react";
import { Download, FileUp } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import { askConfirm, askReason, REASON_MIN_LENGTH } from "../../services/confirmService";
import { masterCleanupApi as api, blobErrorText, saveBlob, BATCH_STATUS, ROLLBACKABLE } from "./masterCleanupApi";
import MasterCleanupPreview from "./MasterCleanupPreview";

export default function MasterCleanupPanel({ canExport = false, canUpdate = false }) {
  const [file, setFile] = useState(null);
  const [pv, setPv] = useState(null);
  const [note, setNote] = useState("");
  const [batches, setBatches] = useState([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadBatches = useCallback(async () => {
    if (!canUpdate) return;
    try { setBatches(await api.batches()); } catch (e) { setError(apiErrorText(e, "Riwayat perbaikan gagal dimuat.")); }
  }, [canUpdate]);
  useEffect(() => { loadBatches(); }, [loadBatches]);

  const run = async (kind, fn) => {
    setBusy(kind); setError(""); setNotice("");
    try { await fn(); } catch (e) { setError(kind === "download" ? await blobErrorText(e, "Gagal mengunduh lembar.") : apiErrorText(e, "Gagal memproses.")); }
    finally { setBusy(""); }
  };
  const download = () => run("download", async () => {
    const res = await api.sheet("xlsx");
    setNotice(`Lembar diunduh: ${saveBlob(res, "perbaikan_master_produk.xlsx")}. Isi kolom kuning lalu unggah kembali.`);
  });
  const preview = () => run("preview", async () => { setPv(await api.preview(file)); });
  const apply = async () => {
    const s = pv.summary;
    const ok = await askConfirm({
      title: `Terapkan ${s.changes} perubahan master?`, danger: true, confirmLabel: "Terapkan", testId: "mc-apply-confirm",
      message: `Ganti nama ${s.GANTI_NAMA}, ganti kode ${s.GANTI_KODE}, gabung ${s.GABUNG_KE}, nonaktifkan ${s.NONAKTIFKAN}. `
        + "Kode lama tidak diubah dan stok tidak dipindah. Perubahan ini bisa dibatalkan dari riwayat.",
    });
    if (!ok) return;
    run("apply", async () => {
      const b = await api.apply({ actions: pv.actions, preview_signature: pv.preview_signature, note: note.trim(), source_filename: pv.source_filename });
      setNotice(`${b.id}: ${BATCH_STATUS[b.status] || b.status}, ${b.changed} perubahan${b.failed?.length ? `, ${b.failed.length} baris gagal` : ""}.`);
      setPv(null); setFile(null); setNote("");
      await loadBatches();
    });
  };
  const rollback = async (b) => {
    const reason = await askReason({ title: `Batalkan perubahan ${b.id}?`, confirmLabel: "Batalkan perubahan", danger: true,
      message: "Nama, status, dan penanda “digantikan oleh” dikembalikan. Produk berkode baru dihapus bila belum dipakai, dinonaktifkan bila sudah.",
      reasonLabel: "Alasan pembatalan", reasonRequired: true, reasonMinLength: REASON_MIN_LENGTH, testId: "mc-rollback-dialog" });
    if (!reason || reason.trim().length < REASON_MIN_LENGTH) return;
    run("rollback", async () => {
      const r = await api.rollback(b.id, reason.trim());
      setNotice(`${b.id} dibatalkan: ${(r.rollback_done || []).length} dipulihkan, ${(r.rollback_skipped || []).length} dilewati.`);
      await loadBatches();
    });
  };

  return (
    <Kotak testId="master-cleanup-panel" judul="Perbaikan master produk" kelasIsi="space-y-3 text-fs-13"
      bantuan="Kode lama tidak pernah diubah: kode yang salah diganti produk baru berkode benar, kode lamanya ditandai “digantikan oleh”. Stok lama tidak dipindah, tetapi didaftarkan ulang dari fisik saat opname awal.">
      <p className="text-kn-text-2">Unduh lembar, isi kolom kuning “tindakan” (PERTAHANKAN, GANTI_NAMA, GANTI_KODE, GABUNG_KE, atau NONAKTIFKAN), lalu unggah untuk
        memeriksanya dulu. Data baru berubah sesudah Anda menerapkannya, dan masih bisa dibatalkan.</p>
      <div className="flex flex-wrap items-center gap-2">
        {canExport && <Button testId="mc-download" icon={Download} sibuk={busy === "download"} disabled={!!busy} onClick={download}>Unduh lembar</Button>}
        {canUpdate && <>
          <label className="secondary-button cursor-pointer" data-testid="mc-file-label">
            <FileUp size={16} aria-hidden="true" /> {file ? "Ganti berkas" : "Pilih berkas (.xlsx atau .csv)"}
            <input type="file" accept=".xlsx,.csv" className="sr-only" data-testid="mc-file"
              onChange={(e) => { setFile(e.target.files?.[0] || null); setPv(null); }} />
          </label>
          <span data-testid="mc-file-name" className="max-w-[240px] truncate text-kn-text-2">{file ? file.name : "Belum ada berkas"}</span>
          <Button testId="mc-preview-btn" jenis={pv ? "biasa" : "utama"} sibuk={busy === "preview"} disabled={!file || !!busy} onClick={preview}>Periksa lembar</Button>
        </>}
        {!canExport && !canUpdate && <span data-testid="mc-no-access" className="text-kn-text-2">Anda perlu izin mengekspor atau mengubah produk.</span>}
      </div>
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="mc-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="mc-notice" />
      {pv && (
        <div data-testid="mc-preview" className="space-y-2">
          <MasterCleanupPreview pv={pv} />
          {canUpdate && (
            <div className="flex flex-wrap items-end gap-2">
              <label className="min-w-[240px] flex-1"><span className="field-label">Catatan perubahan (wajib, paling sedikit 5 huruf)</span>
                <input data-testid="mc-note" className="field w-full" value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="Contoh: Perapian master sebelum opname Gedung A" /></label>
              <Button testId="mc-apply" jenis="utama" sibuk={busy === "apply"} disabled={!!busy || !pv.can_apply || note.trim().length < REASON_MIN_LENGTH} onClick={apply}>
                Terapkan {pv.summary.changes} perubahan</Button>
            </div>
          )}
          {!pv.can_apply && <p data-testid="mc-cannot-apply" className="text-kn-warning-text">{pv.summary.errors ? `Perbaiki ${pv.summary.errors} kesalahan di lembar lalu unggah ulang.` : "Tidak ada perubahan untuk diterapkan."}</p>}
        </div>
      )}
      {canUpdate && batches.length > 0 && (
        <div data-testid="mc-batches">
          <h3 className="font-semibold">Riwayat perbaikan</h3>
          {batches.map((b) => (
            <div key={b.id} data-testid={`mc-batch-${b.id}`} className="flex flex-wrap items-center justify-between gap-2 border-t border-kn-divider py-2">
              <div className="min-w-0">
                <p>{b.id}, <span data-testid={`mc-batch-status-${b.id}`} className="font-semibold">{BATCH_STATUS[b.status] || b.status}</span></p>
                <p className="text-fs-12 text-kn-text-2">{[`${b.changed ?? b.n_changes ?? 0} perubahan`, (b.failed || []).length && `${b.failed.length} gagal`, b.applied_by, formatDateTime(b.applied_at || b.created_at)].filter(Boolean).join(", ")}</p>
                {b.note && <p className="text-fs-12 text-kn-text-2">Catatan: {b.note}</p>}
                {b.rollback_reason && <p className="text-fs-12 text-kn-text-2">Alasan dibatalkan: {b.rollback_reason}</p>}
              </div>
              {ROLLBACKABLE.includes(b.status) && <Button kecil testId={`mc-rollback-${b.id}`} disabled={!!busy} onClick={() => rollback(b)}>Batalkan</Button>}
            </div>
          ))}
        </div>
      )}
    </Kotak>
  );
}
