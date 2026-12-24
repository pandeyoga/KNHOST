/**
 * penjualanApi — pilihan, alamat, dan pengambilan data Dasbor Penjualan (`/api/penjualan/*`, G5-A).
 * Semua bagian layar (kartu, grafik, rincian, daftar pesanan, unduhan) memakai `kueri(saringan)` yang sama, jadi
 * angkanya selalu dari saringan yang sama.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { NOMINAL_MASK_RP, formatCompactIDR, formatCurrency, formatQty, todayWib } from "../../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../../utils/refreshSignal";

export const PERIODE = [
  { key: "hari_ini", label: "Hari ini" }, { key: "kemarin", label: "Kemarin" }, { key: "7_hari", label: "7 hari terakhir" },
  { key: "30_hari", label: "30 hari terakhir" }, { key: "bulan_ini", label: "Bulan ini" },
  { key: "bulan_lalu", label: "Bulan lalu" }, { key: "kuartal_ini", label: "Kuartal ini" },
  { key: "kuartal_lalu", label: "Kuartal lalu" }, { key: "tahun_ini", label: "Tahun ini" },
  { key: "tahun_lalu", label: "Tahun lalu" }, { key: "12_bulan", label: "12 bulan terakhir" },
  { key: "bebas", label: "Tanggal bebas" },
];
//: Periode yang pasti lebih dari satu bulan: pembanding "bulan lalu" tidak berlaku.
const PANJANG = new Set(["kuartal_ini", "kuartal_lalu", "tahun_ini", "tahun_lalu", "12_bulan"]);

export const DIMENSI = [
  { key: "pelanggan", label: "Pelanggan", semua: "Semua pelanggan", cari: true },
  { key: "barang", label: "Barang", semua: "Semua barang", cari: true },
  { key: "kategori", label: "Kategori", semua: "Semua kategori" },
  { key: "warna", label: "Warna", semua: "Semua warna" },
  { key: "kota", label: "Kota", semua: "Semua kota" },
  { key: "sales", label: "Sales", semua: "Semua sales" },
  { key: "saluran", label: "Saluran", semua: "Semua saluran" },
];
export const BELAH = [...DIMENSI.map(({ key, label }) => ({ key, label })), { key: "pt", label: "PT" }];
export const UKURAN = [
  { key: "pesanan", label: "Pesanan" }, { key: "terkirim", label: "Terkirim" }, { key: "jumlah_pesanan", label: "Jumlah pesanan" },
];
export const BUTIR = { hari: "Harian", minggu: "Mingguan", bulan: "Bulanan" };

export const SARINGAN_AWAL = {
  periode: "bulan_ini", dari: "", sampai: "", banding: "sebelumnya", pt: "",
  ...Object.fromEntries(DIMENSI.map((d) => [d.key, []])),
};

const hariAntara = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5) + 1;

/** Pilihan pembanding untuk periode ini. */
export function pilihanBanding(s) {
  const panjang = PANJANG.has(s.periode) || (s.periode === "bebas" && s.dari && hariAntara(s.dari, s.sampai || todayWib()) > 31);
  return [
    { key: "sebelumnya", label: "Periode sebelumnya" },
    ...(panjang ? [] : [{ key: "bulan_lalu", label: "Bulan lalu, jumlah hari sama" }]),
    { key: "tahun_lalu", label: "Tahun lalu" },
    { key: "tidak", label: "Tanpa pembanding" },
  ];
}

/** Ubah saringan + jaga agar pembandingnya tetap berlaku. */
export function ubahSaringan(s, ubah) {
  const baru = { ...s, ...ubah };
  if (!pilihanBanding(baru).some((b) => b.key === baru.banding)) baru.banding = "sebelumnya";
  return baru;
}

/** Tanggal bebas belum lengkap/terbalik → kalimat; "" = boleh dimuat. */
export function galatTanggal(s) {
  if (s.periode !== "bebas") return "";
  if (!s.dari) return "Pilih tanggal awal.";
  if (s.sampai && s.sampai < s.dari) return "Tanggal akhir lebih awal dari tanggal awal.";
  return "";
}

export const jumlahSaringan = (s) => DIMENSI.reduce((n, d) => n + (s[d.key]?.length ? 1 : 0), 0) + (s.pt ? 1 : 0);

export function kueri(s, tambahan = {}) {
  const p = new URLSearchParams();
  p.set("periode", s.periode);
  if (s.periode === "bebas") { p.set("dari", s.dari); if (s.sampai) p.set("sampai", s.sampai); }
  p.set("banding", s.banding);
  if (s.pt) p.set("entity_id", s.pt);
  DIMENSI.forEach((d) => (s[d.key] || []).forEach((v) => p.append(d.key, v.value)));
  Object.entries(tambahan).forEach(([k, v]) => { if (v !== "" && v !== null && v !== undefined) p.set(k, String(v)); });
  return p.toString();
}

/** Bentuk berkas tombol Unduh (`ExportMenu` ber-`sumber`): keduanya menurut saringan aktif. */
export const FORMAT_UNDUH = {
  xlsx: { key: "xlsx", label: "Excel", hint: "Ringkasan, angka grafik, rincian, dan daftar pesanannya." },
  pdf: { key: "pdf", label: "PDF", hint: "Laporan ringkas berkop PT, siap dicetak atau dikirim." },
};
/** Satu daftar saja (`hanya`: rincian | dokumen) dalam Excel, berikut pencarian dan urutannya. */
export const unduhDaftar = (s, label, tambahan) => ({ label,
  sumber: { formats: [FORMAT_UNDUH.xlsx], url: (format) => `${API}/penjualan/unduh?${kueri(s, { format, ...tambahan })}` } });

/** GET `/penjualan/<jalur>`; isi lama tetap tampil (redup) selama memuat yang baru. `jalur` kosong = tidak mengambil. */
export function useAmbil(jalur) {
  const [st, setSt] = useState({ data: null, loading: Boolean(jalur), error: null });
  const urut = useRef(0);
  const muat = useCallback(() => {
    const id = ++urut.current;
    if (!jalur) { setSt((s) => ({ ...s, loading: false })); return; }
    setSt((s) => ({ ...s, loading: true, error: null }));
    axios.get(`${API}/penjualan/${jalur}`)
      .then((r) => { if (id === urut.current) setSt({ data: r.data, loading: false, error: null }); })
      .catch((e) => { if (id === urut.current) setSt({ data: null, loading: false, error: e }); });
  }, [jalur]);
  useEffect(() => { muat(); return () => { urut.current += 1; }; }, [muat]);
  // Halaman dibuka lagi atau menu yang aktif ditekan: semua bagian layar memuat ulang bersama (tanpa tombol sendiri).
  useEffect(() => {
    if (!jalur) return undefined;
    window.addEventListener(MUAT_ULANG_EVENT, muat);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, muat);
  }, [jalur, muat]);
  return { ...st, muatUlang: muat };
}

/** Teks sesudah pengguna berhenti mengetik. */
export function useTunda(nilai, ms = 350) {
  const [v, setV] = useState(nilai);
  useEffect(() => { const t = setTimeout(() => setV(nilai), ms); return () => clearTimeout(t); }, [nilai, ms]);
  return v;
}

export const rupiah = (v) => (v === undefined || v === null ? NOMINAL_MASK_RP : formatCurrency(v));
export const angka = (v, satuan) => (satuan === "rupiah" ? rupiah(v) : formatQty(v));
export const angkaPendek = (v, satuan) => (satuan === "rupiah" ? formatCompactIDR(v, { rp: true }) : formatQty(v));
