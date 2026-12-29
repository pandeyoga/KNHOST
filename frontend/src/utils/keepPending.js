/**
 * keepPending — kata dan penjelasan Keep / Pending yang dipakai SEMUA layar (S14). Nama keadaannya dari kamus server
 * (`kamusStatus.json`); artinya: Keep = barangnya ada dan ditahan, Pending = barangnya belum ada. "Belum diverifikasi
 * Admin Sales" = keadaan pesanannya, bukan barangnya.
 */
import kamusStatus from "./kamusStatus.json";
import { formatDateShort, formatDateTime } from "./formatters";

export const KEADAAN = kamusStatus.ranah.keadaan_barang;

export const JELAS_KEEP_PENDING = "Keep: barangnya ada dan sedang ditahan untuk pesanan yang belum jalan. "
  + "Pending: barangnya belum ada, pesanan menunggu kedatangan; pesanan yang baru terisi sebagian juga di sini. "
  + "Belum diverifikasi Admin Sales: pesanannya belum diperiksa, apa pun keadaan barangnya.";

/** Satu kalimat batas waktu dari pengaturan PT (`batas` dari server). */
export function kalimatBatas(batas) {
  if (!batas) return "";
  const umur = batas.hari_umur > 0
    ? `Pesanan yang belum jalan lebih dari ${batas.hari_umur} hari ditandai lewat batas umur dan hanya bisa diperpanjang Admin Sales.`
    : "Umur pesanan yang belum jalan tidak dibatasi.";
  const tunggu = batas.hari_tunggu > 0 ? ` Selama menunggu keputusan manajer paling lama ${batas.hari_tunggu} hari, lalu rollnya dilepas dan pesanannya tetap ada.` : "";
  return `Barang ditahan ${batas.hari_tahan} hari sejak dipesan atau diperpanjang.${tunggu} ${umur}`;
}

/** PP-28 — batasnya boleh disambung terus, jadi disebut: sudah berapa kali dan sejak kapan. "" = baru sekali. `tahan` dari server. */
export const teksTahan = (tahan) => (tahan?.kali > 1 ? `ditahan ${tahan.kali} kali sejak ${formatDateShort(tahan.sejak)}` : "");

/** Sisa waktu tahan: { teks, nada } — nada "danger" lewat, "warning" segera habis, "" biasa. */
export function sisaWaktu(baris, kini = Date.now()) {
  if (!baris?.sampai) return { teks: "Tanpa batas waktu", nada: "" };
  const jam = (new Date(baris.sampai).getTime() - kini) / 3600000;
  if (Number.isNaN(jam)) return { teks: "Tanpa batas waktu", nada: "" };
  if (jam <= 0) return { teks: "Lewat batas", nada: "danger" };
  const teks = jam < 1 ? "Kurang dari 1 jam lagi" : jam < 48 ? `${Math.floor(jam)} jam lagi` : `${Math.floor(jam / 24)} hari lagi`;
  return { teks, nada: baris.segera_habis ? "warning" : "" };
}

/** Keterangan batas untuk disorot / unduhan: tanggal jam WIB + jenis batasnya. */
export const teksBatas = (baris) => (baris?.sampai
  ? `${baris.jenis_batas === "bayar" ? "Batas bayar" : "Ditahan sampai"} ${formatDateTime(baris.sampai)}` : "Tanpa batas waktu");
