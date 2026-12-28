import { formatQty, isMasked, NOMINAL_MASK } from "./formatters";

/**
 * EPIC-VAR — Pengelompokan produk berdasarkan template_id untuk tampilan katalog.
 * PRINSIP: 1 varian = 1 SKU (product_id). Pengelompokan ini HANYA presentation
 * (katalog POS). Inventory/WMS/receiving tetap per-SKU.
 *
 * Produk tanpa template_id → grup tunggal (key = product.id).
 */

/** L01 — POV tanpa grade/asal (field disembunyikan server): varian yang tampak kembar (beda grade/asal
 *  saja) digabung jadi SATU varian per warna. Stok = jumlah anggota; anggota disimpan di `merged_members`
 *  (urut stok terbanyak) supaya keranjang memecah qty ke SKU nyata. Tampilan saja — SO tetap per-SKU. */
export function mergeHiddenTwins(products = []) {
  const map = new Map();
  for (const p of products) {
    if (p.grade || p.origin) { map.set(`id:${p.id}`, [p]); continue; }
    const key = [p.template_id || p.id, JSON.stringify(p.variant_attrs || {}), p.color || "", p.name || "", p.versi_pemasok || ""].join("|");   // VP-3 — versi lain bukan kembar
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(p);
  }
  return Array.from(map.values()).map((members) => {
    if (members.length === 1) return members[0];
    const sorted = [...members].sort((a, b) => Number(b.available_qty || 0) - Number(a.available_qty || 0));
    const prices = members.map((m) => Number(m.price || 0));
    return {
      ...sorted[0],
      available_qty: members.reduce((s, m) => s + Number(m.available_qty || 0), 0),
      roll_count: members.reduce((s, m) => s + Number(m.roll_count || 0), 0),
      ...(sorted[0].entity_available_qty == null ? {} : {   // G5-B — milik PT penjual ikut dijumlah, sama seperti stok grup
        entity_available_qty: members.reduce((s, m) => s + Number(m.entity_available_qty || 0), 0),
        entity_roll_count: members.reduce((s, m) => s + Number(m.entity_roll_count || 0), 0) }),
      ...(members.some((m) => isMasked(m.price)) ? { price_min: NOMINAL_MASK, price_max: NOMINAL_MASK }
        : { price_min: Math.min(...prices), price_max: Math.max(...prices) }),
      merged_members: sorted,
    };
  });
}

/**
 * VP-3 — satu warna yang datang dari beberapa pemasok menjadi SATU pilihan; tiap versinya ada di `versi` (urut nomor versi). Kelompoknya
 * `kelompok_jual` (dari server) ditambah mutu yang boleh dilihat orangnya. Stoknya TIDAK dijumlah di sini: tiap versi menyebut jumlahnya sendiri,
 * dan versi mana yang dipakai ditentukan server (`components/VersiWarna.jsx`). Warna satu pemasok dikembalikan apa adanya.
 */
export function satukanVersi(variants = []) {
  const kunci = (p) => (p.kelompok_jual ? `${p.kelompok_jual}|${p.grade || ""}` : `id:${p.id}`);
  const map = new Map();
  for (const p of variants) map.set(kunci(p), [...(map.get(kunci(p)) || []), p]);
  return Array.from(map.values()).flatMap((isi) => {
    if (new Set(isi.map((p) => p.versi_pemasok)).size < 2) return isi;
    const urut = [...isi].sort((a, b) => Number(a.versi_pemasok || 0) - Number(b.versi_pemasok || 0));
    const tampil = [...urut].sort((a, b) => Number(b.entity_available_qty ?? b.available_qty ?? 0) - Number(a.entity_available_qty ?? a.available_qty ?? 0))[0];
    return [{ ...tampil, versi: urut }];
  });
}

/** Barang per versi di balik daftar pilihan warna; warna satu versi = dirinya sendiri. */
export const semuaVersi = (variants = []) => variants.flatMap((v) => v.versi || [v]);
/** Semua barang nyata di balik satu pilihan: tiap versi, dan mutu yang disembunyikan di dalamnya. */
export const anggotaVarian = (v) => (v?.versi || [v]).flatMap((x) => x?.merged_members || [x]);
/** "Versi 2" bila warna barang ini datang dari beberapa pemasok, selain itu "". */
export const labelVersi = (p) => (p?.versi_warna?.jumlah > 1 ? `Versi ${p.versi_warna.nomor}` : "");

/** UAT 24 Okt (P1.3) — SKU eksklusif pelanggan LAIN tidak tampil di katalog saat pelanggan aktif sudah dipilih.
 *  Pembeli lama desain yang kini customer label (`exclusive_allow_customer_ids`) tetap melihatnya. */
export function visibleToCustomer(p, customerId) {
  const owner = p?.exclusive_customer_id;
  if (!owner || !customerId) return true;
  return owner === customerId || (p.exclusive_allow_customer_ids || []).includes(customerId);
}

/** GRG-BSK-FIX (review akhir, M11) — produk BS kiloan (`bs_kiloan`, mis. "BS Kiloan Campur" harga 0) hanya dijual lewat
 *  Pesanan BS (layar Barang BS › Jual BS); di katalog pesanan reguler/POS server menolaknya (409 BS_HANYA_PESANAN_BS),
 *  jadi tidak ditawarkan di katalog. */
