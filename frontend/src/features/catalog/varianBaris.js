/**
 * Baris daftar varian di rincian artikel: dibuat sekali dari artikel dan ringkasan stoknya, lalu dicari, disaring, dan diurutkan di layar.
 *
 * Yang dipegang di sini, supaya daftar, rincian, dan kepala artikel tidak menghitung sendiri-sendiri:
 *  · stok = angka SEMUA PT (`stock_figures.global`) dan milik PT yang sedang dilihat di semua gudangnya (`own`). Angka kota kerja (`local`) hanya
 *    disebut di rincian: barang PT sendiri di gudang luar kotanya bukan barang PT lain (INV-PRODUK-02);
 *  · varian yang tampak kembar bagi yang tidak boleh melihat mutu atau pemasok menjadi satu baris (`mergeHiddenTwins`, sama dengan kasir);
 *  · VP-1/VP-3: bila satu artikel punya varian dari beberapa pemasok, varian sewarna dikelompokkan berdekatan (`kelompok_jual`) dan kolom
 *    Pemasok muncul ("Versi 1", "Versi 2" bagi yang tidak boleh melihat namanya). Dengan satu pemasok tidak ada kolom tambahan.
 */
import { sumFigures } from "../../components/StockFigures";
import { hexBarang } from "../../components/TitikWarna";
import { nomorWarnaDariKode } from "../../utils/polaKode";
import { mergeHiddenTwins, variantLabel } from "../../utils/variants";
import { isIndukKodeBaru, pemasokDiVarian, sebutanPemasok } from "./kodeProduk";
import { axisLabel } from "./catalogLabels";

export const SIKLUS = { produksi: ["Produksi", "success"], sampling: ["Sampling", "warning"], konsep: ["Konsep", "neutral"], arsip: ["Arsip", "neutral"] };
export const statusVarian = (v) => (v?.status === "inactive" ? ["Nonaktif", "danger"] : SIKLUS[v?.lifecycle] || SIKLUS.produksi);

const KOSONG = new Set(["", "tidak ada", "xx", "-", "—"]);
const isiSumbu = (v, kunci) => { const x = String(v?.variant_attrs?.[kunci] ?? "").trim(); return KOSONG.has(x.toLowerCase()) ? "" : x; };
const samar = (s) => /•/.test(String(s || ""));

/** Nama warna saja ("43", "HIJAU BOTOL"); artikel tanpa warna: label variannya. */
export const namaVarian = (v) => isiSumbu(v, "color") || (KOSONG.has(String(v?.color || "").trim().toLowerCase()) ? "" : v?.color) || variantLabel(v) || v?.name || "";

/** Judul rincian: kode warna pendek diberi kata "Warna" supaya terbaca sebagai warna. */
export const judulVarian = (v) => { const n = namaVarian(v); return isiSumbu(v, "color") && /^(\d+[A-Z]?|[A-Z]{1,8})$/.test(n) ? `Warna ${n}` : n; };

/** Kode yang membedakan varian di dalam artikelnya: nomor warnanya, atau sisa kode sesudah awalan artikel. */
export function kodeRingkas(induk, v, tulisMutu = false) {
  if (isIndukKodeBaru(induk) || pemasokDiVarian(induk) || samar(induk?.sku_prefix)) {
    const n = Number(v.nomor_warna) || nomorWarnaDariKode(induk.sku_prefix, v.sku);
    if (n) return `${String(n).padStart(3, "0")}${tulisMutu && v.grade ? `-${v.grade}` : ""}`;
  }
  const awalan = `${induk?.sku_prefix || ""}-`;
  return awalan.length > 1 && String(v.sku || "").startsWith(awalan) ? v.sku.slice(awalan.length) : v.sku || "";
}

/** Foto yang disetujui milik satu baris: varian yang tampak kembar digabung, jadi daftar dan rinciannya menyebut jumlah yang sama. */
export const fotoVarian = (v) => (v?.media || []).filter((m) => m.status === "approved" && !m.deleted);

const jumlahOwn = (anggota) => anggota.reduce((n, a) => {
  const f = a.stock_figures?.own || a.stock_figures?.local;
  return { roll: n.roll + Number(f?.rolls || 0), jumlah: Math.round((n.jumlah + Number(f?.qty || 0)) * 100) / 100 };
}, { roll: 0, jumlah: 0 });

