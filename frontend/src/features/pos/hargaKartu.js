import { anggotaVarian, semuaVersi } from "../../utils/variants";
import { pickPrice } from "../../hooks/useEffectivePrices";

/**
 * Harga satu kartu katalog (kasir komputer & HP). Harga yang berlaku bagi pelanggan (`specialMap`) dipakai bila semua
 * varian punya; selain itu harga umum. G1-I (X1-18) — bila harga umumnya nol, harga yang sudah diketahui tetap
 * ditampilkan, dan `kosong` membedakan "belum ada harga sama sekali" dari "harganya ada di Daftar Harga PT"
 * (`harga_pt_ada` dari dasbor; tampil selama harga pelanggan belum dipilih, sedang dimuat, atau gagal dimuat).
 * Harga tersamar bukan angka, jadi tidak dianggap nol.
 */
export function hargaKartu(group, specialMap = {}) {
  const tiap = semuaVersi(group.variants);   // VP-3 — harga tiap versi ikut, supaya kartunya menulis rentangnya bila berbeda
  const berlaku = tiap
    .map((v) => { const h = pickPrice(specialMap[v.id], 1); return h?.price != null ? Number(h.price) : null; })   // yang bersyarat jumlah tidak dijanjikan di kartu
    .filter((v) => v != null && v > 0);
  const hasEff = berlaku.length > 0 && (berlaku.length === tiap.length || group.priceMax === 0);
  const effMin = hasEff ? Math.min(...berlaku) : group.priceMin;
  const effMax = hasEff ? Math.max(...berlaku) : group.priceMax;
  const adaHargaPt = group.variants.some((v) => anggotaVarian(v).some((m) => m.harga_pt_ada));
  const kosong = effMax !== 0 ? "" : adaHargaPt ? "Harga mengikuti pelanggan" : "Harga belum ditetapkan";
  return { hasEff, effMin, effMax, kosong };
}

/** Barang yang diminta harganya: kartu yang tampil lebih dulu, lalu `lain`; paling banyak `maks`. Katalog memakai
 *  `Infinity`: `useEffectivePrices` memecah permintaannya sendiri supaya alamatnya tidak melebihi batas server. */
export const idHargaKatalog = (groups, jumlah, lain = [], maks = 300) => [...new Set(
  [...groups.slice(0, jumlah).flatMap((g) => semuaVersi(g.variants).map((v) => v.id)), ...lain].filter(Boolean))].slice(0, maks);
