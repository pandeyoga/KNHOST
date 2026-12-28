/**
 * gabungRevisi (P1-C, D1) — PO sudah direvisi orang lain sejak formulir revisi dibuka: isi terbarunya digabung ke formulir tanpa
 * menghilangkan ketikan. Isian yang tidak diubah perevisi memakai nilai terbaru; yang diubah dua-duanya tetap seperti ketikan dan
 * disebut supaya dipilih. Baris yang sudah ada barangnya datang selalu mengikuti PO (terkunci di formulir dan di server).
 */
import { formatCurrency, formatDate, formatDecimal, isMasked } from "../../../utils/formatters";
import { teksPpn } from "./hargaBeli";

/** Isian formulir revisi dari isi PO. */
export const isianRevisi = (po) => ({
  supplierId: po.supplier_id || "", supplierName: po.supplier_name || "", supplierContact: po.supplier_contact || "",
  siteId: po.ship_to_site_id || "", eta: String(po.expected_delivery_date || "").slice(0, 10), notes: po.notes || "",
  orderDisc: isMasked(po.order_discount_percent) ? 0 : Number(po.order_discount_percent || 0), taxMode: po.tax_mode || "", termin: po.payment_term_code || "", hargaPpn: teksPpn(po.price_includes_ppn ?? ({ included: true, excluded: false }[po.ppn_mode])),
  items: (po.items || []).map((it) => ({
    product_id: it.product_id, sku: it.sku, product_name: it.product_name, quantity: Number(it.quantity || 0), unit: it.unit || "meter",
    price: isMasked(it.price) ? it.price : Number(it.price || 0),
    discount_percent: isMasked(it.discount_percent) ? it.discount_percent : Number(it.discount_percent || 0),
    received_qty: Number(it.received_qty || 0), ...(it.price_source ? { price_source: it.price_source } : {}),
  })),
});

const ISIAN = [
  ["supplierId", "Pemasok", (po) => po.supplier_name], ["supplierName", "Nama pemasok"], ["supplierContact", "Kontak pemasok"],
  ["siteId", "Lokasi kirim", (po) => po.ship_to_site_name || po.warehouse_name], ["eta", "Perkiraan datang", (po, v) => formatDate(v)],
  ["notes", "Catatan"], ["orderDisc", "Diskon pesanan", (po, v) => `${formatDecimal(v)}%`],
  ["taxMode", "PPN", (po, v) => (v === "non_ppn" ? "Tanpa PPN" : "Mengikuti pengaturan")], ["termin", "Termin bayar"],
  ["hargaPpn", "Harga termasuk PPN", (po, v) => ({ yes: "Sudah termasuk", no: "Belum termasuk" }[v] || "Mengikuti pengaturan")],
];
const KOLOM = [
  ["quantity", "Jumlah", (v, b) => `${formatDecimal(v)} ${b.unit}`], ["unit", "Satuan", (v) => v],
  ["price", "Harga", (v) => (isMasked(v) ? v : formatCurrency(v))], ["discount_percent", "Diskon", (v) => (isMasked(v) ? v : `${formatDecimal(v)}%`)],
];
const sama = (a, b) => String(a ?? "") === String(b ?? "") || (a !== "" && b !== "" && Number(a) === Number(b));
const nama = (it) => it.product_name || it.sku;   // sama dengan yang disebut kalimat penolakan server
const menurutBarang = (items) => Object.fromEntries(items.map((it) => [it.product_id, it]));

/**
 * → `{ isian, bentrok: [{ field, label, nilai }] }`. `dasar` = PO saat formulir dibuka · `terbaru` = PO sekarang · `kini` = isian
 * formulir (bentuk `isianRevisi`). `bentrok` = yang diubah dua-duanya; `isian` memuat ketikan perevisinya.
 */
export function gabungRevisi(dasar, terbaru, kini) {
  const a = isianRevisi(dasar), b = isianRevisi(terbaru), isian = { items: [] }, bentrok = [];
  ISIAN.forEach(([k, label, teks]) => {
    const diubah = !sama(kini[k], a[k]);
    isian[k] = diubah ? kini[k] : b[k];
    if (diubah && !sama(a[k], b[k]) && !sama(kini[k], b[k])) bentrok.push({ field: k, label, nilai: (teks ? teks(terbaru, b[k]) : b[k]) || "kosong" });
  });
  const lama = menurutBarang(a.items), baru = menurutBarang(b.items), ada = menurutBarang(kini.items);
  kini.items.forEach((it) => {
    const x = lama[it.product_id], y = baru[it.product_id];
    const ubahan = KOLOM.filter(([k]) => !x || !sama(it[k], x[k]));
    if (!y) {
      if (x && !ubahan.length) return;   // dihapus orang lain dan tidak diubah di sini
      isian.items.push(it);
      if (x) bentrok.push({ field: `baris:${it.product_id}`, label: `Baris ${nama(it)}`, nilai: "dihapus" });
      return;
    }
    const terkunci = y.received_qty > 0;
    ubahan.filter(([k]) => !sama(it[k], y[k]) && (!x || terkunci || !sama(x[k], y[k])))
      .forEach(([k, label, teks]) => bentrok.push({ field: `${k}:${it.product_id}`, label: `${label} ${nama(y)}`, nilai: teks(y[k], y) }));
    isian.items.push({ ...y, ...(terkunci ? {} : Object.fromEntries(ubahan.map(([k]) => [k, it[k]]))) });
  });
  b.items.filter((y) => !ada[y.product_id]).forEach((y) => {
    const x = lama[y.product_id], terkunci = y.received_qty > 0;
    if (x && !terkunci && KOLOM.every(([k]) => sama(x[k], y[k]))) return;   // dihapus di sini, tidak diubah orang lain
    if (x) bentrok.push({ field: `baris:${y.product_id}`, label: `Baris ${nama(y)}`, nilai: `${formatDecimal(y.quantity)} ${y.unit}` });
    if (!x || terkunci) isian.items.push(y);
  });
  return { isian, bentrok };
}

/** Isian formulir dengan yang bentrok diganti nilai PO terbaru; ketikan lain tetap. */
export function pakaiTerbaru(terbaru, kini, bentrok) {
  const b = isianRevisi(terbaru), baru = menurutBarang(b.items), hasil = { ...kini, items: [...kini.items] };
  bentrok.forEach(({ field }) => {
    const [k, pid] = field.split(":");
    if (!pid) { hasil[k] = b[k]; return; }
    const i = hasil.items.findIndex((it) => it.product_id === pid), y = baru[pid];
    if (!y) hasil.items = hasil.items.filter((it) => it.product_id !== pid);
    else if (i < 0) hasil.items.push(y);
    else hasil.items[i] = k === "baris" ? y : { ...hasil.items[i], [k]: y[k] };
  });
  return hasil;
}
