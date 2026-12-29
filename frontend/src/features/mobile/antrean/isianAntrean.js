/**
 * Isian aksi antrean dalam bahasa pengguna (G1-F, UANG-04). Hanya kolom yang dikenal di sini yang ditampilkan;
 * sisanya (id, lokasi, dan sejenisnya) dikirim apa adanya. `ubah: false` = tampil saja.
 */
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { formatCurrency } from "../../../utils/formatters";
import { perbaikiIsi } from "../../../utils/offlineQueue";
import { INS_COLOR_LABEL, INS_HANDFEEL_LABEL } from "../../inspections/inspectionsApi";
import { batalkanTerima, jawabLantai, KODE_LANTAI } from "../../../services/hitungLantai";
import { KODE_ROLL_TADI } from "../../wms/grn/rollTadi";

const KOLOM = [
  ["data", "customer_name", "Pelanggan / toko"], ["data", "name", "Nama kontak"], ["data", "company", "Toko / perusahaan"],
  ["data", "phone", "Telepon / WhatsApp"], ["data", "est_value", "Perkiraan nilai (Rp)", { jumlah: true }],
  ["data", "amount", "Nominal", { ubah: false, uang: true }], ["data", "reference_no", "No. referensi"],
  ["data", "code", "Kode yang dipindai"], ["params", "roll_id", "No. roll"], ["data", "roll_id", "No. roll"],
  ["data", "doc_qty", "Jumlah diterima", { jumlah: true }], ["data", "doc_uom", "Satuan", { ubah: false }], ["params", "actual_qty", "Jumlah", { jumlah: true }],
  ["data", "actual_length", "Panjang dipotong", { jumlah: true }], ["data", "batch", "Batch"], ["data", "lot", "Lot"], ["data", "dye_lot", "Dye lot"],
  ["data", "supplier_lot", "Lot pemasok"], ["data", "lot_number", "Nomor lot"], ["data", "supplier_dn", "No. surat jalan pemasok"],
  ["data", "inspect_length_yard", "Panjang diukur (yard)", { jumlah: true }], ["data", "width_actual", "Lebar (cm)", { jumlah: true }], ["data", "gsm_actual", "Gramasi (g/m²)", { jumlah: true }],
  ["data", "grade", "Grade", { ubah: false }], ["data", "color_result", "Warna", { ubah: false, nama: INS_COLOR_LABEL }], ["data", "handfeel_result", "Handfeel", { ubah: false, nama: INS_HANDFEEL_LABEL }],
  ["data", "reason", "Alasan"], ["params", "reason", "Alasan"], ["data", "notes", "Catatan"], ["data", "remark", "Catatan"],
];
const DAFTAR = { items: [["quantity", "Jumlah"]], rolls: [["length", "Panjang"], ["weight", "Berat"]] };

/** Baris isian: `{ id, jalur, label, nilai, ubah, angka, jumlah }`; `jalur` = letaknya di dalam butir antrean, `angka` = tersimpan sebagai
 *  angka, `jumlah` = isian berkoma. */
export function kolomIsian(it) {
  return KOLOM.filter(([g, k]) => it[g] && it[g][k] !== undefined && it[g][k] !== null && it[g][k] !== "")
    .map(([g, k, label, o = {}]) => ({ id: `${g}.${k}`, jalur: [g, k], label, ubah: o.ubah !== false, angka: typeof it[g][k] === "number", jumlah: Boolean(o.jumlah),
      nilai: o.uang ? formatCurrency(it[g][k]) : o.nama?.[it[g][k]] || (o.jumlah ? teksBaku(it[g][k]) : String(it[g][k])) }));
}

/** Baris barang / roll. Baris "beli per roll" tidak bisa diubah jumlahnya (mengikuti roll yang dipilih), hanya dihapus. */
export function barisIsian(it) {
  const kunci = Object.keys(DAFTAR).find((k) => Array.isArray(it.data?.[k]) && it.data[k].length);
  if (!kunci) return { kunci: "", baris: [] };
  return { kunci, baris: it.data[kunci].map((b, i) => ({
    i, nama: kunci === "rolls" ? `Roll ${i + 1}` : (it.baris?.[i] || `Barang ${i + 1}`), satuan: b.unit || "",
    kolom: DAFTAR[kunci].filter(([k]) => Number(b[k]) > 0).map(([k, label]) => ({ id: `${kunci}.${i}.${k}`, k, label,
      ubah: b.purchase_mode !== "roll", jumlah: true, nilai: teksBaku(b[k]) })) })) };
}

