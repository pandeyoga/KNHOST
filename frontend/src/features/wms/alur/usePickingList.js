/**
 * usePickingList — satu picking list yang sedang dikerjakan: rinciannya, pindai roll, dan Bawa ke Transit. Sama di komputer dan HP.
 *
 *   const pl = usePickingList(baris, { hp: true, onBerubah });
 *   pl.d (rinci), pl.rolls, pl.siap (roll yang bisa dibawa), pl.belum, pl.bisaAmbil(roll), pl.pindai (usePindai), pl.ambil(roll), pl.bawa(), pl.galat, pl.sibuk
 *
 * Di HP pindaian dan Bawa masuk antrean bila sinyal hilang. Dokumen bawa harus sampai di server sebelum barangnya lewat gerbang, jadi yang masih
 * di antrean dikabarkan dengan jelas.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { offlinePost } from "../../../utils/offlineQueue";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";
import { useMuat } from "../../mobile/bersama/bagian";
import usePindai, { samaKode } from "../../mobile/pindai/usePindai";
import { TOPIK_PL, alamatPl, ditolakRoll, jalurAmbil, sebutRoll, sudahRoll, ukuranRoll } from "./alurKirim";

const BUKAN_DI_SINI = "Roll ini tidak ada di picking list ini";

/** Barang picking list → tugas untuk jendela keputusan kendala (`JendelaKendala`). */
export const tugasBarang = (d, b) => ({ id: b.task_id, task_type: "outbound", quantity: b.qty, picked_qty: b.picked_qty ?? b.diambil ?? 0, shipped_qty: b.shipped_qty || 0, unit: b.unit, status: b.status || "escalated",
  product_name: b.product_name, sku: b.sku, order_number: d.order_number, customer_name: d.customer_name, escalation: b.escalation });

export default function usePickingList(baris, { hp = false, onBerubah } = {}) {
  const jalur = baris ? alamatPl(baris) : "";
  const muat = useMuat(jalur, { topik: TOPIK_PL });
  const d = muat.data;
  const rolls = d?.rolls || [];
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const segar = async () => { const baru = await muat.muat({ quiet: true }); await onBerubah?.(); return baru; };
  const belum = rolls.filter((r) => r.keadaan === "belum_diambil");
  const bisa = d?.aksi?.bawa?.roll_ids;      // yang boleh dibawa menurut server; gudang yang mengirim langsung menilainya di Siap dimuat
  // Barang yang belum boleh diambil: menunggu keputusan Admin Gudang, pesanannya sedang diajukan batal atau diubah, atau baru disiapkan mendekati tanggal kirimnya.
  const diubah = d?.tahan?.kode === "perubahan" ? d.tahan.barang || [] : [];
  const terkunci = new Set((d?.barang || []).filter((b) => b.terhenti || b.status === "scheduled" || d.tahan?.kode === "batal" || diubah.includes(b.product_name)).map((b) => b.task_id));
  const bisaAmbil = (r) => r.keadaan === "belum_diambil" && !r.potong && !terkunci.has(r.task_id) && !ditolakRoll(r);
  const siap = rolls.filter((r) => r.keadaan === "diambil" && (bisa ? bisa.includes(r.roll_id) : !ditolakRoll(r)));
  const cari = (kode) => rolls.find((r) => [r.roll_no, r.epc, r.roll_id].some((x) => x && samaKode(x, kode)));
  // Barang yang rollnya belum disisihkan boleh memakai roll mana pun yang cocok; server yang memeriksa barangnya.
  const tanpaRoll = (d?.barang || []).find((b) => !terkunci.has(b.task_id) && Number(b.diambil || 0) < Number(b.qty || 0) && !rolls.some((r) => r.task_id === b.task_id));
  const pindai = usePindai({
    langsung: !hp,
    sudah: (kode) => { const r = cari(kode); return r && r.keadaan !== "belum_diambil" ? `${r.roll_no} ${r.keadaan === "diambil" ? "sudah diambil" : "sudah dibawa ke Transit"}` : ""; },
    cocokAntre: (it) => (rolls.some((r) => String(it.url).endsWith(jalurAmbil(r.task_id)) && samaKode(it.params?.roll_id, r.roll_no)) ? it.params.roll_id : ""),
    kirim: (kode) => {
      const r = cari(kode), task = r?.task_id || tanpaRoll?.task_id;
      if (!task) throw new Error(BUKAN_DI_SINI);
      return { url: `${API}${jalurAmbil(task)}`, params: { roll_id: r?.roll_no || kode }, label: `Ambil roll ${r?.roll_no || kode}` };
    },
    gagal: (e, kode) => (e.message === BUKAN_DI_SINI ? { jenis: "gagal", teks: BUKAN_DI_SINI, rinci: `${kode}. Kembalikan ke raknya.` } : null),
    berhasil: async (_h, kode) => {
      const baru = await segar(); const r = cari(kode);
      const sisa = baru?.roll ? baru.roll.total - sudahRoll(baru.roll) : Math.max(0, belum.length - 1);
      return { teks: `${r?.roll_no || kode} diambil`, rinci: sisa ? `Sisa ${sisa} roll` : "Semua roll sudah diambil" };
    },
  });
  // Tombol Ambil di barisnya: sama dengan memindai. Boleh ditekan berturut-turut, yang mati hanya baris yang sedang dicatat.
  const [dicatat, setDicatat] = useState([]);
  const ambil = async (r) => { setDicatat((x) => [...x, r.roll_id]); if (!(await pindai.terima(r.roll_no))) setDicatat((x) => x.filter((i) => i !== r.roll_id)); };
  useEffect(() => { setDicatat((x) => (x.length ? x.filter((i) => rolls.some((r) => r.roll_id === i && r.keadaan === "belum_diambil")) : x)); }, [d]);   // eslint-disable-line react-hooks/exhaustive-deps
  const tujuan = gudangDekat(d?.jalur?.transit_nama, d?.gudang) || "Transit";
  const bawa = async () => {
    const n = siap.length;
    if (belum.length && !(await askConfirm({ title: `Bawa ${n} roll dulu?`, message: `${ukuranRoll(siap)} dibawa ke ${tujuan}. ${belum.length} roll belum diambil (${sebutRoll(belum)}) tetap di picking list ini dan bisa menyusul.`, confirmLabel: `Bawa ${n} roll` }))) return false;
    setSibuk("bawa"); setGalat("");
    try {
      const isi = { roll_ids: siap.map((r) => r.roll_id) };
      const r = hp ? await offlinePost(`${API}${jalur}/bawa`, isi, { label: `Bawa ${n} roll ${d.order_number} ke Transit` }) : await axios.post(`${API}${jalur}/bawa`, isi);
      if (r.queued) notifySuccess("Belum terkirim", "Tersimpan di HP. Tunggu sinyal kembali sebelum barangnya lewat gerbang.");
      else notifySuccess(`${n} roll dibawa ke ${tujuan}`, r.data?.bawaan?.kode ? `Dokumennya ${r.data.bawaan.kode}. Barangnya boleh lewat gerbang.` : "Barangnya boleh lewat gerbang.");
      await segar(); setSibuk("");
      return true;
    } catch (e) { setGalat(apiErrorText(e, "Belum tercatat. Coba lagi.")); await muat.muat({ quiet: true }); setSibuk(""); return false; }
  };
  return { d, muat, rolls, belum, terkunci, bisaAmbil, siap, pindai, ambil, dicatat, bawa, segar, galat, setGalat, sibuk, tujuan };
}
