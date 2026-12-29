import QRCode from "qrcode";
import JsBarcode from "jsbarcode";
import { VARIAN_RE } from "./polaKode";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
/** QR berisi NOMOR ROLL → HP gudang memindai label tanpa RFID (GET /rfid/lookup?code=). */
const qrFor = async (text) => { try { return await QRCode.toDataURL(String(text || ""), { margin: 0, width: 120 }); } catch (_) { return ""; } };
/** Barcode Code128 (SVG) nomor roll — untuk pemindai barcode 1D gudang tanpa RFID. */
const barcodeFor = (text) => {
  try {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    JsBarcode(svg, String(text || ""), { format: "CODE128", displayValue: false, height: 28, margin: 0, width: 1.2 });
    svg.setAttribute("class", "bc");
    return svg.outerHTML;
  } catch (_) { return ""; }
};
/** Tanggal cetak label (dd/mm/yyyy) menurut WIB — dulu zona perangkat. */
const printedToday = () => new Date().toLocaleDateString("id-ID", { timeZone: "Asia/Jakarta" });
/** → false bila peramban menahan jendela cetaknya. */
const openPrint = (html) => { const w = window.open("", "_blank", "width=420,height=360"); if (!w) return false; w.document.open(); w.document.write(html); w.document.close(); return true; };
const LABEL_CSS = `@page{size:58mm 40mm;margin:2mm}body{font-family:Arial,sans-serif;margin:0;width:54mm}section{page-break-after:always;padding-bottom:2mm;display:flex;gap:2mm}
.qr{width:22mm;height:22mm;flex:none}.txt{flex:1;min-width:0}.no{font-size:17px;font-weight:800;letter-spacing:.3px;word-break:break-all}.row{font-size:10px;margin-top:2px}.b{font-weight:700}.small{font-size:8.5px;color:#444;margin-top:3px}.bc{display:block;width:100%;height:8mm;margin-top:2px}`;

/** Label kecil 58mm untuk potongan sample: QR nomor roll anak, pelanggan, panjang, produk, SO. */
/** Contoh jenis apa dan ukurannya ("Hanger, 1 potong 0,5 yard"), sama dengan di layar potongnya. */
const jenisUkuran = (r) => r.sample_potong?.teks || `${r.length} ${r.unit}`;

export async function printSampleLabel(r) {
  const qr = await qrFor(r.child_roll_no);
  openPrint(`<!doctype html><html lang="id"><head><meta charset="utf-8"><title>Label ${esc(r.child_roll_no)}</title><style>${LABEL_CSS}</style></head>
<body><section>${qr ? `<img class="qr" src="${qr}" alt="QR ${esc(r.child_roll_no)}">` : ""}<div class="txt"><div class="no">${esc(r.child_roll_no)}</div>
<div class="row b">${esc(r.customer_name)}</div>
<div class="row">${esc(r.product_name)} · ${esc(r.sku)}</div>
<div class="row"><span class="b">${esc(jenisUkuran(r))}</span> · dari ${esc(r.cut_roll_no)}</div>
<div class="small">${esc(r.number)} · ${esc(r.sales_order_number || "")} · ${printedToday()}</div></div></section>
<script>window.onload=function(){window.print();}</script></body></html>`);
}

/** Label rak (GD-113; 58×40 mm, kertas label roll): QR dan barcode berisi KODE BIN, yang dibaca HP gudang dan alat pindai saat menaruh roll.
 *  `bins` = [{ kode, path: [zona, lemari, rak] }]. → false bila jendela cetaknya ditahan peramban. */
export async function printRackLabels(bins, { gudang = "" } = {}) {
  const rows = (bins || []).filter((b) => b && b.kode);
  const qrs = await Promise.all(rows.map((b) => qrFor(b.kode)));
  const body = rows.map((b, i) => `<section>${qrs[i] ? `<img class="qr" src="${qrs[i]}" alt="QR ${esc(b.kode)}">` : ""}<div class="txt"><div class="no" style="font-size:20px">${esc(b.kode)}</div>
<div class="row b">${esc((b.path || []).slice(1).filter(Boolean).join(" · "))}</div>
<div class="row">${esc((b.path || [])[0] || "")}</div>
<div class="small">${esc(gudang)}</div>
${barcodeFor(b.kode)}</div></section>`).join("");
  return openPrint(`<!doctype html><html lang="id"><head><meta charset="utf-8"><title>Label rak (${rows.length})</title><style>${LABEL_CSS}</style></head>
<body>${body}<script>window.onload=function(){window.print();}</script></body></html>`);
}

