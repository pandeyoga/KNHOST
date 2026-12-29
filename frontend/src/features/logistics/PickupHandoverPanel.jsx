import { useState } from "react";
import { KeyRound, ShieldCheck, Copy, MessageCircle, EyeOff } from "lucide-react";
import Button from "../../components/Button";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { pickupHandover, waUrl } from "./logisticsApi";
import { formatDateTime } from "../../utils/formatters";

// Serah terima barang ke pelanggan yang AMBIL SENDIRI: petugas memasukkan kode pickup yang
// disebut pengambil + nama & no. identitas. Kode salah → barang TIDAK boleh diserahkan.
// `kirim(f)` = penyimpannya (bawaan: pengambilan versi lama); `tombol`, `tanya` = nama tombol dan pertanyaannya; `mati` = belum bisa diserahkan.
const TANYA = (f) => ({ title: "Serahkan barang ke pengambil?", description: `Diambil ${f.picker_name}${f.picker_id_no ? ` (identitas ${f.picker_id_no})` : ""}. Sesudah diserahkan tidak bisa dibatalkan.`, confirmLabel: "Serahkan" });
export default function PickupHandoverPanel({ d, canUpdate, canManage, onDone, kirim = null, tombol = "Serahkan barang", tanya = TANYA, mati = false, kabar = "Barang diserahkan. Kodenya cocok." }) {
  const [f, setF] = useState({ pickup_code: "", picker_name: "", picker_id_no: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const waText = `Halo ${d.customer_name}, pesanan ${d.order_number} sudah siap diambil di gudang${d.pickup_date ? ` (tanggal ${d.pickup_date})` : ""}. Sebutkan kode ${d.pickup_code} dan bawa identitas pengambil. Terima kasih.`;

  async function submit() {
    setErr("");
    if (!(await askConfirm(tanya(f)))) return;
    setBusy(true);
    try { await (kirim ? kirim(f) : pickupHandover(d.id, f)); await onDone(kabar); }
    catch (e) { setErr(apiErrorText(e, "Belum bisa diserahkan. Coba lagi.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="grid grid-cols-1 gap-3 rounded-lg border border-kn-divider p-3 mt-3" data-testid="pickup-panel">
      <p className="flex items-center gap-1.5 text-fs-14 font-semibold text-kn-text"><KeyRound size={16} aria-hidden="true" /> Diambil sendiri oleh pelanggan</p>
      {d.status === "prepared" && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="grid content-start gap-1.5 rounded-lg bg-kn-neutral-soft p-3" data-testid="pickup-code-box">
            <p className="field-label">Kode pengambilan</p>
            {d.pickup_code ? (<>
              <p className="font-mono text-fs-20 font-semibold text-kn-text" data-testid="pickup-code">{d.pickup_code}</p>
              <div className="flex flex-wrap gap-1.5">
                <Button kecil icon={Copy} testId="pickup-code-copy" onClick={() => navigator.clipboard?.writeText(d.pickup_code)}>Salin</Button>
                {d.receiver_phone && <a data-testid="pickup-code-wa" href={waUrl(d.receiver_phone, waText)} target="_blank" rel="noopener noreferrer" className="secondary-button btn-sm"><MessageCircle size={14} aria-hidden="true" /> Kirim lewat WA</a>}
              </div>
              <p className="text-fs-12 text-kn-text-2">Berikan kode ini ke pelanggan. Petugas gudang mencocokkan kode yang disebut pengambil.</p>
            </>) : (
              <p className="flex items-start gap-1.5 text-fs-13 text-kn-text" data-testid="pickup-code-hidden"><EyeOff size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> Minta pengambil menyebutkan kode yang diterimanya dari sales.</p>
            )}
            {d.pickup_attempts > 0 && <p className="text-fs-12 text-kn-danger-text" data-testid="pickup-attempts">{d.pickup_attempts} kali kode salah dimasukkan.</p>}
          </div>
          <div className="grid grid-cols-1 content-start gap-2" data-testid="pickup-handover-form">
            {canUpdate ? (<>
              <label className="block"><span className="field-label">Kode dari pengambil *</span>
                <input data-testid="pickup-input-code" className="field font-mono" autoComplete="off" value={f.pickup_code} onChange={set("pickup_code")} maxLength={12} /></label>
              <label className="block"><span className="field-label">Nama pengambil *</span>
                <input data-testid="pickup-input-name" className="field" autoComplete="off" value={f.picker_name} onChange={set("picker_name")} /></label>
              <label className="block"><span className="field-label">Nomor KTP atau SIM (disarankan)</span>
                <input data-testid="pickup-input-id" className="field" autoComplete="off" value={f.picker_id_no} onChange={set("picker_id_no")} /></label>
              <label className="block"><span className="field-label">Catatan</span>
                <input data-testid="pickup-input-note" className="field" value={f.note} onChange={set("note")} /></label>
              {err && <p className="text-fs-13 text-kn-danger-text" role="alert" data-testid="pickup-error">{err}</p>}
              <Button jenis="utama" icon={ShieldCheck} sibuk={busy} testId="pickup-submit" disabled={mati || f.pickup_code.trim().length < 4 || f.picker_name.trim().length < 2} onClick={submit}>{tombol}</Button>
            </>) : <p className="text-fs-13 text-kn-text-2">Serah terima dilakukan petugas gudang saat pelanggan datang.</p>}
          </div>
        </div>
      )}
      {d.pod && (
        <p className="text-fs-13 text-kn-text" data-testid="pickup-pod-info">
          {[`Diserahkan ke ${d.pod.receiver_name}`, d.pod.id_no && `identitas ${d.pod.id_no}`, formatDateTime(d.pod.received_at), `oleh ${d.pod.by}`, d.pod.verified_by_code && "kode cocok"].filter(Boolean).join(" · ")}
        </p>
      )}
    </div>
  );
}
