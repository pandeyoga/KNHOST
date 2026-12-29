/**
 * rencanaKirim (G4-A) — pembagian satu pesanan ke beberapa kiriman, dipakai checkout (komputer & HP) dan rincian pesanan.
 * Server memeriksa ulang semuanya (`services/rencana_kirim.py`); di sini supaya orang tahu sebelum menekan Simpan.
 *
 * Kiriman di layar: `{kunci, id, cara, address_id, lokasi_ambil, tanggal, kurir, ongkir, jumlah: {line_id: "50"}}`.
 * Barang: `[{line_id, nama, unit, jumlah, roll}]` (`roll` = dibeli per roll, tidak bisa dibagi).
 */
import { parseDecimal, toDecimalText } from "./decimalInput";
import { alamatSiapKirim } from "./alamatPelanggan";
import { formatQty } from "./formatters";
import { labelVersi } from "./variants";

const EPS = 0.005;
export const MAKS_KIRIMAN = 20;
export const KURIR = [
  { value: "", label: "Ditentukan logistik" }, { value: "armada", label: "Armada sendiri" },
  { value: "ekspedisi", label: "Ekspedisi" }, { value: "kurir_pelanggan", label: "Kurir pelanggan" }];
/** Siapa yang membayar ongkir. "Pelanggan bayar langsung" hanya untuk ekspedisi: armada sendiri tidak punya kurir yang dibayar. */
export const LANGSUNG = "pelanggan_langsung";
export const PENANGGUNG = [{ value: "kn", label: "Ditanggung perusahaan", ket: "Kita membayar kurir. Tercatat sebagai biaya kita." },
  { value: LANGSUNG, label: "Pelanggan bayar langsung", ket: "Pelanggan membayar ke kurir. Di surat jalan tertulis ongkir dibayar penerima. Kita tidak mencatat biaya." },
  { value: "pelanggan", label: "Kita talangi dulu", ket: "Kita membayar kurir, lalu ongkirnya ditagihkan ke pelanggan." }];
export const namaPenanggung = (v) => (PENANGGUNG.find((x) => x.value === v) || PENANGGUNG[0]).label;
export const KURIR_KOSONG = { jenis: "", ekspedisi_id: "", layanan: "" };
export const ONGKIR_KOSONG = { ditanggung: "kn", perkiraan: "" };

/** Yang belum dipilih bila kirimannya lewat ekspedisi, atau "". */
export function kurangKurir(kurir, ekspedisi = []) {
  if (kurir?.jenis !== "ekspedisi") return "";
  if (!kurir.ekspedisi_id) return "pilih nama ekspedisinya, atau pilih Ditentukan logistik.";
  return !kurir.layanan && ekspedisi.find((e) => e.id === kurir.ekspedisi_id)?.layanan?.length ? "pilih layanan ekspedisinya." : "";
}
/** Kurirnya diganti dari permintaan sales. Yang tadinya kosong lalu diisi bukan perubahan: aturan yang sama dengan `melengkapi` di server. */
export const kurirDiganti = (lama, baru) => ["jenis", "ekspedisi_id", "layanan"].some((k) => lama?.[k] && lama[k] !== (baru?.[k] || ""));

let nomor = 0;
const kunciBaru = () => `k${(nomor += 1)}`;
export const angka = (v) => { const n = parseDecimal(v ?? ""); return Number.isFinite(n) ? n : 0; };

export const kirimanKosong = (isi = {}) => ({ kunci: kunciBaru(), id: "", cara: "kirim", address_id: "", lokasi_ambil: "", tanggal: "",
  kurir: { ...KURIR_KOSONG }, ongkir: { ...ONGKIR_KOSONG }, jumlah: {}, ...isi });

/** Yang belum masuk kiriman mana pun (minus = kebanyakan), per barang. */
export function sisaBarang(barang, kiriman) {
  return Object.fromEntries(barang.map((b) => [b.line_id,
    Math.round((Number(b.jumlah || 0) - kiriman.reduce((n, k) => n + angka(k.jumlah[b.line_id]), 0)) * 10000) / 10000]));
}

const isiSisa = (barang, kiriman) => {
  const sisa = sisaBarang(barang, kiriman);
  return Object.fromEntries(barang.filter((b) => sisa[b.line_id] > EPS).map((b) => [b.line_id, toDecimalText(sisa[b.line_id], 4)]));
};

/** Mulai memecah: kiriman pertama berisi semua barang memakai isian yang sudah ada, kiriman kedua masih kosong. */
export function mulaiPecah(barang, dasar = {}) {
  const pertama = kirimanKosong({ ...dasar, jumlah: Object.fromEntries(barang.map((b) => [b.line_id, toDecimalText(b.jumlah, 4)])) });
  return [pertama, kirimanKosong({ address_id: dasar.address_id || "" })];
}

/** Kiriman baru langsung berisi barang yang belum dibagi. */
export const tambahKiriman = (barang, kiriman, dasar = {}) => [...kiriman, kirimanKosong({ ...dasar, jumlah: isiSisa(barang, kiriman) })];