/** Trial 22 Okt (A2) — label SEMUA potongan satu paket potong (catalogue) dalam SATU dokumen cetak (dulu satu jendela
 *  cetak per potongan). */
export async function printSampleLabels(list) {
  const rows = (list || []).filter((r) => r && r.child_roll_no);
  if (!rows.length) return;
  const qrs = await Promise.all(rows.map((r) => qrFor(r.child_roll_no)));
  const body = rows.map((r, i) => `<section>${qrs[i] ? `<img class="qr" src="${qrs[i]}" alt="QR ${esc(r.child_roll_no)}">` : ""}<div class="txt"><div class="no">${esc(r.child_roll_no)}</div>
<div class="row b">${esc(r.customer_name)}</div>
<div class="row">${esc(r.product_name)} · ${esc(r.sku)}</div>
<div class="row"><span class="b">${esc(jenisUkuran(r))}</span> · dari ${esc(r.cut_roll_no)}</div>
<div class="small">${esc(r.sales_order_number || "")} · ${printedToday()}</div></div></section>`).join("");
  openPrint(`<!doctype html><html lang="id"><head><meta charset="utf-8"><title>Label potongan (${rows.length})</title><style>${LABEL_CSS}</style></head>
<body>${body}<script>window.onload=function(){window.print();}</script></body></html>`);
}

/** KODE Task 7 (P-12) — grade yang DITULIS terpisah di label ("" = tidak ditulis), cermin
 *  `rfid_label_template.grade_tertulis`: grade A tidak pernah ditulis; kode yang membawa grade roll (`grade_kode` dari
 *  server, atau akhiran kode format baru di `sku`) → tidak ditulis (terbaca dari kode); selain itu grade non-A ditulis. */
export function gradeTertulis({ grade, sku, grade_kode: gradeKode } = {}) {
  const g = String(grade || "").trim().toUpperCase();
  if (!g || g === "A") return "";
  let kode = "";
  if (gradeKode !== undefined && gradeKode !== null) kode = String(gradeKode).trim().toUpperCase();
  else {
    const m = VARIAN_RE.exec(String(sku || "").trim().toUpperCase());
    kode = m && m[1] ? (m[2] || "A") : "";
  }
  return kode === g ? "" : g;
}

/** BSK-T9 — kata benda label: "Karung" bila `bentuk === "karung"` (BS kiloan), selain itu "Roll". */
export const kataBentuk = (r) => (r && r.bentuk === "karung" ? "Karung" : "Roll");

/** Label yang ditempel di kain tidak pernah memuat kode sistem: nama yang tidak ada disebut, gudang yang tidak ada namanya dilewati. */
const TANPA_NAMA = "Barang tanpa nama";

/** Berat karung (kg) berformat id-ID: koma desimal, tanpa ",0" di belakang (25,5 · 12). */
const beratKg = (v) => new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 }).format(Number(v) || 0);
/** Halaman label KARUNG BS kiloan: `Karung {nomor} · {berat} kg · {produk}` (spec §13); tanpa Grade/Lot (tak bermakna). */
function halamanKarung(task, r, qr, opts) {
  const nama = task.product_name || r.product_name || TANPA_NAMA;
  return `<section>${qr ? `<img class="qr" src="${qr}" alt="QR ${esc(r.roll_no)}">` : ""}<div class="txt"><div class="no">${esc(r.roll_no)}</div>
<div class="row b">${esc(kataBentuk(r))} ${esc(r.roll_no)} · ${beratKg(r.length)} kg · ${esc(nama)}</div>
${r.note ? `<div class="small b">${esc(r.note)}</div>` : ""}
<div class="small">${esc([task.po_number, task.warehouse_name, printedToday()].filter(Boolean).join(" · "))}</div>
${opts.barcode ? barcodeFor(r.roll_no) : ""}</div></section>`;
}

/** Label roll (58×40 mm per roll): QR nomor roll, produk, kode produk (bila diketahui), panjang, grade, lot. Dipakai
 *  inbound & cetak ulang. KODE Task 7 (P-12) — grade lewat akhiran kode: "Grade …" hanya bila kodenya tidak membawa
 *  grade roll (`gradeTertulis`); grade A tidak pernah ditulis.
 *  `opts.barcode` → tambah barcode Code128 nomor roll; `r.note` → baris keterangan (mis. asal potong). */
