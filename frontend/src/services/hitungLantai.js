import axios, { API } from "./apiClient";
import { askChoice, askText } from "./confirmService";

/** BM-1 — "Ada berapa roll di lantai?": rollnya dicatat dengan dua cara atau oleh lebih dari satu orang, jadi server meminta satu hitungan sebelum hitungan
 *  barang datang selesai (409 `HITUNG_LANTAI`), dan menunjukkan pasangan yang mungkin roll yang sama bila angkanya beda (`LANTAI_BEDA`). Satu tempat untuk
 *  Kedatangan dan Terima per PO, komputer dan HP, termasuk yang baru terkirim dari antrean HP. */
export const KODE_LANTAI = ["HITUNG_LANTAI", "LANTAI_BEDA"];

/** Terima per PO: satu pengirim untuk tombol di daftar roll (komputer, HP) dan pertanyaan di bawah. */
export const batalkanTerima = (rollId) => axios.delete(`${API}/inbound/rolls/${rollId}/scan`);
export const ukurRollTerima = (rollId, isi) => axios.post(`${API}/inbound/rolls/${rollId}/confirm-measure`, isi);
export const aksiTerima = { batalkan: batalkanTerima, satukan: ({ label, ukur }) => ukurRollTerima(label, { satukan_dari: ukur }) };

/** Galat untuk layar yang mengenal pertanyaannya: kalimat untuk aplikasi versi lama (di `message`) tidak ikut ditulis. */
export function tanpaPesanLama(e) {
  const d = e?.response?.data?.detail;
  if (d?.tanya) d.message = d.tanya;
  return e;
}

async function tanyaAngka(message) {
  let kurang = "";
  for (;;) {
    const v = await askText({ testId: "hitung-lantai", title: "Ada berapa roll di lantai?", message: kurang || message, reasonLabel: "Jumlah roll", inputType: "number", confirmLabel: "Selesai hitung", cancelLabel: "Kembali" });
    if (v === null) return null;
    if (/^\d+$/.test(v.trim())) return Number(v.trim());
    kurang = "Isi dengan angka saja, misalnya 12.";
  }
}

/** Jawaban untuk satu penolakan `d` ({code, message, options}) → {roll_di_lantai}, atau null bila ditutup. `aksi` = {batalkan(rollId), satukan({label, ukur, baris})}
 *  milik layarnya. */
export async function jawabLantai(d, aksi, tadi) {
  if (d.code === "HITUNG_LANTAI") { const n = await tanyaAngka(d.message); return n === null ? null : { roll_di_lantai: n }; }
  const pilih = await askChoice({ testId: "lantai-beda", title: "Jumlah roll tidak sama", message: d.message, choices: d.options, cancelLabel: "Kembali" });
  if (!pilih) return null;
  if (pilih === "hitung") return jawabLantai({ code: "HITUNG_LANTAI", message: "Hitung sekali lagi roll yang ada di lantai." }, aksi);
  const { satukan } = d.options.find((o) => o.key === pilih);
  await (satukan ? aksi.satukan(satukan) : aksi.batalkan(pilih));
  return { roll_di_lantai: tadi };
}

/** Kirim `isi`; selama server meminta hitungannya, tanyakan lalu kirim lagi. Ditutup = galatnya diteruskan supaya tertulis di layar. */
export async function selesaiDihitung(kirim, aksi, isi = {}) {
  try { return await kirim(isi); } catch (e) {
    const d = tanpaPesanLama(e)?.response?.data?.detail;
    if (!KODE_LANTAI.includes(d?.code)) throw e;
    const jawaban = await jawabLantai(d, aksi, isi.roll_di_lantai);
    if (!jawaban) throw e;
    return selesaiDihitung(kirim, aksi, { ...isi, ...jawaban });
  }
}
