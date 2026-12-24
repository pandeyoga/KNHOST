/**
 * TraceBackfill — "Susun ulang relasi dokumen lama" (alat admin, `pdf_template.manage`; M42: di luar kolom kerja, kini jendela
 * dari menu Lainnya). Membentuk tautan dari kolom penghubung yang MEMANG sudah ada; tidak mengarang relasi.
 * Periksa dulu tidak mengubah data; tombol terapkan baru muncul sesudah jumlah tautannya terlihat.
 */
import { useState } from "react";
import { CheckCircle2, SearchCheck } from "lucide-react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import OkNotice from "../../../components/OkNotice";
import { errText, runBackfill } from "./traceApi";

export default function TraceBackfill({ onDone, onClose }) {
  const [busy, setBusy] = useState("");
  const [dry, setDry] = useState(null);
  const [applied, setApplied] = useState(null);
  const [err, setErr] = useState("");

  const jalankan = async (nama, kerja, gagal) => {
    setBusy(nama); setErr("");
    try { await kerja(); } catch (e) { setErr(errText(e, gagal)); } finally { setBusy(""); }
  };
  const check = () => jalankan("dry", async () => { setApplied(null); setDry(await runBackfill(true)); }, "Gagal memeriksa relasi.");
  const apply = () => jalankan("apply", async () => {
    const res = await runBackfill(false);
    setApplied(res);
    setDry(await runBackfill(true));
    if (onDone) onDone(res);
  }, "Gagal menyusun relasi.");
  const ada = Number(dry?.would_add) > 0;

  return (
    <FormModal open onClose={onClose} size="sm" title="Susun ulang relasi dokumen lama" testId="trace-backfill" busy={!!busy} error={err}
      footer={(
        <div className="flex justify-end gap-2">
          <Button jenis={ada ? "biasa" : "utama"} icon={SearchCheck} sibuk={busy === "dry"} disabled={!!busy} onClick={check} testId="trace-backfill-dry">Periksa dulu</Button>
          {ada && <Button jenis="utama" icon={CheckCircle2} sibuk={busy === "apply"} disabled={!!busy} onClick={apply} testId="trace-backfill-apply">Terapkan {dry.would_add} tautan</Button>}
        </div>
      )}>
      <p className="text-fs-13 text-kn-text-2">Menautkan dokumen yang dibuat sebelum jejak dokumen ada. Memeriksa tidak mengubah data, dan alat ini aman dijalankan berulang.</p>
      {dry && (
        <div className="mt-3" data-testid="trace-backfill-result">
          <p className="text-fs-14 font-semibold">{ada ? `${dry.would_add} tautan belum tercatat.` : "Semua relasi sudah lengkap."}</p>
          <p className="text-fs-13 text-kn-text-2">{dry.candidates} hubungan diperiksa, {dry.skipped} dilewati karena dokumennya sudah tidak ada atau kembar.</p>
        </div>
      )}
      {applied && <div className="mt-3"><OkNotice message={`${applied.written} tautan ditulis.`} testId="trace-backfill-applied" /></div>}
    </FormModal>
  );
}
