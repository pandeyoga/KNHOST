/**
 * ADAPTASI P5 (spec mode adaptasi §6.6) — daftar "Cetak & Verifikasi" (fungsi murni): cari, saring, kelompok per
 * dokumen asal, ringkasan pilihan. Disaring di klien atas daftar yang SUDAH dimuat (batas daftar tetap ditandai layar).
 * Baris = roll dari `/rfid/untagged-rolls` + `/rfid/print-candidates`; dokumen asal = `source_label` dari server
 * (resolver yang sama dengan pratinjau/job cetak), kosong → "Tanpa dokumen".
 */
import { formatQty } from "../../utils/formatters";

export const NO_DOC = "Tanpa dokumen";
export const NO_LOT = "Tanpa lot";
export const NONE = "__none__";   // nilai saringan untuk "Tanpa dokumen" / "Tanpa lot" ("" = semua)

const cmp = new Intl.Collator("id", { numeric: true, sensitivity: "base" }).compare;
const docKey = (r) => r.source_label || "";

/** Satuan ringkas (sama dengan `unitShort` RollPicker, + meter → m). */
export const unitShort = (u) => (/^y(ar)?d/i.test(u || "") ? "yd" : /^kg|kilo/i.test(u || "") ? "kg"
  : /^m(eter)?$/i.test(u || "") ? "m" : (u || ""));

const productLabel = (r) => (r.product_name ? `${r.product_name}${r.sku ? ` · ${r.sku}` : ""}` : r.sku || "Tanpa produk");

/** Cari satu frasa (huruf besar/kecil diabaikan) di nomor roll, kode/nama produk, lot, atau nomor dokumen asal. */
export function matchesSearch(r, text) {
  const t = String(text || "").trim().replace(/\s+/g, " ").toLowerCase();
  if (!t) return true;
  return [r.roll_no, r.sku, r.product_name, r.lot, r.source_label]
    .some((v) => String(v || "").replace(/\s+/g, " ").toLowerCase().includes(t));
}

export const filterActive = (f) => Boolean(String(f.text || "").trim() || f.product || f.lot || f.source);

export function filterRows(rows, f) {
  return rows.filter((r) => matchesSearch(r, f.text)
    && (!f.product || r.product_id === f.product)
    && (!f.lot || (f.lot === NONE ? !r.lot : r.lot === f.lot))
    && (!f.source || (f.source === NONE ? !docKey(r) : docKey(r) === f.source)));
}

/** Kelompok per dokumen asal: urut nama dokumen (angka alami), "Tanpa dokumen" terakhir; di dalam kelompok urut nomor
 *  roll (stabil, tidak bergantung urutan server). → [{ key, label, rows }] */
export function groupRows(rows) {
  const m = new Map();
  rows.forEach((r) => { const k = docKey(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); });
  return [...m.entries()]
    .sort(([a], [b]) => (!a ? 1 : !b ? -1 : cmp(a, b)))
    .map(([k, rs]) => ({ key: k, label: k || NO_DOC,
      rows: [...rs].sort((x, y) => cmp(x.roll_no || "", y.roll_no || "") || cmp(x.id || "", y.id || "")) }));
}

/** Opsi dropdown saringan (dari seluruh daftar yang dimuat) + jumlah roll per opsi. */
export function filterOptions(rows) {
  const count = (keyOf, labelOf) => {
    const m = new Map();
    rows.forEach((r) => {
      const k = keyOf(r);
      const cur = m.get(k) || { key: k, label: labelOf(r), count: 0 };
      cur.count += 1; m.set(k, cur);
    });
    return [...m.values()];
  };
  const last = (none) => (a, b) => (a.key === none ? 1 : b.key === none ? -1 : cmp(a.label, b.label));
  return {
    products: count((r) => r.product_id || NONE, productLabel).sort(last(NONE)),
    lots: count((r) => r.lot || NONE, (r) => r.lot || NO_LOT).sort(last(NONE)),
    sources: count((r) => docKey(r) || NONE, (r) => docKey(r) || NO_DOC).sort(last(NONE)),
  };
}

/** Tambah baris yang belum dipilih (urutan layar) di belakang pilihan; bila semua sudah dipilih → lepas baris itu saja.
 *  Urutan pilihan = urutan cetak (dialog konfirmasi memakainya apa adanya). */
export function toggleAll(selected, ids) {
  if (!ids.length) return selected;
  const set = new Set(selected);
  if (ids.every((id) => set.has(id))) {
    const drop = new Set(ids);
    return selected.filter((id) => !drop.has(id));
  }
  return [...selected, ...ids.filter((id) => !set.has(id))];
}

/** Ringkasan pilihan: "Dipilih N roll · X yd" (satuan campur → per satuan, "· X yd + Y m"). */
export function selectionSummary(selected, rows) {
  const byId = new Map(rows.map((r) => [r.id, r]));
  const units = new Map();
  selected.forEach((id) => {
    const r = byId.get(id);
    if (!r) return;
    const u = unitShort(r.unit);
    units.set(u, (units.get(u) || 0) + Number(r.length_remaining || 0));
  });
  if (!selected.length) return "Belum ada roll dipilih";
  const parts = [...units.entries()].map(([u, v]) => `${formatQty(v)}${u ? ` ${u}` : ""}`);
  return `Dipilih ${selected.length} roll${parts.length ? ` · ${parts.join(" + ")}` : ""}`;
}
