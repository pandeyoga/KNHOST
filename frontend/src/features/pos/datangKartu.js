/**
 * Akan datang yang masih bebas pada satu kartu katalog (komputer & HP). `pt` = PT penjual yang sama dengan harga dan stoknya:
 * PT yang dipilih, atau PT pelanggan saat "Semua PT". Tanpa PT = jumlah grup. Varian gabungan dijumlah semua anggotanya.
 */
export const datangKartu = (group, pt = "") => Math.round(group.variants.flatMap((v) => v.merged_members || [v]).reduce((n, v) => n + Number(
  (pt && v.incoming_free_by_entity ? v.incoming_free_by_entity[pt] : v.entity_incoming_free_qty ?? v.incoming_restock_qty) || 0), 0) * 100) / 100;
