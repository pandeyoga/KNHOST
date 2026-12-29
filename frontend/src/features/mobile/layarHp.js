/**
 * layarHp — layar komputer yang punya LAYAR HP sendiri di satu aplikasi HP.
 *
 * Membuka menu itu di HP (Lainnya, tautan, kartu meja, notifikasi) membuka layar HP-nya, bukan layar komputer yang menyempit.
 * Yang belum terdaftar tetap tampil sebagai layar bersama. "Tampilan lengkap" (`opts.lengkap`) memaksa layar bersama untuk
 * pekerjaan yang jarang (saringan lanjut, unduh, cetak laporan).
 *
 * Menambah layar HP = satu baris di sini + isinya (`isi[id]`) di aplikasinya. `app` = aplikasi HP yang memilikinya
 * (`mobileAppKind`: "warehouse", "qc", "ops", …). Hak bukanya sama dengan menu komputernya (`resolveDeepLinkTarget`).
 *   { id, app, view, tab?, judul, kelompok, hitung?, tersembunyi? }
 *     · `kelompok` = tempatnya di menu Lainnya; `hitung` = kunci jumlah dari server (`GET /wms/hp/ringkas` untuk gudang);
 *     · `id` tunggal di dalam satu aplikasi (dua aplikasi boleh memakai layar yang sama, mis. Tugas dan Absen);
 *     · `lewat: true` = pintu lain ke layar yang sama (tidak ditulis dua kali di menu); `juga` = layar komputer lain yang isinya ada di layar HP ini.
 */
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import { mobileAppKind } from "./mobileLayout";

const G = "warehouse";
const M = "qc";
export const LAYAR_HP = [
  { id: "meja-gudang", app: G, view: "warehouse-admin-desk", judul: "Meja Gudang", kelompok: "kerja" },
  { id: "tugas", app: G, view: "todo-tasks", judul: "Tugas saya", kelompok: "kerja", hitung: "tugas" },
  { id: "absen", app: G, view: "hr-my-profile", judul: "Absen dan profil", kelompok: "kerja" },
  { id: "surat-jalan", app: G, view: "goods-receipts", judul: "Kedatangan barang", kelompok: "gudang", hitung: "kedatangan" },
  { id: "rak", app: G, view: "wms-locations", judul: "Lokasi Rak", kelompok: "gudang", hitung: "rak" },
  { id: "transfer", app: G, view: "operations", tab: "transfer", judul: "Transfer gudang", kelompok: "gudang", hitung: "transfer" },
  { id: "opname", app: G, view: "operations", tab: "opname", judul: "Stock opname", kelompok: "gudang", hitung: "opname" },
  { id: "pengiriman", app: G, view: "logistics", judul: "Pengiriman", kelompok: "gudang", hitung: "pengiriman" },
  { id: "kendaraan", app: G, view: "vehicle-logs", judul: "Kendaraan", kelompok: "gudang" },
  { id: "terima-retur", app: G, view: "returns", judul: "Terima retur", kelompok: "mutu" },
  { id: "kiriman-retur", app: G, view: "return-manifests", judul: "Kiriman retur", kelompok: "mutu" },
  { id: "perbaikan", app: G, view: "repair-orders", judul: "Perbaikan", kelompok: "mutu", hitung: "perbaikan" },
  { id: "bs", app: G, view: "stock-bs", judul: "Barang BS", kelompok: "stok" },
  { id: "stok", app: G, view: "inventory-board", judul: "Stok", kelompok: "stok",
    juga: [{ view: "stock-rolls" }, { view: "operations", tab: "stok" }, { view: "operations", tab: "roll" }] },   // STOK-1 — juga tautan lama ke Saldo Stok dan Roll
  { id: "outbound", app: G, view: "wms-outbound", judul: "Barang keluar", lewat: true },
  { id: "potong", app: G, view: "wms-cutting", judul: "Potong", kelompok: "gudang", hitung: "sample_cut" },
  { id: "inbound", app: G, view: "my-desk", judul: "Barang masuk", lewat: true },   // Meja Saya gudang = tab Masuk / Keluar
  // Mutu (QC dan MD Quality). `hitung` = kunci jumlah dari `GET /inspections/hp/ringkas`.
  { id: "tugas", app: M, view: "todo-tasks", judul: "Tugas saya", kelompok: "kerja", hitung: "tugas" },
  { id: "absen", app: M, view: "hr-my-profile", judul: "Absen dan profil", kelompok: "kerja" },
  { id: "kedatangan", app: M, view: "qc-inspection", judul: "Kedatangan", kelompok: "mutu", hitung: "kedatangan" },
  { id: "spk", app: M, view: "inspections", judul: "SPK inspeksi", kelompok: "mutu", hitung: "saya" },
  { id: "retur", app: M, view: "returns", judul: "Retur untuk diperiksa", kelompok: "mutu", hitung: "retur" },
  { id: "mutu", app: M, view: "quality-hub", judul: "Mutu", lewat: true },
];

/** Layar HP yang boleh dibuka akun ini, urut seperti di atas. */
export function layarHpMilik(user) {
  const app = mobileAppKind(user?.role);
  return LAYAR_HP.filter((l) => l.app === app && resolveDeepLinkTarget(l.view, user?.role));
}

/** Layar HP untuk satu layar komputer (`tab` dibandingkan bila barisnya menyebut tab), atau `null`. */
export function layarHpUntuk(user, view, tab = "") {
  const app = mobileAppKind(user?.role);
  const cocok = LAYAR_HP.filter((l) => l.app === app).flatMap((l) => [l, ...(l.juga || []).map((j) => ({ ...l, tab: undefined, ...j }))]).filter((l) => l.view === view);
  if (!cocok.length || !resolveDeepLinkTarget(view, user?.role)) return null;
  return cocok.find((l) => l.tab && l.tab === tab) || cocok.find((l) => !l.tab) || (tab ? null : cocok[0]) || null;
}
