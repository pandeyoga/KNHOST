/**
 * Perkiraan isi tagihan dari PO sebelum disimpan (PP-12). Keputusan akhirnya di server (`services/isi_tagihan.py`); hitungan di sini memakai
 * batas, aturan PPN, dan harga pembanding yang dikirim server (`GET /purchase-orders/{id}/billing-context`), jadi hasilnya sama.
 */
const angka = (v) => Number(v || 0);
const sen = (v) => Math.round(v * 100) / 100;

/** Baris isian baru dari satu baris PO; jumlah, harga, dan diskonnya terisi dari PO. */
export const barisDariPo = (ctx, it, teks) => ({
  ...it, kunci: `${ctx.po_id}:${it.po_line_id}`, po_id: ctx.po_id, po_number: ctx.po_number, satuan_faktur: it.unit || "",
  billed_qty: it.billable_received > 0 ? teks(it.billable_received) : "", price: teks(it.po_price || ""),
  discount_percent: it.discount_percent ? teks(it.discount_percent) : "", include: it.billable_received > 0,
});

/** Batas PPN faktur (rupiah penuh, dibulatkan ke atas) dan PPN hitungannya atas `neto`. */
export function ppnDari(neto, ppn) {
  const ef = angka(ppn?.efektif);
  if (!ef || neto <= 0) return { hitungan: 0, batas: 0 };
  const dasar = ppn.mode === "included" ? (neto * ef) / (100 + ef) : (neto * ef) / 100;
  const hitungan = ppn.satuan && ppn.satuan !== "dua_desimal" ? Math.round(dasar) : sen(dasar);
  return { hitungan, batas: Math.max(Math.ceil(Math.round(dasar * 1e4) / 1e4), Math.ceil(hitungan)) };
}

/** → { rows, active, gross, diskon, neto, ppn, ppnHitungan, batasPpn, total, overall, selisihTotal }. */
export function hitungTagihanPo(items, { tol = {}, diskonPesanan = 0, ppn, ppnFaktur = "" } = {}) {
  const [qTol, pTol, vTol, maks] = [angka(tol.qty_pct), angka(tol.price_pct), angka(tol.value_rp), angka(tol.max_rp)];
  const termasuk = ppn?.mode === "included" ? 1 + angka(ppn.efektif) / 100 : 1;
  const terpakai = {};
  let selisihTotal = 0;
  const rows = items.map((it) => {
    const billed = angka(it.billed_qty);
    const price = angka(it.price);
    const faktor = angka((it.satuan || []).find((s) => s.unit === it.satuan_faktur)?.faktor) || 1;
    const dalamPo = billed * faktor;
    const baris = `${it.po_id || ""}:${it.po_line_id}`;
    const remaining = it.billable_received - (terpakai[baris] || 0);
    if (it.include) terpakai[baris] = (terpakai[baris] || 0) + dalamPo;
    const gross = sen(billed * price);
    const subtotal = sen(gross * (1 - angka(it.discount_percent) / 100));
    const poNeto = it.po_net_price ?? it.po_price;
    const neto = dalamPo > 0 ? (subtotal * (1 - angka(diskonPesanan) / 100)) / termasuk / dalamPo : 0;
    const lebih = Math.max(0, dalamPo - remaining) * (faktor ? price / faktor : price);
    const overQty = dalamPo > remaining + Math.abs(remaining) * (qTol / 100) + 1e-6 && lebih > vTol + 0.01;
    const beda = poNeto > 0 && dalamPo > 0 ? Math.abs(neto - poNeto) * dalamPo : 0;
    const pvar = poNeto > 0 && dalamPo > 0 ? ((neto - poNeto) / poNeto) * 100 : 0;
    const priceVar = beda > Math.max(1, vTol) + 0.005 && Math.abs(pvar) > pTol + 1e-6;
    if (it.include && billed > 0) selisihTotal += beda;
    const status = overQty ? "blocked" : priceVar || dalamPo > remaining + 1e-6 ? "warning" : "ok";
    return { ...it, billed, price, dalamPo, remaining, overQty, pvar, priceVar, gross, subtotal, status, belumDatang: angka(it.received_qty) <= 0 };
  });
  const active = rows.filter((r) => r.include && r.billed > 0);
  const gross = sen(active.reduce((s, r) => s + r.gross, 0));
  const sesudahBaris = sen(active.reduce((s, r) => s + r.subtotal, 0));
  const neto = sen(sesudahBaris * (1 - angka(diskonPesanan) / 100));
  const p = ppnDari(neto, ppn);
  const ppnRp = p.batas > 0 ? (ppnFaktur === "" || ppnFaktur == null ? p.hitungan : angka(ppnFaktur)) : 0;
  const lewatMaks = maks > 0 && selisihTotal > Math.max(maks, vTol, 1) + 0.005;
  const overall = active.some((r) => r.status === "blocked") ? "blocked" : lewatMaks || active.some((r) => r.status === "warning") ? "warning" : "matched";
  return { rows, active, gross, diskon: sen(gross - neto), neto, ppn: ppnRp, ppnHitungan: p.hitungan, batasPpn: p.batas,
    total: ppn?.mode === "included" ? neto : sen(neto + ppnRp), overall, selisihTotal, lewatMaks };
}