export async function printInboundRollLabels(task, rolls, opts = {}) {
  const qrs = await Promise.all((rolls || []).map((r) => qrFor(r.roll_no)));
  const halaman = (r, i) => {
    const sku = r.sku || task.sku || "";
    const g = gradeTertulis({ grade: r.grade, sku, grade_kode: r.grade_kode });
    return `<section>${qrs[i] ? `<img class="qr" src="${qrs[i]}" alt="QR ${esc(r.roll_no)}">` : ""}<div class="txt"><div class="no">${esc(r.roll_no)}</div>
<div class="row b">${esc(task.product_name || TANPA_NAMA)}</div>
${sku ? `<div class="small b">${esc(sku)}</div>` : ""}
<div class="row"><span class="b">${esc(r.length)} ${esc(r.unit || task.unit || "")}</span>${g ? ` · Grade ${esc(g)}` : ""}</div>
<div class="row">Lot ${esc(r.lot || "-")}${r.dye_lot ? ` · Dye ${esc(r.dye_lot)}` : ""}</div>
${r.supplier_lot && r.supplier_lot !== r.lot ? `<div class="small">Lot supplier ${esc(r.supplier_lot)}</div>` : ""}
${r.supplier_dn_number ? `<div class="small">SJ sup. ${esc(r.supplier_dn_number)}</div>` : ""}
${r.supplier_sku || r.supplier_item_name ? `<div class="small">Versi supplier: ${esc([r.supplier_sku, r.supplier_item_name, r.supplier_color].filter(Boolean).join(" · "))}</div>` : ""}
${r.supplier_roll_no || r.rfid_epc ? `<div class="small">${r.supplier_roll_no ? `Roll sup ${esc(r.supplier_roll_no)}` : ""}${r.rfid_epc ? ` · EPC ${esc(r.rfid_epc)}` : ""}</div>` : ""}
${r.note ? `<div class="small b">${esc(r.note)}</div>` : ""}
<div class="small">${esc([task.po_number, task.warehouse_name, printedToday()].filter(Boolean).join(" · "))}</div>
${opts.barcode ? barcodeFor(r.roll_no) : ""}</div></section>`;
  };
  const pages = (rolls || []).map((r, i) => (r.bentuk === "karung" ? halamanKarung(task, r, qrs[i], opts) : halaman(r, i))).join("");
  openPrint(`<!doctype html><html lang="id"><head><meta charset="utf-8"><title>Label roll</title><style>${LABEL_CSS}</style></head>
<body>${pages}<script>window.onload=function(){window.print();}</script></body></html>`);
}

export async function printRollLabelsBulk(rolls, ctx = {}) {
  const groups = new Map();
  (rolls || []).forEach((r) => { const k = r.product_name || TANPA_NAMA; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); });
  for (const [name, rs] of groups) await printInboundRollLabels({ product_name: name, po_number: ctx.po_number, warehouse_name: rs[0]?.warehouse_name || ctx.warehouse_name }, rs);
}

/** Label roll anak hasil potong (QR + barcode Code128 = nomor roll) — ditempel lalu dipindai di
 *  "Verifikasi Label" (gudang tanpa RFID). Memakai tata letak label roll yang sama. */
export function printCutChildLabels(kids) {
  const list = (kids || []).map((k) => ({
    roll_no: k.roll_no, length: k.length_remaining, unit: k.unit, grade: k.grade, lot: k.lot, dye_lot: k.dye_lot,
    sku: k.sku, grade_kode: k.grade_kode,
    product_name: k.product_name || TANPA_NAMA,
    note: `Potong dari ${k.parent_roll_no || "-"}${k.ref_number ? ` · ${k.ref_number}` : ""}`,
  }));
  const groups = new Map();
  list.forEach((r) => { if (!groups.has(r.product_name)) groups.set(r.product_name, []); groups.get(r.product_name).push(r); });
  return Promise.all([...groups].map(([name, rs]) => printInboundRollLabels(
    { product_name: name, warehouse_name: kids[0]?.warehouse_name }, rs, { barcode: true })));
}

/** Cetak ulang label QR satu roll (label rusak/hilang) dari dokumen roll apa adanya. */
export function reprintRollLabel(roll, productName) {
  return printInboundRollLabels(
    { product_name: productName || roll.product_name || TANPA_NAMA, unit: roll.unit, warehouse_name: roll.warehouse_name },
    [{ roll_no: roll.roll_no, length: roll.length_remaining ?? roll.length, unit: roll.unit, grade: roll.grade, lot: roll.lot, supplier_lot: roll.supplier_lot, supplier_dn_number: roll.supplier_dn_number, dye_lot: roll.dye_lot,
       supplier_roll_no: roll.supplier_roll_no, supplier_sku: roll.supplier_sku, supplier_item_name: roll.supplier_item_name,
       supplier_color: roll.supplier_color, rfid_epc: roll.rfid_epc, sku: roll.sku, grade_kode: roll.grade_kode }]);
}
