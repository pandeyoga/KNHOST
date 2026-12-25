/**
 * JendelaKendala — satu jendela keputusan untuk barang gudang yang tidak sesuai jumlahnya (barang datang atau barang diambil).
 * Dipakai layar Keputusan di komputer, dan di HP: Meja Gudang, rincian barang masuk, dan tab Persetujuan.
 *
 * `task` = tugas gudangnya, dari daftar tugas atau dari baris antrean (`tugas`). Angkanya diperiksa lagi oleh server.
 */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import DecimalInput from "../../components/DecimalInput";
import FormModal from "../../components/FormModal";
import { apiErrorText } from "../../utils/apiError";
import { isDecimalDraft, parseDecimal } from "../../utils/decimalInput";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime, formatQty } from "../../utils/formatters";

export const masuk = (t) => (t.task_type || t.flow_type) === "inbound";
export const nomorTugas = (t) => (masuk(t) ? t.po_number : t.order_number) || "Tanpa nomor";
export const diminta = (t) => Number((masuk(t) ? t.expected_qty : t.quantity) || 0);
export const nyata = (t) => Number((masuk(t) ? t.received_qty : t.picked_qty) || 0);
export const selisih = (t) => {
  const d = Math.round((diminta(t) - nyata(t)) * 100) / 100;
  return d === 0 ? "Pas" : `${d > 0 ? "Kurang" : "Lebih"} ${formatQty(Math.abs(d))} ${t.unit || ""}`.trim();
};
export const terhenti = (t) => t.escalation?.status === "resolving";

/** Putusan yang terhenti di tengah: diteruskan bila sudah berlaku, dibuka lagi bila belum mengubah apa pun. */
export async function teruskanTerhenti(task) {
  const { data } = await axios.post(`${API}/outbound/tasks/${task.id}/reopen-escalation`);
  if (data?.escalation?.status === "resolved") notifySuccess("Putusan dituntaskan", "Putusan sebelumnya sudah berlaku, jadi sisanya diselesaikan sekarang.");
  else notifySuccess("Bisa diputus lagi", "Putusan sebelumnya belum mengubah apa pun. Kendalanya menunggu keputusan lagi.");
}

/** Pilihan putusan. `jumlah` = angka yang dikirim (`null` = tidak berubah); yang tidak berlaku untuk tugas ini tidak ditawarkan. */
export function pilihanPutusan(t) {
  const ada = nyata(t), dikirim = masuk(t) ? 0 : Number(t.shipped_qty || 0), s = t.unit || "";
  // Sudah terkirim sebagian: hanya bisa ditutup di jumlah yang sudah diambil (roll di surat jalan tidak pernah kembali).
  const cukup = Math.max(ada, dikirim);
  return [
    cukup > 0 && { key: "cukup", jumlah: cukup, judul: masuk(t) ? `Terima yang datang saja, ${formatQty(cukup)} ${s}` : `Cukup yang sudah diambil, ${formatQty(cukup)} ${s}`,
      ket: masuk(t) ? "Sisanya tidak ditunggu di penerimaan ini." : "Sisa pesanannya ditutup." },
    !(dikirim > 0) && { key: "lanjut", jumlah: null, judul: masuk(t) ? "Sisanya masih akan datang" : "Ambil lagi sesuai permintaan",
      ket: masuk(t) ? "Petugas melanjutkan penerimaannya." : "Petugas melanjutkan pengambilannya." },
    !(dikirim > 0) && { key: "lain", judul: "Jumlah lain", ket: "" },
  ].filter(Boolean);
}