/** Masukkan semua barang yang belum dibagi ke satu kiriman. */
export function isiSisanya(barang, kiriman, kunci) {
  const sisa = sisaBarang(barang, kiriman);
  return kiriman.map((k) => (k.kunci !== kunci ? k : { ...k, jumlah: { ...k.jumlah, ...Object.fromEntries(
    barang.filter((b) => sisa[b.line_id] > EPS).map((b) => [b.line_id, toDecimalText(angka(k.jumlah[b.line_id]) + sisa[b.line_id], 4)])) } }));
}

/** Pindahkan satu barang seluruhnya ke kiriman `kunci`. */
export const pindahkanBarang = (barang, kiriman, line_id, kunci) => kiriman.map((k) => ({ ...k, jumlah: { ...k.jumlah,
  [line_id]: k.kunci === kunci ? toDecimalText(barang.find((b) => b.line_id === line_id)?.jumlah || 0, 4) : "" } }));

/** Kalimat yang masih kurang, satu per kiriman/barang; kosong = siap disimpan. */
export function kurangKiriman(barang, kiriman, { customer = null, hariIni = "", terkunci = [], ekspedisi = [] } = {}) {
  const out = [];
  kiriman.forEach((k, i) => {
    const s = `Kiriman ${i + 1}`;
    if (terkunci.includes(k.id) && k.id) return;
    if (!barang.some((b) => angka(k.jumlah[b.line_id]) > EPS)) out.push(`${s}: isi barangnya, atau hapus kiriman ini.`);
    barang.filter((b) => b.roll).forEach((b) => {
      const n = angka(k.jumlah[b.line_id]);
      if (n > EPS && Math.abs(n - Number(b.jumlah)) > EPS) out.push(`${s}: ${b.nama} dibeli per roll, jadi tidak bisa dibagi.`);
    });
    if (k.cara === "ambil") {
      if (!k.lokasi_ambil) out.push(`${s}: pilih tempat ambil.`);
      if (!k.tanggal) out.push(`${s}: isi tanggal ambil.`);
    } else if (customer && !alamatSiapKirim(customer, k.address_id)) out.push(`${s}: lengkapi alamat kirimnya.`);
    if (k.cara !== "ambil" && !k.id && kurangKurir(k.kurir, ekspedisi)) out.push(`${s}: ${kurangKurir(k.kurir, ekspedisi)}`);
    if (k.tanggal && hariIni && k.tanggal < hariIni) out.push(`${s}: tanggalnya sudah lewat.`);
  });
  const sisa = sisaBarang(barang, kiriman);
  barang.forEach((b) => {
    if (sisa[b.line_id] > EPS) out.push(`${b.nama}: ${formatQty(sisa[b.line_id])} ${b.unit} belum masuk kiriman mana pun.`);
    if (sisa[b.line_id] < -EPS) out.push(`${b.nama}: kelebihan ${formatQty(-sisa[b.line_id])} ${b.unit}.`);
  });
  return out;
}

/** Bentuk layar → isian server. */
export const isianServer = (barang, kiriman) => kiriman.map((k) => ({
  ...(k.id ? { id: k.id } : {}), cara: k.cara, address_id: k.cara === "kirim" ? k.address_id || "" : "",
  lokasi_ambil: k.cara === "ambil" ? k.lokasi_ambil || "" : "", tanggal: k.tanggal || "",
  kurir: k.cara === "kirim" ? { ...KURIR_KOSONG, ...k.kurir } : {},
  ongkir: { ditanggung: k.ongkir?.ditanggung || "kn", perkiraan: k.cara === "kirim" ? angka(k.ongkir?.perkiraan) : 0 },
  baris: barang.filter((b) => angka(k.jumlah[b.line_id]) > EPS).map((b) => ({ line_id: b.line_id, qty: angka(k.jumlah[b.line_id]) }))}));

/** Rencana dari server → bentuk layar. */
export const dariServer = (rencana) => (rencana || []).map((r) => kirimanKosong({
  id: r.id, cara: r.cara, address_id: r.address_id || "", lokasi_ambil: r.lokasi_ambil || "", tanggal: r.tanggal || "",
  kurir: { jenis: r.kurir?.jenis || "", ekspedisi_id: r.kurir?.ekspedisi_id || "", layanan: r.kurir?.layanan || "" },
  ongkir: { ditanggung: r.ongkir?.ditanggung || "kn", perkiraan: r.ongkir?.perkiraan ? toDecimalText(r.ongkir.perkiraan, 2) : "" },
  jumlah: Object.fromEntries((r.baris || []).map((b) => [b.line_id, toDecimalText(b.qty, 4)])),
  gudangMulai: Boolean(r.gudang_mulai), keadaan: r.keadaan_label || "" }));

export const barangKeranjang = (cart) => cart.map((i) => ({ line_id: i.product.id, nama: [i.product.name, labelVersi(i.product)].filter(Boolean).join(", "), unit: i.unit || i.product.base_unit || "",
  jumlah: Number(i.quantity || 0), roll: i.purchase_mode === "roll" }));
