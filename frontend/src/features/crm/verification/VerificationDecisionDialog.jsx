import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { useFormDiPanel } from "../../../context/FormDiPanelContext";
import { apiErrorText } from "../../../utils/apiError";
import { ALASAN_MIN_HURUF, alasanCukup, hitungHuruf } from "../customerReassign";
import { ambilFoto, bacaVerifikasi, putuskanVerifikasi } from "./verificationApi";

const KODE_BASI = ["VERIFIKASI_TIDAK_MENUNGGU", "SUDAH_TERVERIFIKASI"];
const BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const tanggal = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${d.getDate()} ${BULAN[d.getMonth()]} ${d.getFullYear()}`;
};
export const urlPeta = (lat, lng) => `https://www.google.com/maps?q=${lat},${lng}`;

/**
 * VerificationDecisionDialog — Admin Sales memutus bukti verifikasi toko (PLB-T10, spec §6.7): foto, "Diambil {nama} · {tanggal}",
 * tautan peta, akurasi; `Terverifikasi` atau `Tolak` (catatan ≥ 5 huruf). Foto dimuat sebagai blob lewat klien axios
 * (berotorisasi). 409 `VERIFIKASI_TIDAK_MENUNGGU`/`SUDAH_TERVERIFIKASI` → galat di pop-up dan `onStale()` (muat ulang meja).
 */
export default function VerificationDecisionDialog({ customerId, customerName = "", onClose, onDone, onStale, testId = "verification-decision" }) {
  const panel = useFormDiPanel();
  const [meta, setMeta] = useState(null);
  const [foto, setFoto] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    let hidup = true;
    let url = "";   // blob URL milik efek ini: dibuat hanya bila komponen masih hidup, direvoke saat bersih-bersih
    (async () => {
      try {
        const m = await bacaVerifikasi(customerId);
        if (hidup) setMeta(m);
        if (m?.has_photo) {
          const blob = await ambilFoto(customerId);
          if (hidup && blob && URL.createObjectURL) { url = URL.createObjectURL(blob); setFoto(url); }
        }
      } catch (e) { if (hidup) setErr(apiErrorText(e, "Bukti verifikasi belum bisa dimuat.")); }
    })();
    return () => { hidup = false; if (url && URL.revokeObjectURL) URL.revokeObjectURL(url); };
  }, [customerId]);

  const catatanOk = alasanCukup(note);
  const putus = async (hasil) => {
    if (busy || (hasil === "ditolak" && !catatanOk)) return;
    setBusy(true); setErr("");
    try {
      await putuskanVerifikasi(customerId, { hasil, note: note.trim() });
      onDone?.(`${customerName || "Toko"} ${hasil === "terverifikasi" ? "terverifikasi" : "ditolak verifikasinya"}.`);
    } catch (e) {
      setErr(apiErrorText(e, "Keputusan belum tersimpan."));
      if (e?.response?.status === 409 && KODE_BASI.includes(e?.response?.data?.detail?.code)) onStale?.();
    } finally { setBusy(false); }
  };

  const adaLokasi = meta?.lat != null && meta?.lng != null;
  const footer = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {!panel && <button type="button" className="secondary-button" disabled={busy} data-testid={`${testId}-cancel`} onClick={() => !busy && onClose?.()}>Batal</button>}
      <button type="button" className="secondary-button !border-kn-danger-text !text-kn-danger-text" disabled={busy || !catatanOk}
        data-testid="verification-reject" onClick={() => putus("ditolak")}>Tolak</button>
      <button type="button" className="primary-button" data-kerja-utama disabled={busy || !meta} data-testid="verification-approve"
        onClick={() => putus("terverifikasi")}>Terverifikasi</button>
    </div>
  );
  return (
    <FormModal open onClose={onClose} size="sm" icon={ShieldCheck} title="Verifikasi toko" subtitle={customerName}
      testId={testId} busy={busy} error={err} footer={footer}>
      <div className="space-y-3">
        {meta?.pengambil_adalah_anda && (
          <p role="status" data-testid="verification-self" className="rounded-md bg-kn-warning-soft px-3 py-2 text-fs-12 font-semibold text-kn-warning-text">
            Foto ini Anda kirim sendiri. Verifikasi perlu diputus orang lain.
          </p>
        )}
        {foto && <img src={foto} alt="Foto depan toko" className="max-h-72 w-full rounded-md border border-kn-divider object-contain" />}
        {meta && (
          <div className="space-y-0.5 text-fs-12 text-kn-text-2">
            <p data-testid="verification-by">Diambil {meta.captured_by_name || "-"}{meta.captured_at ? ` · ${tanggal(meta.captured_at)}` : ""}</p>
            {adaLokasi ? (
              <p>
                <a data-testid="verification-map" href={urlPeta(meta.lat, meta.lng)} target="_blank" rel="noreferrer" className="link-button">Buka peta</a>
                {meta.accuracy_m != null ? ` · akurasi ±${Math.round(meta.accuracy_m)} m` : ""}
              </p>
            ) : <p>Lokasi tidak dikirim.</p>}
          </div>
        )}
        <div>
          <label className="mb-1 block text-fs-12 font-medium text-kn-text-2" htmlFor={`${testId}-note`}>Catatan (wajib bila ditolak)</label>
          <input id={`${testId}-note`} data-testid="verification-note" value={note} className="field" placeholder="mis. foto bukan depan toko"
            onChange={(e) => setNote(e.target.value)} />
          <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="verification-note-count">
            {Math.min(hitungHuruf(note), ALASAN_MIN_HURUF)}/{ALASAN_MIN_HURUF} huruf
          </p>
        </div>
      </div>
    </FormModal>
  );
}
