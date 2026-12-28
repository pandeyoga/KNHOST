/** PP-07 — isi awal form Buat PO dan bentuk kirimannya. Form yang sama dipakai PO yang diketik, dari permintaan (satu atau beberapa), dan draf Tanya KN. */
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty, isMasked } from "../../../utils/formatters";

export const formKosong = () => ({
  supplier_id: "", supplier_name: "", supplier_contact: "", warehouse_id: "", ship_to_site_id: "", items: [], expected_delivery_date: "", notes: "",
  order_discount_percent: 0, tax_mode: "", payment_term_code: "", price_includes_ppn: null, ppnDipilih: false,   // belum dipilih orang: ikut sumber harganya
  budget_dimension: "account", budget_key: "",   // R6.3 — tag anggaran (opsional)
});

const sisa = (it) => Math.round((Number(it.quantity || 0) - Number(it.realized_qty || 0)) * 1000) / 1000;
export const barisBeli = (pr) => (pr.items || []).filter((it) => (it.fulfillment_mode || "purchase") !== "makloon" && it.product_id && sisa(it) > 0.0005);
const DIKETIK = ["input", "biaya_pesanan", ""];   // sama dengan `pr_sourcing_service.PERKIRAAN_SAH`: taksiran dari harga pokok atau harga jual tidak ikut
const taksir = (it) => (DIKETIK.includes(it.est_price_source || "") ? Number(it.est_price) || 0 : 0);
const satu = (xs) => { const u = [...new Set(xs.filter(Boolean))]; return u.length === 1 ? u[0] : ""; };

/** Permintaan → isi form. `pilih` = nomor baris per permintaan ({id: [1, 2]}); kosong = semua baris beli yang masih terbuka. Harganya dibiarkan
    kosong: dicari dari pemasoknya di form. Barang yang sama di beberapa permintaan menjadi satu baris. */
export function dariPermintaan(prs, pilih = {}) {
  const m = new Map();
  prs.forEach((pr) => barisBeli(pr).filter((it) => !pilih[pr.id]?.length || pilih[pr.id].includes(it.line_no)).forEach((it) => {
    const r = m.get(it.product_id) || { product_id: it.product_id, sku: it.sku, name: it.product_name, unit: it.unit, quantity: 0, price: 0, discount_percent: 0,
      qty_rolls: 0, unit_factor: it.unit_factor || null, unit_factor_to: it.unit_factor_to || "", expected_grade: "", pr: [] };
    r.quantity = Math.round((r.quantity + sisa(it)) * 1000) / 1000;
    r.qty_rolls = r.qty_rolls === null || it.qty_rolls == null || it.qty_rolls === "" ? null : r.qty_rolls + Math.round(Number(it.qty_rolls) * sisa(it) / Number(it.quantity || 1));
    r.perkiraan = r.perkiraan || taksir(it);   // dipakai pencari harga bila harga pemasoknya belum ada
    r.sisa = r.quantity;
    r.satuanBeda = r.satuanBeda || r.unit !== it.unit;
    r.pr.push({ pr_id: pr.id, number: pr.number, line_no: it.line_no, sisa: sisa(it) });
    m.set(it.product_id, r);
  }));
  const tanggal = prs.map((p) => p.needed_by_date).filter(Boolean).sort();
  return { ...formKosong(), supplier_id: satu(prs.map((p) => p.preferred_supplier_id)), supplier_name: satu(prs.map((p) => p.preferred_supplier_name)),
    ship_to_site_id: satu(prs.map((p) => p.ship_to_site_id)), expected_delivery_date: tanggal[0] || "", items: [...m.values()],
    permintaan: prs.map((p) => ({ id: p.id, number: p.number })) };
}

/** "Penuhi permintaan itu": barang permintaannya ditambahkan ke isi form. Barang yang sudah diketik tetap, dan yang sama ditautkan ke
    permintaannya dengan jumlah dan harga ketikannya; satuannya beda = mengikuti permintaannya, dan disebut di barisnya. `isi` = `dariPermintaan`. */
export function gabungPermintaan(form, isi) {
  const minta = Object.fromEntries(isi.items.map((i) => [i.product_id, i])), sudah = new Set();
  const lama = form.items.map((i) => {
    const m = minta[i.product_id];
    if (!m) return i;
    sudah.add(i.product_id);
    const taut = { pr: [...(i.pr || []), ...m.pr], sisa: Math.round(((i.sisa || 0) + m.sisa) * 1000) / 1000, satuanBeda: i.satuanBeda || m.satuanBeda, perkiraan: i.perkiraan || m.perkiraan };
    return (i.unit || "") === (m.unit || "") ? { ...i, ...taut }
      : { ...i, ...taut, unit: m.unit, quantity: m.quantity, price: "", diketik: false, asal: null, unit_factor: m.unit_factor, unit_factor_to: m.unit_factor_to, dulu: `${formatQty(i.quantity)} ${i.unit}` };
  });
  return { ...form, items: [...lama, ...isi.items.filter((i) => !sudah.has(i.product_id))], permintaan: [...(form.permintaan || []), ...isi.permintaan.filter((p) => !(form.permintaan || []).some((x) => x.id === p.id))],
    supplier_id: form.supplier_id || isi.supplier_id, supplier_name: form.supplier_name || isi.supplier_name, ship_to_site_id: form.ship_to_site_id || isi.ship_to_site_id,
    expected_delivery_date: form.expected_delivery_date || isi.expected_delivery_date };
}

const KOLOM = ["product_id", "quantity", "unit", "price", "discount_percent", "expected_grade", "qty_rolls", "unit_factor", "unit_factor_to", "inspection_requested"];
const baris = (it) => {
  const tertutup = isMasked(it.price);   // tidak tampil untuk akun ini: harga dan diskonnya dicari server bersama, kecuali diskonnya diketik
  const { discount_percent: _d, ...isi } = Object.fromEntries(KOLOM.filter((k) => it[k] !== undefined).map((k) => [k, it[k]]));
  return { ...isi, quantity: parseDecimal(it.quantity) || 0, price: tertutup ? 0 : parseDecimal(it.price) || 0,
    ...((tertutup || isMasked(it.discount_percent)) && !it.diskonDiketik ? {} : { discount_percent: Number(it.discount_percent) || 0 }), ...(it.unit_factor ? {} : { unit_factor: null }) };
};

/** Isi form → isi permintaan ke server; `pr_refs` ada bila PO-nya memenuhi permintaan. */
export function kirimanPO(form) {
  const { permintaan, items, ppnDipilih: _p, ...kepala } = form;
  const isi = { ...kepala, items: items.map(baris) };
  if (!permintaan?.length || !items.some((it) => it.pr?.length)) return isi;
  const nomor = {};
  items.forEach((it) => (it.pr || []).forEach((p) => { (nomor[p.pr_id] = nomor[p.pr_id] || []).push(p.line_no); }));
  delete isi.supplier_name; delete isi.supplier_contact;
  return { ...isi, pr_refs: permintaan.filter((p) => nomor[p.id]).map((p) => ({ pr_id: p.id, line_nos: nomor[p.id] })) };
}
