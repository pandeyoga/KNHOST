/** PP-07 — nilai retur beli di layar mana pun. Retur yang harga belinya belum diketahui (`harga_belum_diisi`) menyebut keadaannya, tidak pernah "Rp 0".
 *  Orang gudang tidak mengisi harga, jadi yang dibacanya siapa yang ditunggu. */
import { formatCurrency } from "../../utils/formatters";

export const HARGA_BELUM = "Harga belum diisi";

/** Siapa yang ditunggu datang dari server (`harga_ditunggu`: peran yang memegang izinnya), tidak ditulis tetap di layar. */
export const teksHargaBelum = (ret, gudang = false) => (gudang ? `Menunggu harga dari ${ret?.harga_ditunggu || "yang mengisi harga"}` : HARGA_BELUM);
/** Nilai dokumennya: `total_amount`, atau kolom lain yang disebut. */
export const nilaiRetur = (ret, gudang = false, nilai = ret?.total_amount) => (ret?.harga_belum_diisi ? teksHargaBelum(ret, gudang) : formatCurrency(nilai));
/** Harga atau subtotal satu barisnya; baris lain di retur yang sama bisa sudah berharga. */
export const nilaiBaris = (ret, it, kolom, gudang = false) => (ret?.harga_belum_diisi && (gudang || it?.harga_belum_diisi) ? teksHargaBelum(ret, gudang) : formatCurrency(it?.[kolom]));

/** PP-12 — nilai yang tampil di layar penyetujunya ikut dikirim: yang akan dibukukan lain dari itu = 409 `angka_berubah`, dilihat dulu. */
export const dilihatRetur = (ret) => (Number.isFinite(ret?.grand_total) ? { nilai_dilihat: ret.grand_total } : {});

/** Baris yang boleh diisi di rincian returnya: yang belum berharga, atau yang diisi lewat sana juga dan returnya belum disetujui. */
export const barisIsiHarga = (ret) => (ret?.items || []).map((it, line) => ({ ...it, line }))
  .filter((it) => (ret.harga_belum_diisi && it.harga_belum_diisi)
    || (it.price_source === "diisi" && ["draft", "pending_approval"].includes(ret.status)));