/** → [{ id, v, anggota, nama, kode, mutu, pemasok, roll, jumlah, rollSendiri, jumlahSendiri, harga, foto, hex, … }] urut nomor warna. */
export function susunBaris(induk, ringkasan) {
  const angka = new Map((ringkasan?.variants || []).map((s) => [s.id, s]));
  const anak = (induk?.variants || []).map((v) => ({ ...v, stock_figures: angka.get(v.id)?.stock_figures }));
  const banyakMutu = new Set(anak.map((v) => v.grade).filter(Boolean)).size > 1;
  // Versi pemasok yang berbeda tidak pernah digabung walau labelnya sama (VP-3): kembar yang digabung hanya beda mutu.
  const versi = [...new Set(anak.map((v) => v.versi_pemasok || 0))];
  return versi.flatMap((n) => mergeHiddenTwins(anak.filter((v) => (v.versi_pemasok || 0) === n))).map((v) => {
    const anggota = v.merged_members || [v];
    const stok = sumFigures([v]), sendiri = jumlahOwn(anggota);
    return {
      id: v.id, v, anggota, nama: namaVarian(v), kode: kodeRingkas(induk, v, banyakMutu), mutu: v.grade || "", pemasok: sebutanPemasok(induk, v),
      termuat: !!stok, roll: stok?.global.rolls || 0, jumlah: stok?.global.qty || 0, rollSendiri: sendiri.roll, jumlahSendiri: sendiri.jumlah,
      pilihRoll: stok?.global.pilih_roll || null,   // PP-17 — di luar `jumlah`
      rollKota: stok?.local.rolls || 0, jumlahKota: stok?.local.qty || 0,
      harga: v.price, tanpaHarga: !Number(v.price) && !samar(v.price), foto: anggota.reduce((n, a) => n + fotoVarian(a).length, 0), hex: hexBarang(v),
      kelompok: v.kelompok_jual || "", nonaktif: v.status === "inactive",
    };
  });
}

/** Atribut selain warna dan mutu yang isinya memang berbeda antar varian (artikel lama: asal, ukuran, lebar). Paling banyak dua kolom. */
export function sumbuTambahan(induk, baris) {
  return (induk?.axes || []).filter((a) => !["color", "grade"].includes(a.key))
    .filter((a) => new Set(baris.map((b) => isiSumbu(b.v, a.key))).size > 1)
    .slice(0, 2).map((a) => ({ kunci: a.key, nama: axisLabel(a), isi: (b) => isiSumbu(b.v, a.key) || "—" }));
}

/** Pilihan saringan keadaan. `pt` = nama PT yang sedang dilihat ("" = semua PT, jadi pembedaan milik sendiri tidak ditawarkan). */
export function pilihanKeadaan(baris, pt = "") {
  return [
    ["", "Semua varian", () => true],
    ["ada", "Ada stok", (b) => b.jumlah > 0 || !!b.pilihRoll],
    pt && ["sendiri", `Ada di ${pt}`, (b) => b.jumlahSendiri > 0],
    pt && ["lain", "Hanya di PT lain", (b) => b.jumlah > 0 && !(b.jumlahSendiri > 0)],
    ["habis", "Stok habis", (b) => !(b.jumlah > 0) && !b.pilihRoll],
    ["foto", "Tanpa foto", (b) => !b.foto],
    ["harga", "Harga belum diisi", (b) => b.tanpaHarga],
    baris.some((b) => b.nonaktif) && ["nonaktif", "Nonaktif", (b) => b.nonaktif],
  ].filter(Boolean).map(([key, label, uji]) => ({ key, label, uji, count: baris.filter(uji).length }));
}

const NILAI = { warna: (b) => b.nama, roll: (b) => b.roll, jumlah: (b) => b.jumlah, harga: (b) => (samar(b.harga) ? 0 : Number(b.harga) || 0) };
const banding = (a, b) => (typeof a === "string" ? a.localeCompare(b, "id", { numeric: true, sensitivity: "base" }) : a - b);

/** `saring` = { cari, warna, keadaan, urut, naik }. Varian sewarna dari beberapa pemasok tetap berdekatan saat diurutkan menurut warna. */
export function saringBaris(baris, saring, keadaan) {
  const kata = saring.cari.trim().toLowerCase();
  const uji = keadaan.find((k) => k.key === saring.keadaan)?.uji || (() => true);
  const nilai = NILAI[saring.urut] || NILAI.roll;
  return baris.filter((b) => uji(b) && (!saring.warna || b.nama === saring.warna)
      && (!kata || [b.nama, b.kode, b.v.name, b.pemasok, b.v.source_name, b.v.source_color, b.v.customer_color, b.v.legacy_sku, ...b.anggota.map((a) => a.sku)].join(" ").toLowerCase().includes(kata)))
    .sort((a, b) => { const c = banding(nilai(a), nilai(b)); return (saring.naik ? c : -c) || banding(a.kode, b.kode) || banding(a.kelompok, b.kelompok); });
}

/** Jumlah untuk kepala artikel. */
export function jumlahArtikel(baris) {
  return { varian: baris.length, roll: baris.reduce((n, b) => n + b.roll, 0), jumlah: Math.round(baris.reduce((n, b) => n + b.jumlah, 0) * 100) / 100, ada: baris.filter((b) => b.jumlah > 0).length };
}
