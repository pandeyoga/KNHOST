import { anggotaVarian } from "../../utils/variants";

/**
 * Akan datang yang masih bebas pada satu kartu katalog (komputer & HP): angka PT penjualnya, yaitu PT yang diminta katalog
 * (PT terpilih, atau PT pelanggan saat "Semua PT", sama dengan harga dan stoknya); tanpa PT = jumlah grup. Varian gabungan
 * (grade/asal disembunyikan) dijumlah semua anggotanya.
 */
export const datangKartu = (group) => Math.round(group.variants.flatMap(anggotaVarian).reduce(
  (n, v) => n + Number(v.entity_incoming_free_qty ?? v.incoming_restock_qty ?? 0), 0) * 100) / 100;
