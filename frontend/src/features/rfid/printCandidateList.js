/**
 * ADAPTASI P5 (spec mode adaptasi §6.6) — daftar "Cetak & Verifikasi" (fungsi murni): cari, saring, kelompok per
 * dokumen asal, ringkasan pilihan. Disaring di klien atas daftar yang SUDAH dimuat (batas daftar tetap ditandai layar).
 * Baris = roll dari `/rfid/untagged-rolls` + `/rfid/print-candidates`. Dokumen asal = `source_key` (kunci kelompok &
 * saringan: dua dokumen berlabel sama tetap dua kelompok) dengan judul `source_label` dari server (resolver yang sama
 * dengan pratinjau/job cetak); kunci kosong → "Tanpa dokumen".
 */
import { formatQty } from "../../utils/formatters";

export const NO_DOC = "Tanpa dokumen";
export const NO_NUMBER = "Dokumen tanpa nomor";
export const NO_LOT = "Tanpa lot";
export const NONE = "__none__";   // nilai saringan untuk "Tanpa dokumen" / "Tanpa lot" ("" = semua)
export const SCREEN_SOURCE = "rfid_screen";   // asal job dari layar ini bila pilihan bukan satu dokumen

const cmp = new Intl.Collator("id", { numeric: true, sensitivity: "base" }).compare;
const docKey = (r) => r.source_key || "";

/** Satuan ringkas (sama dengan `unitShort` RollPicker, + meter → m). */
export const unitShort = (u) => (/^y(ar)?d/i.test(u || "") ? "yd" : /^kg|kilo/i.test(u || "") ? "kg"
  : /^m(eter)?$/i.test(u || "") ? "m" : (u || ""));

const productLabel = (r) => (r.product_name ? `${r.product_name}${r.sku ? ` · ${r.sku}` : ""}` : r.sku || "Tanpa produk");

/** Judul kelompok per kunci dokumen (dari SELURUH daftar yang dimuat, jadi tetap sama saat menyaring). Dua kunci yang
 *  labelnya sama (mis. dua penerimaan tanpa PO untuk produk yang sama) diberi akhiran pendek dari id dokumennya
 *  ("… · #A1B2"); bila akhiran pendek pun sama, id lengkap. → Map(kunci → judul) */
export function docTitles(rows) {
  const label = new Map();
  rows.forEach((r) => {
    const k = docKey(r);
    if (!label.has(k)) label.set(k, k ? (String(r.source_label || "").trim() || NO_NUMBER) : NO_DOC);
  });
  const byLabel = new Map();
  label.forEach((l, k) => { if (k) byLabel.set(l, [...(byLabel.get(l) || []), k]); });
  const out = new Map(label);
  byLabel.forEach((keys, l) => {
    if (keys.length < 2) return;
    const ref = (k) => k.slice(k.indexOf(":") + 1);
    const tail = (k) => ref(k).replace(/[^A-Za-z0-9]/g, "").slice(-4).toUpperCase();
    const unique = new Set(keys.map(tail)).size === keys.length;
    keys.forEach((k) => out.set(k, `${l} · #${unique ? tail(k) : ref(k)}`));
  });
  return out;
}

/** Cari satu frasa (huruf besar/kecil diabaikan) di nomor roll, kode/nama produk, kode lama yang masih tercetak di label
 *  (roll "kode berubah"), lot, atau nomor dokumen asal. */
export function matchesSearch(r, text) {
  const t = String(text || "").trim().replace(/\s+/g, " ").toLowerCase();
  if (!t) return true;
  return [r.roll_no, r.sku, r.kode_lama, r.product_name, r.lot, r.source_label]
    .some((v) => String(v || "").replace(/\s+/g, " ").toLowerCase().includes(t));
}

export const filterActive = (f) => Boolean(String(f.text || "").trim() || f.product || f.lot || f.source);

/** Saringan dokumen = kunci dokumen (`source_key`), NONE = tanpa dokumen. */
export function filterRows(rows, f) {
  return rows.filter((r) => matchesSearch(r, f.text)
    && (!f.product || r.product_id === f.product)
    && (!f.lot || (f.lot === NONE ? !r.lot : r.lot === f.lot))
    && (!f.source || (f.source === NONE ? !docKey(r) : docKey(r) === f.source)));
}

/** Kelompok per kunci dokumen: urut judul (angka alami), "Tanpa dokumen" terakhir; di dalam kelompok urut nomor roll
 *  (stabil, tidak bergantung urutan server). → [{ key, label, rows }] */
export function groupRows(rows, titles = docTitles(rows)) {
  const m = new Map();
  rows.forEach((r) => { const k = docKey(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); });
  const title = (k) => titles.get(k) || (k ? NO_NUMBER : NO_DOC);
  return [...m.entries()]
    .sort(([a], [b]) => (!a ? 1 : !b ? -1 : cmp(title(a), title(b)) || cmp(a, b)))
    .map(([k, rs]) => ({ key: k, label: title(k),
      rows: [...rs].sort((x, y) => cmp(x.roll_no || "", y.roll_no || "") || cmp(x.id || "", y.id || "")) }));
}

/** Opsi dropdown saringan (dari seluruh daftar yang dimuat) + jumlah roll per opsi. */
export function filterOptions(rows, titles = docTitles(rows)) {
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
    sources: count((r) => docKey(r) || NONE, (r) => titles.get(docKey(r)) || NO_DOC).sort(last(NONE)),
  };
}

/** Asal job dari layar ini: kunci dokumen bila SEMUA roll terpilih (termuat) berasal dari satu dokumen — job & tugas
 *  C5 lalu berlabel nomor dokumen itu; selain itu "rfid_screen". */
export function printSource(selected, rows) {
  if (!selected.length) return SCREEN_SOURCE;
  const byId = new Map(rows.map((r) => [r.id, r]));
  const keys = new Set(selected.map((id) => (byId.has(id) ? docKey(byId.get(id)) : "")));
  const [only] = [...keys];
  return keys.size === 1 && only ? only : SCREEN_SOURCE;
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
