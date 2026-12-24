/**
 * PerkiraanSelesai — satu baris isian perkiraan di layar kerja pemegang tahap (G6-A): permintaan desain, sample, PO.
 *
 *   <PerkiraanSelesai jenis="sample" dok={sample} onSaved={(isi) => …} />
 *
 * Tampil hanya untuk dokumen milik pesanan khusus. `jenis` = "desain" | "sample" | "po". Tombol "Ubah" mengikuti izin yang sama
 * dengan `PATCH /api/perkiraan-selesai/{jenis}/{id}`; memundurkan tanggal wajib memilih sebabnya karena sales menerimanya. Catatan
 * bebas tidak ikut ke sales; di riwayat dokumennya ia tersimpan terpisah dan hanya terbaca divisinya (`catatanRiwayat`). Pilihannya sama dengan `SEBAB` di
 * `backend/services/special_order_perkiraan.py` (diperiksa `test_GB_G6-A_kabar.py`).
 */
import { useState } from "react";
import axios, { API } from "../services/apiClient";
import { canCurrent } from "../config/roles";
import { apiErrorText } from "../utils/apiError";
import { notifySuccess } from "../utils/feedback";
import { formatDate, todayWib } from "../utils/formatters";
import Button from "./Button";
import FormModal from "./FormModal";
import KNDatePicker from "./KNDatePicker";
import KNSelect from "./KNSelect";

const JENIS = {
  desain: { bawaan: "due_date", tutup: ["approved", "cancelled"], izin: [["design_request", "deliver"], ["design_request", "assign"]] },
  sample: { bawaan: "target_date", tutup: ["decided", "cancelled"], izin: [["rnd", "submit"]] },
  po: { bawaan: "expected_delivery_date", tutup: ["completed", "closed", "closed_short", "cancelled", "rejected"],
    izin: [["purchase_order", "update"], ["purchase_order", "create_bahan"]] },
};
export const SEBAB = {
  desain: { antrean: "Antrean desain sedang penuh", pelanggan: "Menunggu jawaban pelanggan", revisi: "Desain direvisi", lain: "Jadwal desain berubah" },
  sample: { pemasok_mundur: "Pemasok mundur", diulang: "Sample perlu diulang", bahan: "Bahan sample belum siap", pelanggan: "Menunggu jawaban pelanggan", lain: "Jadwal sample berubah" },
  po: { pemasok_mundur: "Pemasok mundur", bahan: "Bahan baku pemasok belum siap", pengiriman: "Pengiriman pemasok terlambat", jumlah: "Jumlah pesanan berubah", lain: "Jadwal pembelian berubah" },
};
/** Catatan satu baris riwayat: kalimat umumnya, lalu catatan internal bila dikirim ke pembaca ini. */
export const catatanRiwayat = (t) => [t?.note, t?.catatan_internal].filter(Boolean).join(" · ");
const tgl = (v) => String(v || "").slice(0, 10);
/** Dokumen yang menopang pesanan khusus: perkiraan dan sebab mundurnya dibaca sales. */
export const milikPesananKhusus = (dok) => Boolean(dok?.special_order_id || (dok?.special_order_ids || []).length || (dok?.order_briefs || []).length);

export default function PerkiraanSelesai({ jenis, dok, onSaved, className = "", testId = "perkiraan-selesai" }) {
  const [baru, setBaru] = useState(null);   // isian terakhir yang tersimpan, sebelum layar memuat ulang
  const [form, setForm] = useState(null);   // { tanggal, sebab, alasan }
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const j = JENIS[jenis];
  if (!dok?.id || !milikPesananKhusus(dok)) return null;
  const isi = baru?.id === dok.id ? baru : dok;
  const kini = tgl(isi.perkiraan_selesai) || tgl(dok[j.bawaan]);
  const boleh = !j.tutup.includes(dok.status) && j.izin.some(([m, a]) => canCurrent(m, a));
  const mundur = Boolean(form?.tanggal && kini && form.tanggal > kini);
  const simpan = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.patch(`${API}/perkiraan-selesai/${jenis}/${dok.id}`, { tanggal: form.tanggal, sebab: mundur ? form.sebab : "", alasan: form.alasan.trim() });
      setBaru(r.data); setForm(null); notifySuccess("Perkiraan selesai tersimpan"); onSaved?.(r.data);
    } catch (e) { setErr(apiErrorText(e)); } finally { setBusy(false); }
  };
  return (
    <div className={`flex items-center justify-between gap-3 text-fs-12 ${className}`} data-testid={testId}>
      <span className="text-kn-text-2">Perkiraan selesai</span>
      <span className="flex items-center gap-1.5 text-right">
        <span className="font-semibold text-kn-text" title={isi.perkiraan_sebab ? SEBAB[jenis][isi.perkiraan_sebab] : undefined} data-testid={`${testId}-tanggal`}>{kini ? formatDate(kini) : "Belum diisi"}</span>
        {boleh && <Button jenis="teks" kecil testId={`${testId}-ubah`} onClick={() => { setErr(""); setForm({ tanggal: kini >= todayWib() ? kini : "", sebab: "", alasan: "" }); }}>{kini ? "Ubah" : "Isi"}</Button>}
      </span>
      {form && (
        <FormModal open size="sm" onClose={() => setForm(null)} testId={`${testId}-form`} title="Perkiraan selesai" error={err} busy={busy}
          subtitle={dok.number || dok.po_number || ""} submitLabel="Simpan" onSubmit={simpan}
          submitDisabled={!form.tanggal || form.tanggal === tgl(isi.perkiraan_selesai) || (mundur && !form.sebab)}>
          <div className="grid gap-3">
            <div><span className="field-label">Tanggal *</span>
              <KNDatePicker clearable={false} min={todayWib()} value={form.tanggal} onChange={(v) => setForm((f) => ({ ...f, tanggal: v }))} data-testid={`${testId}-isian`} /></div>
            {mundur && (
              <div><span className="field-label">Sebab mundur (dibaca sales) *</span>
                <KNSelect className="field" value={form.sebab} placeholder="Pilih sebab" data-testid={`${testId}-sebab`}
                  options={Object.entries(SEBAB[jenis]).map(([value, label]) => ({ value, label }))} onValueChange={(v) => setForm((f) => ({ ...f, sebab: v }))} /></div>
            )}
            <label className="block"><span className="field-label">Catatan internal (opsional)</span>
              <input className="field" maxLength={300} value={form.alasan} data-testid={`${testId}-alasan`} onChange={(e) => setForm((f) => ({ ...f, alasan: e.target.value }))} /></label>
          </div>
        </FormModal>
      )}
    </div>
  );
}