export default function JendelaKendala({ task, onClose, onSelesai }) {
  const pilihan = pilihanPutusan(task);
  const [cara, setCara] = useState(pilihan[0].key);
  const [lain, setLain] = useState("");
  const [catatan, setCatatan] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const simpan = async () => {
    const jumlah = cara === "lain" ? parseDecimal(lain) : pilihan.find((p) => p.key === cara).jumlah;
    if (cara === "lain" && !(isDecimalDraft(lain) && jumlah > 0)) { setGalat("Isi jumlah barunya."); return; }
    if (!catatan.trim()) { setGalat("Tulis dulu catatan penyelesaiannya, supaya gudang tahu alasannya."); return; }
    setGalat(""); setSibuk(true);
    try {
      await axios.post(`${API}/${masuk(task) ? "inbound" : "outbound"}/tasks/${task.id}/resolve-escalation`, null,
        { params: { ...(jumlah === null ? {} : { adjusted_qty: jumlah }), resolution_notes: catatan.trim() } });
      notifySuccess("Sudah diputuskan", "Gudang bisa melanjutkan pekerjaannya.");
      onSelesai?.();
    } catch (e) { setGalat(apiErrorText(e, "Keputusan belum tersimpan.")); } finally { setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" title={`Putuskan ${nomorTugas(task)}`} testId="escalation-resolve-modal" onSubmit={simpan} error={galat} busy={sibuk}
      submitTestId="escalation-resolve-submit" submitLabel="Simpan keputusan">
      <div className="grid gap-4">
        <RingkasTugas t={task} />
        <fieldset className="grid gap-1" data-testid="esc-pilihan">
          <legend className="mb-1 text-fs-13 font-semibold">Bagaimana lanjutannya?</legend>
          {pilihan.map((p) => (
            <label key={p.key} className="flex min-h-touch cursor-pointer items-start gap-3 py-2 text-fs-14">
              <input type="radio" name="esc-cara" className="mt-1" value={p.key} checked={cara === p.key} onChange={() => setCara(p.key)} data-testid={`esc-pilih-${p.key}`} />
              <span><span className="block font-semibold">{p.judul}</span>{p.ket && <span className="block text-fs-13 text-kn-text-2">{p.ket}</span>}</span>
            </label>
          ))}
          {cara === "lain" && (
            <DecimalInput data-testid="esc-adjusted-qty" aria-label="Jumlah baru" value={lain} onChange={setLain} suffix={task.unit || ""} min={0} placeholder={`Sekarang ${formatQty(diminta(task))}`} />
          )}
        </fieldset>
        <label className="block">
          <span className="mb-1 block text-fs-13 font-semibold">Catatan penyelesaian (wajib)</span>
          <textarea data-testid="esc-resolution-notes" value={catatan} rows="3" className="textarea w-full" onChange={(e) => setCatatan(e.target.value)}
            placeholder={masuk(task) ? "Contoh: pemasok memang kurang kirim, sisanya tidak ditagih" : "Contoh: rollnya rusak, pelanggan setuju dikurangi"} />
        </label>
      </div>
    </FormModal>
  );
}

/** Isi rincian satu tugas: barang, jumlah, alasan, dan penyelesaian yang terhenti. Dipakai jendela rincian dan jendela keputusan. */
export function RingkasTugas({ t }) {
  const isi = [["Barang", `${t.product_name}${t.sku ? ` (${t.sku})` : ""}`], masuk(t) ? ["Pemasok", t.supplier_name] : ["Pelanggan", t.customer_name],
    ["Diminta", `${formatQty(diminta(t))} ${t.unit}`], [masuk(t) ? "Diterima" : "Diambil", `${formatQty(nyata(t))} ${t.unit}`],
    !masuk(t) && Number(t.shipped_qty || 0) > 0 && ["Terkirim", <span data-testid="esc-shipped-info">{formatQty(t.shipped_qty)} {t.unit}</span>],
    ["Selisih", <span className="text-kn-danger-text">{selisih(t)}</span>]].filter((x) => x && x[1]);
  return (
    <div className="grid gap-3 text-fs-14">
      <dl className="grid gap-1">
        {isi.map(([l, v]) => <div key={l} className="flex justify-between gap-4"><dt className="text-kn-text-2">{l}</dt><dd className="text-right font-semibold">{v}</dd></div>)}
      </dl>
      {t.escalation && (
        <div className="border-t border-kn-divider pt-3">
          <p>{t.escalation.reason}</p>
          <p className="mt-1 text-fs-13 text-kn-text-2">Dilaporkan {t.escalation.escalated_by || "gudang"}, {formatDateTime(t.escalation.escalated_at)}</p>
        </div>
      )}
      {terhenti(t) && (
        <p data-testid={`escalation-hanging-${t.id}`} className="text-kn-warning-text">
          Diputus {t.escalation.resolving_at ? formatDateTime(t.escalation.resolving_at) : "sebelumnya"} tetapi belum selesai. Biasanya
          diteruskan sendiri dalam 10 menit. Tombol di bawah meneruskannya sekarang, atau membukanya lagi bila belum ada yang berubah.
        </p>
      )}
    </div>
  );
}