/** VP-3 — pesanan dari HP yang ditolak karena satu versi warna tidak cukup: pertanyaannya dijawab di antrean, tidak perlu membuat pesanannya
 *  lagi. "" = penolakannya bukan pertanyaan. */
const TANYA = { VERSI_TIDAK_CUKUP: "versi", VERSI_CAMPUR: "versi", ROLL_PILIHAN_DITOLAK: "roll" };
export const pertanyaan = (it) => (it.galat?.opsi?.length ? TANYA[it.galat.kode] || "" : "");
/** Sebab penolakannya di antrean: bila jawabannya ada di sini, kalimatnya tidak menyuruh ke keranjang. */
export const sebabGalat = (it) => (pertanyaan(it) === "roll" && it.galat.opsi[0].sebab) || it.galat.detail;
export const jawab = (isi, jenis, { key, approved_by: nama = "" }, opsi = []) => (jenis === "roll" ? tanpaRoll(isi, opsi.find((o) => o.key === key)?.product_id)
  : { ...isi, data: { ...isi.data, [`${jenis}_choice`]: key, [`${jenis}_approval`]: key === "approved_mix" ? { approved_by: nama.trim() } : null } });

/** BM-1 — label yang dipindai tanpa sinyal cocok dengan roll yang sudah diukur: dua tombol jawabannya ada di kartunya, dan di layar hitungnya bila sedang terbuka.
 *  Tidak dijawab sendiri. */
export const jawabanLabel = (it) => (it.galat?.kode === KODE_ROLL_TADI && it.galat.opsi) || [];
/** Selesai menerima yang terkirim belakangan dan servernya meminta hitungan roll di lantai: dijawab dari kartunya. */
export const mintaLantai = (it) => KODE_LANTAI.includes(it.galat?.kode);
export async function jawabLantaiAntrean(it) {
  const isi = await jawabLantai({ code: it.galat.kode, message: it.galat.detail, options: it.galat.opsi }, batalkanTerima, it.data?.roll_di_lantai);
  return isi && jawabLabel(it, isi);
}
export const jawabLabel = (it, isi) => perbaikiIsi(it.key, { data: { ...it.data, ...isi }, params: it.params, baris: it.baris });

/** Roll yang dipilih keburu diambil pesanan lain: barang itu dikirim lagi dengan jumlah yang sama, rollnya dipilih gudang. */
const tanpaRoll = (isi, barang) => ({ ...isi, data: { ...isi.data, items: isi.data.items.map((b) => {
  if (b.product_id !== barang) return b;
  const { purchase_mode: _cara, roll_lines: _roll, ...sisa } = b;
  return sisa;
}) } });

/** Isi baru dari ubahan form: `nilai` = {id: teks}, `buang` = Set indeks baris. Jenis datanya (angka/teks) dipertahankan. */
export function terapkan(it, nilai, buang = new Set()) {
  const out = { data: it.data ? JSON.parse(JSON.stringify(it.data)) : it.data, params: it.params ? { ...it.params } : it.params };
  kolomIsian(it).filter((c) => c.ubah && nilai[c.id] !== undefined).forEach((c) => {
    out[c.jalur[0]][c.jalur[1]] = c.angka ? parseDecimal(nilai[c.id]) : nilai[c.id];
  });
  const { kunci, baris } = barisIsian(it);
  baris.forEach((b) => b.kolom.filter((c) => c.ubah && nilai[c.id] !== undefined).forEach((c) => { out.data[kunci][b.i][c.k] = parseDecimal(nilai[c.id]); }));
  if (kunci && buang.size) out.data[kunci] = out.data[kunci].filter((_, i) => !buang.has(i));
  return { ...out, ...(it.baris && kunci === "items" ? { baris: it.baris.filter((_, i) => !buang.has(i)) } : {}) };
}
