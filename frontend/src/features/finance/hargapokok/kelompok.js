import { formatDecimal } from "../../../utils/formatters";

/** Harga per satuan bisa berdesimal: Rp 29.288,13. */
export const uang = (v) => `Rp ${formatDecimal(v, 2)}`;

/** Nama satu kelompok harga pokok: artikel lalu warnanya. */
export const namaKelompok = (k) => (k.warna ? `${k.nama} ${k.warna}` : k.nama);
