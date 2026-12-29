/**
 * useTindakanRoll — menjalankan tindakan dari kartu roll. Dipakai layar Pindai gudang dan pemeriksa mutu.
 *
 *   const { jalankan, dialog } = useTindakanRoll({ selesai: segarkan, buka });
 *   <KartuRoll kartu={kartu} onTindakan={jalankan} /> {dialog}
 *
 *  · `buka(idLayar, muatan)` = pindah ke layar HP yang mengerjakannya (Ambil, Terima, Pindah rak, Transfer, …).
 *  · Yang pendek langsung di tempat: tahan, lepas, periksa mutu, cetak ulang, riwayat, ubah data.
 *  · `khusus` = `{ [key]: (tindakan, kartu) => … }` untuk mengganti perilaku satu tindakan (mis. pemeriksa mutu membuka SPK).
 *  · `selesai(kalimat)` dipanggil sesudah roll berubah.
 */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { createQc4point } from "../../inspections/inspectionsApi";
import CetakUlangDialog from "../../rfid/CetakUlangDialog";
import { RollJourneyPopup } from "../../wms/RollJourneyPopup";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { kalimatTerdampak, pesananTerdampak } from "../../../utils/janjiRoll";

/** Tindakan yang dikerjakan di layarnya sendiri: kunci → id layar HP. */
const LAYAR = { ambil: "outbound", potong: "outbound", potong_sample: "outbound", terima: "inbound", terima_transfer: "transfer", rak: "rak", transfer: "transfer",
  bs: "bs", perbaikan: "perbaikan" };

export default function useTindakanRoll({ selesai, buka, khusus = {} }) {
  const [popup, setPopup] = useState(null);   // { jenis: "cetak"|"riwayat"|"koreksi", kartu }
  const [galat, setGalat] = useState("");
  const kirim = async (fn, kalimat) => {
    setGalat("");
    try { const d = await fn(); notifySuccess(typeof kalimat === "function" ? kalimat(d) : kalimat); selesai?.(); return d; }
    catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); return null; }
  };
  const jalankan = async (t, kartu) => {
    setGalat("");
    const roll = { ...kartu.roll, product_name: kartu.product_name, sku: kartu.sku, gudang: kartu.gudang, rak: kartu.rak };
    if (khusus[t.key]) { khusus[t.key](t, kartu); return; }
    if (LAYAR[t.key]) { buka?.(LAYAR[t.key], { tindakan: t.key, roll, ref: t.ref }); return; }
    if (t.key === "terima_bawaan") {      // yang dibatalkan ditunggu kembali di gudang asalnya, selain itu di Transit
      const b = await axios.get(`${API}/bawaan/${t.ref.id}`).then((r) => r.data, () => null);
      buka?.(b?.status === "kembali" ? "outbound" : "pengiriman", { bagian: b?.status === "kembali" ? "bawaan" : "tiba", cari: t.ref.nomor || "" });
      return;
    }
    if (["cetak", "riwayat", "koreksi"].includes(t.key)) { setPopup({ jenis: t.key, roll }); return; }
    if (t.key === "tahan") {
      const janji = kalimatTerdampak(await pesananTerdampak(`/inventory/rolls/${roll.id}/janji-terdampak`));
      const reason = await askReason({ title: `Tahan ${roll.roll_no}?`,
        message: ["Roll tidak bisa dijual atau diambil sampai tahanannya dilepas.", janji].filter(Boolean).join(" "),
        reasonLabel: "Kenapa ditahan?", confirmLabel: "Tahan roll" });
      if (reason) await kirim(() => axios.post(`${API}/inventory/rolls/${roll.id}/hold`, { reason }), `${roll.roll_no} ditahan`);
    } else if (t.key === "lepas") {
      const note = await askReason({ title: `Lepas tahanan ${roll.roll_no}?`, reasonLabel: "Kenapa boleh dilepas?", reasonMinLength: t.minimal || 5, confirmLabel: "Lepas tahanan",
        message: (roll.hold?.reason || roll.tahanan?.gudang?.reason) ? `Ditahan karena: ${roll.hold?.reason || roll.tahanan.gudang.reason}` : "" });
      if (note) await kirim(() => axios.post(`${API}/inventory/rolls/${roll.id}/release`, { note }), ({ data }) => (data?.sisa_tahanan?.length
        ? `Tahanan dilepas. ${roll.roll_no} masih ditahan ${data.sisa_tahanan.join(" dan ")}.` : `Tahanan ${roll.roll_no} dilepas`));
    } else if (t.key === "periksa") {
      if (await askConfirm({ title: `Minta periksa mutu ${roll.roll_no}?`, message: "Roll masuk daftar periksa petugas mutu.", confirmLabel: "Minta periksa" })) {
        await kirim(() => createQc4point({ roll_ids: [roll.id] }), (d) => `Masuk daftar periksa ${d?.number || ""}`.trim());
      }
    }
  };
  const tutup = () => { setPopup(null); selesai?.(); };
  const dialog = !popup ? null : popup.jenis === "cetak"
    ? <CetakUlangDialog rolls={[{ ...popup.roll, qty: popup.roll.length_remaining }]} onClose={() => setPopup(null)} onDone={() => selesai?.()} />
    : <RollJourneyPopup rollId={popup.roll.id} ubah={popup.jenis === "koreksi"} onClose={tutup} />;
  return { jalankan, dialog, galat, setGalat };
}
