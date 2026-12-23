/**
 * alamatPelanggan — SATU pemilih alamat pelanggan untuk semua layar (G2-A), padanan `services/customer_identity.py`.
 *
 * `addresses[0]` bukan alamat utama: urutannya urutan dibuat, dan yang pertama bisa sudah diarsipkan. Dijaga
 * `scripts/guardrails/verify_pemilih_alamat.py`.
 * Kota pelanggan (`customer.city`) = kota tokonya (dari pendaftaran), bukan alamat kirim.
 */
const teksIsi = (v) => String(v || "").trim();
const terisi = (v) => teksIsi(v).replace(/^-+|-+$/g, "").trim().length >= 3;   // "-" bukan alamat (= server)

/** Alamat yang masih dipakai (yang diarsipkan tidak ditawarkan lagi). */
export const alamatAktif = (customer) => (customer?.addresses || []).filter((a) => !a.archived_at);
export const alamatArsip = (customer) => (customer?.addresses || []).filter((a) => a.archived_at);

/** Alamat utama untuk kirim; `null` bila pelanggan belum punya alamat. */
export function alamatUtama(customer) {
  const list = alamatAktif(customer);
  return list.find((a) => a.is_primary) || list[0] || null;
}

/** Alamat kirim yang dipilih; tanpa pilihan (atau pilihannya sudah tidak dipakai) → utama. */
export const alamatKirim = (customer, id = "") =>
  (id && alamatAktif(customer).find((a) => a.id === id)) || alamatUtama(customer);

/** Alamat untuk faktur; tanpa tanda khusus sama dengan alamat kirim utama. */
export const alamatTagih = (customer) => alamatAktif(customer).find((a) => a.is_billing) || alamatUtama(customer);

/** Isian yang masih kurang supaya barang bisa dikirim. Nama & telepon penerima boleh ikut PIC pelanggan. */
export function kekuranganAlamat(alamat, customer = null) {
  const a = alamat || {};
  return [
    !terisi(a.address) && "alamat jalan",
    !teksIsi(a.city) && "kota",
    !teksIsi(a.recipient_name) && !teksIsi(customer?.pic_name) && "nama penerima",
    !teksIsi(a.phone) && !teksIsi(customer?.phone) && "telepon penerima",
  ].filter(Boolean);
}

/** Alamat kirim terpilih sudah lengkap — syarat membuat pesanan yang dikirim (ambil sendiri tidak memakai ini). */
export function alamatSiapKirim(customer, id = "") {
  const a = alamatKirim(customer, id);
  return Boolean(a) && kekuranganAlamat(a, customer).length === 0;
}

/** "Jl. Braga 1, Sumur Bandung, Kota Bandung 40111" */
export const teksAlamat = (a) => {
  const kota = [teksIsi(a?.city), teksIsi(a?.postal_code)].filter(Boolean).join(" ");
  return [teksIsi(a?.address), teksIsi(a?.district), kota].filter(Boolean).join(", ");
};