export const jualReguler = (p) => !p?.bs_kiloan;

/** P6.3 — teks pencarian katalog ikut kode/nama desain & kategorinya. */
export const designSearchText = (p) => [p?.design_code, p?.design_title, p?.pattern_category_name, p?.design_category_name,
  ...(p?.design_tags || [])].filter(Boolean).join(" ");

export function groupByTemplate(products = []) {
  products = satukanVersi(mergeHiddenTwins(products));
  const map = new Map();
  for (const p of products) {
    const key = p.template_id || p.id;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(p);
  }
  return Array.from(map.entries()).map(([key, variants]) => {
    const tiap = semuaVersi(variants);   // angka kartu = seluruh artikel: semua warna, semua versinya
    const prices = variants.flatMap((v) => anggotaVarian(v).map((m) => Number(m.price || 0)));
    const totalAvailable = tiap.reduce((s, v) => s + Number(v.available_qty || 0), 0);
    // F2 (UoM SSOT) — total roll tersedia lintas varian (1 produk = 1 base_unit; roll beda panjang)
    const totalRolls = tiap.reduce((s, v) => s + Number(v.roll_count || 0), 0);
    // Trial 22 Okt (B6) — stok milik PT penjual (aktif) terpisah dari stok grup; null = tidak ada rincian per PT.
    const stockEntityName = (variants.find((v) => v.stock_entity_name) || {}).stock_entity_name || "";
    const totalOwn = stockEntityName ? tiap.reduce((s, v) => s + Number(v.entity_available_qty || 0), 0) : null;
    const totalOwnRolls = stockEntityName ? tiap.reduce((s, v) => s + Number(v.entity_roll_count || 0), 0) : null;
    // Representatif: varian dengan stok tertinggi (fallback varian pertama).
    const rep =
      [...variants].sort((a, b) => Number(b.available_qty || 0) - Number(a.available_qty || 0))[0] ||
      variants[0];
    return {
      key,
      base: rep,
      name: rep.template_name || rep.name,
      category: rep.category,
      image: rep.image,
      description: rep.description || "",  // F3 — deskripsi representatif (fallback popup)
      variants,
      isMulti: variants.length > 1,
      priceMin: prices.length ? Math.min(...prices) : 0,
      priceMax: prices.length ? Math.max(...prices) : 0,
      totalAvailable,
      totalRolls,
      stockEntityName,
      totalOwn,
      totalOwnRolls,
      anyAvailable: tiap.some((v) => Number(v.available_qty || 0) > 0),
    };
  });
}

/** Label varian yang mudah dibaca: pakai variant_label bila ada, fallback warna · grade. */
// Nilai sumbu "kosong" (XX) tidak ditampilkan; kode pendek diberi awalan agar terbaca.
const NONE_LABELS = new Set(["tidak ada", "xx", "-", "—"]);
const ATTR_PREFIX = { color: "Warna ", grade: "Grade " };

export function variantLabel(p) {
  if (!p) return "";
  return (
    Object.entries(p.variant_attrs || {})
      .filter(([, v]) => v !== null && v !== "" && !NONE_LABELS.has(String(v).trim().toLowerCase()))
      .map(([k, v]) => (ATTR_PREFIX[k] && /^[\w.-]{1,6}$/.test(String(v)) && !String(v).toLowerCase().startsWith(ATTR_PREFIX[k].toLowerCase().trim()) ? `${ATTR_PREFIX[k]}${v}` : v))
      .join(" · ") ||
    p.variant_label ||
    [p.color, p.grade ? `Grade ${p.grade}` : ""].filter(Boolean).join(" · ") ||
    p.sku ||
    ""
  );
}

export function variantAttributes(product) {
  if (!product) return {};
  const attrs = product.variant_attrs || {};
  if (Object.keys(attrs).length) return attrs;
  return Object.fromEntries(Object.entries({ color: product.color, grade: product.grade, origin: product.origin, lebar: product.lebar, quality: product.variant }).filter(([k, v]) => v !== undefined && v !== null && v !== "" && !(k === "quality" && ["Regular", "Standard"].includes(v))));
}

/** L01 — total harga kartu gabungan mengikuti pecahan qty ke SKU nyata (stok terbanyak dulu). */
export function mergedLineTotal(product, qty, unitPrice) {
  const members = product?.merged_members;
  if (!(members?.length > 1)) return unitPrice * (Number(qty) || 0);
  let left = Number(qty) || 0;
  let total = 0;
  members.forEach((m, i) => {
    if (left <= 0) return;
    const take = i === members.length - 1 ? left : Math.min(left, Number(m.available_qty || 0));
    total += take * Number(m.price || 0);
    left -= take;
  });
  return total;
}

/** Trial 22 Okt (B6) — teks stok PT penjual vs grup untuk kartu/quickview sales.
 *  `own` null → tidak ada rincian per PT (cakupan gabungan) → hanya angka grup. */
export function ownStockText(own, ownRolls, unit) {
  if (own == null) return "";
  return Number(own) > 0 ? `${formatQty(own)} ${unit} · ${ownRolls || 0} roll` : "kosong";
}
