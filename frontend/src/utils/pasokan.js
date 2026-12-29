/**
 * Pembagian jumlah yang dipesan (gelombang besar G5-B) — satu kalimat di jendela barang, checkout, dan rincian pesanan:
 * berapa dari stok, berapa dari barang yang akan datang dan masih bebas, berapa dari PT lain, dan berapa yang belum ada
 * pasokannya. Pesanan tidak ditolak karena kurang (Pending), tetapi yang belum ada pasokannya selalu disebut.
 * Sebelum simpan = perkiraan dari angka stok; sesudahnya = yang benar-benar terikat menurut server (`pasokan`).
 */
import { formatDateShort, formatQty } from "./formatters";

/** Pasokan yang bukan lagi (atau belum) punya tanggal datang (`kedatangan[].tahap`, `services/pasokan_bebas.py`). */
export const TEKS_TAHAP = {
  periksa_mutu: "sudah tiba, menunggu periksa mutu", siap: "sudah tiba, menunggu dibagikan",
  dipindah: "sudah tiba, sedang dipindah ke gudang simpan", setuju_ulang: "PO-nya diubah, menunggu persetujuan",
  diproses: "sedang diterima gudang",
};

const bulat = (n) => Math.round(n * 100) / 100;

/** Angka di tombol varian: "Tersedia" PT penjual, sama dengan rincian di bawahnya. Tanpa rincian per PT, jumlahnya milik
 *  semua PT dan disebut begitu. */
export function tersediaVarian(v) {
  const grup = Number(v?.available_qty || 0), pt = v?.entity_available_qty == null ? null : Number(v.entity_available_qty);
  if (pt > 0) return { ada: true, teks: `Tersedia ${formatQty(pt)}` };
  if (grup <= 0) return { ada: false, teks: "Habis" };
  return { ada: pt === null, teks: pt === null ? `Tersedia ${formatQty(grup)} di semua PT` : "Ada di PT lain" };
}

/** `sales` = tiga angka stok (`useAngkaStok`); urutannya sama dengan pratinjau alokasi di server. */
export function bagiPasokan(sales, qty) {
  let sisa = Math.max(Number(qty) || 0, 0);
  const ambil = (ada) => { const n = bulat(Math.min(sisa, Math.max(Number(ada) || 0, 0))); sisa = bulat(sisa - n); return n; };
  return { stok: ambil(sales?.tersedia?.qty), datang: ambil(sales?.akan_datang?.qty), ptLain: ambil(sales?.pt_lain?.tersedia), kurang: sisa };
}

/** Pembagian dari satu baris pratinjau alokasi (`POST /sales-orders/preview-allocation`). */
export function bagiBaris(line) {
  const b = line?.breakdown || {};
  return { stok: Number(b.from_stock) || 0, datang: Number(b.from_incoming) || 0, ptLain: Number(b.inter_company) || 0, kurang: Number(b.backorder) || 0 };
}

export function kalimatPasokan({ stok = 0, datang = 0, ptLain = 0, kurang = 0 }, unit = "") {
  const q = (n) => `${formatQty(n)} ${unit}`.trim();
  return [stok > 0 && `${q(stok)} dari stok`, datang > 0 && `${q(datang)} dari kedatangan`,
    ptLain > 0 && `${q(ptLain)} dari PT lain (diatur Admin Sales)`,
    kurang > 0 && `${q(kurang)} belum ada pasokannya (perlu dibeli)`].filter(Boolean).join(", ");
}

/** Kalimat dari `pasokan` jawaban simpan pesanan: yang benar-benar terikat, per barang. */
export function kalimatTerikat(pasokan) {
  return (pasokan || []).map((p) => `${p.product_name || p.sku}: ${[
    ...(p.kedatangan || []).map((k) => `${formatQty(k.qty)} ${p.unit} dari ${k.source === "stok" ? k.label : `kedatangan ${k.number || k.label}`}${TEKS_TAHAP[k.tahap] || k.eta ? ` (${TEKS_TAHAP[k.tahap] || formatDateShort(k.eta)})` : ""}`),
    p.ditahan_lot > 0 && `${formatQty(p.ditahan_lot)} ${p.unit} ditahan dari lot lain, menunggu persetujuan toko`,
    p.dilepas > 0 && `${formatQty(p.dilepas)} ${p.unit} belum ditahan lagi sejak rollnya dilepas`,
    p.belum_ada_pasokan > 0 && `${formatQty(p.belum_ada_pasokan)} ${p.unit} belum ada pasokannya`].filter(Boolean).join(", ")}`).join("; ");
}
