/**
 * buktiKasApi (G5-C BK-1, O7-3/O7-4) — satu tempat jalur `/api/bukti-kas` (Bukti Kas Keluar / Masuk) untuk layar Transaksi
 * Kas (bagian Bukti kas + tombol per baris), Rekonsiliasi Bank (baris tercocok), rincian jurnal kas, dan rincian dokumen
 * kas kecil. Bukti kas TIDAK menjurnal: dokumen pengelompok bernomor (`{KODE PT}/BKK-YYMM-NNNN`) yang menunjuk 1…n kas
 * satu rekening & arah; dicetak lewat registri PDF (`cash_voucher_out` / `cash_voucher_in`).
 *
 * Izin (bukan nama peran): lihat & cetak `cash_voucher.view` (+ `document.print`) · buat `cash_voucher.create` · batal
 * `cash_voucher.void`. Buat & batal dikirim ber-Idempotency-Key (awalan idempotensi server `/api/bukti-kas`).
 */
import axios, { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import { can } from "../../../config/roles";

export const DASAR_BUKTI = `${API}/bukti-kas`;
/** Jenis bukti (kunci = `jenis` server). */
export const JENIS_BUKTI = {
  bkk: { label: "BKK", judul: "Bukti Kas Keluar", docType: "cash_voucher_out" },
  bkm: { label: "BKM", judul: "Bukti Kas Masuk", docType: "cash_voucher_in" },
};
export const STATUS_BUKTI = {
  aktif: { label: "Aktif", tone: "success", icon: "check" },
  batal: { label: "Dibatalkan", tone: "neutral", icon: "ban" },
};

export const izinBukti = (perms) => ({
  lihat: can(perms, "cash_voucher", "view"),
  buat: can(perms, "cash_voucher", "create"),
  batal: can(perms, "cash_voucher", "void"),
});

export const daftarBukti = (params) => axios.get(DASAR_BUKTI, { params }).then((r) => r.data);
export const rincianBukti = (id) => axios.get(`${DASAR_BUKTI}/${id}`).then((r) => r.data);
export const buktiUntukKas = (cashId) => axios.get(`${DASAR_BUKTI}/kas/${cashId}`).then((r) => r.data);
export const buktiUntukMutasi = (lineId) => axios.get(`${DASAR_BUKTI}/mutasi/${lineId}`).then((r) => r.data);
export const calonBukti = (params) => axios.get(`${DASAR_BUKTI}/calon`, { params }).then((r) => r.data);

/** Buat bukti untuk 1 kas (per transaksi) atau banyak kas (gabungan). `intent` = `useIntentKey`. */
export const buatBukti = (intent, cashIds) => intent.send({ aksi: "buat", cash_ids: cashIds },
  (k) => moneyPost(DASAR_BUKTI, { cash_ids: cashIds }, k)).then((r) => r.data);
export const buatBuktiMutasi = (intent, lineId) => intent.send({ aksi: "mutasi", lineId },
  (k) => moneyPost(`${DASAR_BUKTI}/mutasi/${lineId}`, {}, k)).then((r) => r.data);
export const batalBukti = (intent, id, alasan) => intent.send({ aksi: "batal", id, alasan },
  (k) => moneyPost(`${DASAR_BUKTI}/${id}/batal`, { alasan }, k)).then((r) => r.data);

/** "Per transaksi" / "Gabungan 3 transaksi" / "Dari mutasi bank". */
export function modeBukti(doc) {
  const n = (doc?.cash_ids || doc?.items || []).length;
  if (String(doc?.sumber || "").startsWith("mutasi:")) return n > 1 ? `Dari mutasi bank · ${n} transaksi` : "Dari mutasi bank";
  return doc?.mode === "gabung" ? `Gabungan ${n} transaksi` : "Per transaksi";
}
