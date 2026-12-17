// Deck FLOW KRUSIAL Pelatihan Sales — alur inti + layar kunci. Gaya sama dengan deck Flow Krusial Keuangan
// (docs/pelatihan/2026-11-18_keuangan/src/ppt/buat_ppt_krusial.js); isi: src/krusial.json + src/skenario/S*.json lewat
// src/ppt/data.json (siapkan_data.py) dan diagram src/ppt/alur/*.png (render_alur.js).
//   python docs/pelatihan/2026-12-17_sales/src/ppt/siapkan_data.py && node docs/pelatihan/2026-12-17_sales/src/ppt/render_alur.js \
//     && PPTX_SKILL=<folder skill pptx> node docs/pelatihan/2026-12-17_sales/src/ppt/buat_ppt_krusial.js
const path = require("path");
const fs = require("fs");
const pptxgen = require("pptxgenjs");

const HERE = __dirname;
const ROOT = path.resolve(HERE, "..", "..");
const OUT = path.join(ROOT, "Presentasi_Flow_Krusial_Sales.pptx");
const D = JSON.parse(fs.readFileSync(path.join(HERE, "data.json"), "utf8"));
const K = D.krusial;
const SKILL = process.env.PPTX_SKILL || "";

// Keluarga warna sama dengan deck Keuangan; warna pembeda deck Sales = biru tua (warna peran Sales di diagram).
const THEME = {
  name: "KN Pelatihan Sales", headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: { dk1: "0F172A", lt1: "FFFFFF", dk2: "334155", lt2: "F1F5F9", accent1: "1D4ED8", accent2: "7C3AED",
    accent3: "B45309", accent4: "0F766E", accent5: "DC2626", accent6: "15803D", hlink: "1D4ED8", folHlink: "7C3AED" },
};
const HEX = { utama: "1D4ED8", utamaSoft: "EFF6FF", navy: "0F172A", slate: "334155", muted: "64748B", line: "E2E8F0",
  soft: "F8FAFC", amber: "B45309", amberSoft: "FFFBEB", green: "15803D", greenSoft: "F0FDF4", red: "DC2626",
  violet: "7C3AED", violetSoft: "F5F3FF" };
const ROLE = { finance: "0F766E", manajer: "7C3AED", manager: "7C3AED", sales: "2563EB", "admin sales": "0369A1",
  gudang: "B45309", admin: "334155", sistem: "475569", sopir: "9A3412", logistik: "9A3412", pelanggan: "0E7490" };
const roleColor = (r) => {
  const k = String(r || "").toLowerCase();
  const hit = Object.keys(ROLE).sort((a, b) => b.length - a.length).find((x) => k.startsWith(x));
  return hit ? ROLE[hit] : "334155";
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";            // 13.333" × 7.5"
pres.title = "Flow Krusial Sales — ERP Kain Nusantara";
pres.author = "Tim ERP Kain Nusantara";
pres.company = "Kain Nusantara";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };

// ── Tata letak (layout) ────────────────────────────────────────────────────────────────────────────────────────────
const FOOT = [
  { text: { text: "Pelatihan Sales · ERP Kain Nusantara · " + D.doc_id,
    options: { x: 0.6, y: 7.02, w: 8, h: 0.3, fontSize: 10, color: HEX.muted, margin: 0 } } },
];
pres.defineSlideMaster({
  title: "JUDUL", background: { color: HEX.navy },
  objects: [{ placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.0, w: 11.7, h: 1.7, fontSize: 44, bold: true,
    color: "FFFFFF", fontFace: THEME.headFontFace, valign: "bottom", align: "left", margin: 0 }, text: "" } },
  { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.95, w: 11.2, h: 1.6, fontSize: 18, color: "CBD5E1",
    valign: "top", align: "left", margin: 0 }, text: "" } }],
});
pres.defineSlideMaster({
  title: "SEKSI", background: { color: HEX.utama },
  objects: [{ placeholder: { options: { name: "title", type: "title", x: 0.8, y: 0.9, w: 11.7, h: 1.5, fontSize: 36, bold: true,
    color: "FFFFFF", fontFace: THEME.headFontFace, valign: "bottom", align: "left", margin: 0 }, text: "" } },
  { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 2.7, w: 11.7, h: 3.6, fontSize: 18, color: "FFFFFF",
    valign: "top", align: "left", margin: 0 }, text: "" } }],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: "DBEAFE" },
});
pres.defineSlideMaster({
  title: "ISI", background: { color: "FFFFFF" },
  objects: [...FOOT, { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.75, fontSize: 30,
    bold: true, color: HEX.navy, fontFace: THEME.headFontFace, valign: "middle", align: "left", margin: 0 }, text: "" } }],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: HEX.muted },
});
pres.defineSlideMaster({
  title: "LANGKAH", background: { color: "FFFFFF" },
  objects: [...FOOT,
    { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.28, w: 12.1, h: 0.32, fontSize: 12, bold: true,
      color: HEX.utama, margin: 0, valign: "middle" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.62, w: 12.1, h: 0.62, fontSize: 26, bold: true,
      color: HEX.navy, fontFace: THEME.headFontFace, valign: "middle", align: "left", margin: 0 }, text: "" } }],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: HEX.muted },
});

// ── Pembantu ───────────────────────────────────────────────────────────────────────────────────────────────────────
const img = (rel) => path.join(ROOT, rel);
const pngSize = (file) => { const b = fs.readFileSync(file); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };
const potong = (s, n) => {
  s = String(s || "").trim();
  if (s.length <= n) return s;
  const cut = s.slice(0, n);
  const titik = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("; "));
  return (titik > n * 0.55 ? cut.slice(0, titik + 1) : cut.slice(0, cut.lastIndexOf(" "))) + " …";
};
function fit(wh, box) {
  const [iw, ih] = wh || [1366, 900];
  const s = Math.min(box.w / iw, box.h / ih);
  const w = iw * s, h = ih * s;
  return { x: box.x + (box.w - w) / 2, y: box.y + (box.h - h) / 2, w, h };
}
function gambar(slide, rel, wh, box, name) {
  const g = fit(wh, box);
  slide.addShape(pres.shapes.RECTANGLE, { x: g.x - 0.04, y: g.y - 0.04, w: g.w + 0.08, h: g.h + 0.08, fill: { color: HEX.line },
    line: { color: HEX.line, width: 0.5 }, shadow: { type: "outer", color: "94A3B8", opacity: 0.35, blur: 6, offset: 2, angle: 90 },
    objectName: `${name}-bingkai` });
  slide.addImage({ path: img(rel), ...g, altText: name, objectName: name });
  return g;
}
function lencana(slide, text, x, y, color, name) {
  const w = Math.min(3.5, 0.32 + String(text).length * 0.095);
  slide.addText(text, { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x, y, w, h: 0.32, fill: { color },
    color: "FFFFFF", fontSize: 12, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: name });
  return w;
}
function label(slide, text, x, y, w, color, name) {
  slide.addText(text.toUpperCase(), { x, y, w, h: 0.26, fontSize: 10.5, bold: true, color, charSpacing: 1, margin: 0,
    isTextBox: true, objectName: name });
}
function kartuTeks(slide, { x, y, w, h, judul, isi, fill, color, name, size = 14 }) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, fill: { color: fill }, line: { color: fill },
    objectName: `${name}-latar` });
  label(slide, judul, x + 0.25, y + 0.2, w - 0.5, color, `${name}-judul`);
  const runs = Array.isArray(isi) ? isi.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < isi.length - 1,
    paraSpaceAfter: 6 } })) : [{ text: isi }];
  slide.addText(runs, { x: x + 0.25, y: y + 0.52, w: w - 0.5, h: h - 0.7, fontSize: size, color: HEX.navy, valign: "top",
    margin: 0, isTextBox: true, objectName: `${name}-isi`, fit: "shrink" });
}
const head = (t) => ({ text: t, options: { bold: true, color: "FFFFFF", fill: { color: HEX.navy } } });
const TBL = { fontFace: THEME.bodyFontFace, border: { type: "solid", pt: 0.5, color: HEX.line }, valign: "middle" };

// ══ FLOW KRUSIAL SALES ═══════════════════════════════════════════════════════════════════════════════════════════════
const SK = Object.fromEntries(D.skenario.map((x) => [x.kode, x]));
const ALUR = (K.alur && K.alur.length ? K.alur.map((a) => ({ ...SK[a.kode], judul: a.judul || (SK[a.kode] || {}).judul,
  pilih: a.langkah })) : D.skenario).filter((a) => a && a.kode);
const layarAlur = (a) => (a.langkah || []).filter((L) => L.img && (!a.pilih || a.pilih.includes(L.no)));
let s;

function slideLangkah(a, nomor, L, ke, dari) {
  const sec = `${nomor} · ${potong(a.judul, 40)}`;
  s = pres.addSlide({ masterName: "LANGKAH", sectionTitle: sec });
  s.addText(`${nomor}. ${potong(a.judul, 56)} · layar ${ke} dari ${dari}`, { placeholder: "kicker" });
  s.addText(potong(L.judul, 70), { placeholder: "title" });
  if (L.img) gambar(s, L.img, L.wh, { x: 0.6, y: 1.45, w: 8.35, h: 5.35 }, `K${nomor}-${a.kode}-L${L.no}-gambar`);
  const px = L.img ? 9.25 : 0.6, pw = L.img ? 3.5 : 12.1;
  lencana(s, L.peran || "Sales", px, 1.45, roleColor(L.peran), `K${nomor}-${a.kode}-L${L.no}-peran`);
  s.addText(L.menu || "", { x: px, y: 1.88, w: pw, h: 0.5, fontSize: 11, color: HEX.muted, margin: 0, isTextBox: true, valign: "top",
    objectName: `K${nomor}-${a.kode}-L${L.no}-menu`, fit: "shrink" });
  const blok = [{ text: "LAKUKAN", options: { bold: true, fontSize: 10.5, color: HEX.utama, charSpacing: 1, breakLine: true } },
    { text: potong(L.aksi, 210), options: { breakLine: true, paraSpaceAfter: 9, color: HEX.navy } }];
  if (L.isi) blok.push({ text: "ISI", options: { bold: true, fontSize: 10.5, color: HEX.utama, charSpacing: 1, breakLine: true } },
    { text: potong(L.isi, 130), options: { breakLine: true, paraSpaceAfter: 9, color: HEX.navy } });
  blok.push({ text: "YANG HARUS TERLIHAT", options: { bold: true, fontSize: 10.5, color: HEX.green, charSpacing: 1, breakLine: true } },
    { text: potong(L.hasil, L.isi ? 230 : 300), options: { color: HEX.navy } });
  s.addText(blok, { x: px, y: 2.45, w: pw, h: 4.35, fontSize: 14, valign: "top", margin: 0, isTextBox: true,
    objectName: `K${nomor}-${a.kode}-L${L.no}-teks`, fit: "shrink" });
  s.addNotes(`${a.kode} ${a.judul} — langkah ${L.no} · ${L.peran}\nDI MANA: ${L.menu}\nLAKUKAN: ${L.aksi}` + (L.isi ? `\nISI: ${L.isi}` : "")
    + `\nYANG HARUS TERLIHAT: ${L.hasil}`);
}

// ── Pembuka ─────────────────────────────────────────────────────────────────────────────────────────────────────────
const SECP = "Pembuka";
pres.addSection({ title: SECP });
s = pres.addSlide({ masterName: "JUDUL", sectionTitle: SECP });
s.addText(K.judul, { placeholder: "title" });
s.addText(`${D.tanggal} · ${K.subjudul}`, { placeholder: "body" });
const nLayar = ALUR.reduce((n, a) => n + layarAlur(a).length, 0);
const lulus = ALUR.reduce((n, a) => n + a.uji.lulus, 0), total = ALUR.reduce((n, a) => n + a.uji.langkah, 0);
[[String(ALUR.length), "alur krusial"], [String(nLayar), "layar kunci"], [`${lulus}/${total}`, "langkah lulus uji di layar"]]
  .forEach(([v, l], i) => {
    const x = 0.8 + i * 3.6;
    s.addText(v, { x, y: 5.55, w: 3.3, h: 0.8, fontSize: 40, bold: true, color: "93C5FD", fontFace: THEME.headFontFace, margin: 0,
      isTextBox: true, objectName: `kj-angka-${i}` });
    s.addText(l, { x, y: 6.35, w: 3.3, h: 0.4, fontSize: 14, color: "CBD5E1", margin: 0, isTextBox: true, objectName: `kj-label-${i}` });
  });
s.addNotes("Versi singkat untuk kelas Sales & Admin Sales: hanya alur yang paling sering dikerjakan. Setiap layar di deck ini " +
  `diambil dari aplikasi versi terbaru (${K.dasar_kode}) dengan menjalankan alurnya di layar memakai akun peran.`);

s = pres.addSlide({ masterName: "ISI", sectionTitle: SECP });
s.addText("Alur yang dibahas", { placeholder: "title" });
const langkahY = Math.min(0.8, 5.55 / Math.max(1, ALUR.length));
ALUR.forEach((a, i) => {
  const y = 1.3 + i * langkahY;
  s.addText(String(i + 1), { shape: pres.shapes.OVAL, x: 0.6, y: y + (langkahY - 0.55) / 2, w: 0.55, h: 0.55, fill: { color: HEX.utama },
    color: "FFFFFF", fontSize: 18, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `kj-agenda-${i}-no` });
  s.addText([{ text: a.judul, options: { bold: true, fontSize: 17, color: HEX.navy, breakLine: true, fontFace: THEME.headFontFace } },
    { text: a.pengantar, options: { fontSize: 12, color: HEX.slate } }], { x: 1.4, y, w: 11.3, h: langkahY - 0.06, valign: "middle",
    margin: 0, isTextBox: true, objectName: `kj-agenda-${i}-teks`, fit: "shrink" });
});

s = pres.addSlide({ masterName: "ISI", sectionTitle: SECP });
s.addText("Wewenang = izin, bukan nama peran", { placeholder: "title" });
kartuTeks(s, { x: 0.6, y: 1.35, w: 4.4, h: 5.4, judul: "Peran bisa kustom", fill: HEX.amberSoft, color: HEX.amber, name: "kj-akses",
  isi: [K.catatan_akses], size: 13 });
s.addTable([[head("Aksi di alur krusial"), head("Izin yang dibutuhkan (Modul › aksi)")]].concat(K.izin.map(([a, z]) => [
  { text: a, options: { bold: true, color: HEX.navy } }, { text: z, options: { color: HEX.navy } }])),
{ ...TBL, x: 5.25, y: 1.35, w: 7.45, colW: [3.05, 4.4], fontSize: 10.5, margin: [0.025, 0.08, 0.025, 0.08] });

if ((K.perubahan || []).length) {
  s = pres.addSlide({ masterName: "ISI", sectionTitle: SECP });
  s.addText("Yang baru di aplikasi (Desember 2026)", { placeholder: "title" });
  const items = K.perubahan, kol = 2, kw = 5.95, kh = Math.min(1.25, 5.4 / Math.ceil(items.length / kol) - 0.15);
  items.forEach(([j, t], i) => {
    const x = 0.6 + (i % kol) * (kw + 0.2), y = 1.35 + Math.floor(i / kol) * (kh + 0.15);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: kw, h: kh, rectRadius: 0.1, fill: { color: i === items.length - 1 && items.length % 2
      ? HEX.soft : HEX.utamaSoft }, line: { color: HEX.line, width: 0.5 }, objectName: `kj-baru-${i}-latar` });
    s.addText([{ text: j, options: { bold: true, color: HEX.utama, breakLine: true, fontSize: 14 } },
      { text: t, options: { color: HEX.navy, fontSize: 12 } }], { x: x + 0.2, y: y + 0.08, w: kw - 0.4, h: kh - 0.16, valign: "middle",
      margin: 0, isTextBox: true, objectName: `kj-baru-${i}-teks`, fit: "shrink" });
  });
}

const peta = path.join(HERE, "alur", "peta_penjualan.png");
if (fs.existsSync(peta)) {
  s = pres.addSlide({ masterName: "ISI", sectionTitle: SECP });
  s.addText("Alur penjualan — di mana tiap alur terjadi", { placeholder: "title" });
  gambar(s, path.relative(ROOT, peta), pngSize(peta), { x: 0.6, y: 1.35, w: 12.1, h: 4.45 }, "kj-peta");
  s.addText("Kotak bernomor = urutan kerja dari toko sampai uang masuk; batal, tutup sisa, dan retur bisa terjadi kapan saja. Buku (jurnal) hanya berubah saat barang keluar dengan Surat Jalan dan saat uang " +
    "masuk dicatat — pesanan, izin kredit, harga khusus, dan pelepasan ke gudang tidak membuat jurnal.", { x: 0.6, y: 6.0, w: 12.1,
    h: 0.8, fontSize: 14, color: HEX.slate, margin: 0, isTextBox: true, objectName: "kj-peta-teks" });
}

if ((D.nav || []).length) {
  const n = D.nav[0];
  s = pres.addSlide({ masterName: "ISI", sectionTitle: SECP });
  s.addText("Cara menuju layar", { placeholder: "title" });
  gambar(s, n.img, n.wh, { x: 0.6, y: 1.35, w: 8.0, h: 5.4 }, "kj-nav");
  (n.keterangan || []).slice(0, 4).forEach(([no, j, t], i) => {
    const y = 1.45 + i * 1.32;
    s.addText(no, { shape: pres.shapes.OVAL, x: 8.95, y, w: 0.55, h: 0.55, fill: { color: i < 3 ? HEX.red : HEX.slate }, color: "FFFFFF",
      fontSize: 16, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `kj-nav-${i}-no` });
    s.addText([{ text: j, options: { bold: true, breakLine: true, color: HEX.navy } }, { text: t, options: { color: HEX.slate } }],
      { x: 9.7, y: y - 0.05, w: 3.05, h: 1.1, fontSize: 14, valign: "top", margin: 0, isTextBox: true, objectName: `kj-nav-${i}-teks` });
  });
}

// ── Alur ────────────────────────────────────────────────────────────────────────────────────────────────────────────
ALUR.forEach((a, i) => {
  const nomor = i + 1, sec = `${nomor} · ${potong(a.judul, 40)}`;
  pres.addSection({ title: sec });
  s = pres.addSlide({ masterName: "SEKSI", sectionTitle: sec });
  s.addText(`${nomor}. ${a.judul}`, { placeholder: "title" });
  s.addText([{ text: a.pengantar, options: { breakLine: true, paraSpaceAfter: 12 } },
    { text: a.peran, options: { fontSize: 14, color: "DBEAFE" } }], { placeholder: "body" });
  if ((a.konsep || []).length) {
    s = pres.addSlide({ masterName: "LANGKAH", sectionTitle: sec });
    s.addText(`${nomor}. ${a.judul}`, { placeholder: "kicker" });
    s.addText("Konsep inti", { placeholder: "title" });
    const k = a.konsep.slice(0, 5);
    s.addText(k.map((t, j) => ({ text: potong(t, 240), options: { bullet: { type: "number" }, breakLine: j < k.length - 1, paraSpaceAfter: 10,
      color: HEX.navy } })), { x: 0.6, y: 1.5, w: 12.1, h: 5.3, fontSize: k.length > 4 ? 16 : 18, valign: "top", margin: 0, isTextBox: true,
      objectName: `kj-${nomor}-konsep`, fit: "shrink" });
  }
  const alurPng = path.join(HERE, "alur", `${a.kode}.png`);
  if (fs.existsSync(alurPng)) {
    s = pres.addSlide({ masterName: "LANGKAH", sectionTitle: sec });
    s.addText(`${nomor}. ${a.judul}`, { placeholder: "kicker" });
    s.addText("Alur & siapa mengerjakan", { placeholder: "title" });
    gambar(s, path.relative(ROOT, alurPng), pngSize(alurPng), { x: 0.6, y: 1.45, w: 12.1, h: 4.6 }, `kj-${nomor}-alur`);
    s.addText(a.alur.map((x, j) => `${j + 1}. ${x.peran} — ${x.label}`).join("   ·   "), { x: 0.6, y: 6.15, w: 12.1, h: 0.65,
      fontSize: 12, color: HEX.slate, margin: 0, isTextBox: true, valign: "top", objectName: `kj-${nomor}-alur-teks`, fit: "shrink" });
  }
  const dt = a.dokumen_per_tahap || [];
  if (dt.length) {
    s = pres.addSlide({ masterName: "LANGKAH", sectionTitle: sec });
    s.addText(`${nomor}. ${a.judul}`, { placeholder: "kicker" });
    s.addText("Dokumen & titik kontrol", { placeholder: "title" });
    s.addTable([[head("Tahap"), head("Dokumen yang lahir"), head("Buku (jurnal)")]].concat(dt.slice(0, 8).map((r) => [
      { text: r.tahap, options: { bold: true, color: HEX.navy } }, { text: r.dokumen, options: { color: HEX.slate } },
      { text: r.buku, options: { color: /^tidak/i.test(r.buku) ? HEX.muted : HEX.utama } }])),
    { ...TBL, x: 0.6, y: 1.45, w: 8.3, colW: [2.4, 2.6, 3.3], fontSize: dt.length > 6 ? 10.5 : 12, margin: [0.04, 0.07, 0.04, 0.07] });
    kartuTeks(s, { x: 9.1, y: 1.45, w: 3.6, h: 5.35, judul: "Titik kontrol", fill: HEX.amberSoft, color: HEX.amber,
      name: `kj-${nomor}-kontrol`, isi: (a.titik_kontrol || []).slice(0, 6).map((x) => potong(x, 140)), size: 12 });
  }
  if ((a.kesalahan_umum || []).length) {
    s = pres.addSlide({ masterName: "LANGKAH", sectionTitle: sec });
    s.addText(`${nomor}. ${a.judul}`, { placeholder: "kicker" });
    s.addText("Kesalahan yang sering terjadi", { placeholder: "title" });
    a.kesalahan_umum.slice(0, 4).forEach((t, j) => {
      const y = 1.45 + j * 1.33;
      s.addText("!", { shape: pres.shapes.OVAL, x: 0.6, y: y + 0.12, w: 0.55, h: 0.55, fill: { color: HEX.amber }, color: "FFFFFF",
        fontSize: 20, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `kj-${nomor}-salah-${j}-ikon` });
      s.addText(potong(t, 260), { x: 1.4, y, w: 11.3, h: 1.2, fontSize: 15, color: HEX.navy, valign: "middle", margin: 0,
        isTextBox: true, objectName: `kj-${nomor}-salah-${j}`, fit: "shrink" });
    });
  }
  const ls = layarAlur(a);
  ls.forEach((L, j) => slideLangkah(a, nomor, L, j + 1, ls.length));
});

// ── Penutup ─────────────────────────────────────────────────────────────────────────────────────────────────────────
pres.addSection({ title: "Penutup" });
s = pres.addSlide({ masterName: "ISI", sectionTitle: "Penutup" });
s.addText("Rutinitas harian Sales & Admin Sales", { placeholder: "title" });
s.addTable([[head("Kapan"), head("Lakukan")]].concat(K.rutinitas.map(([w, t]) => [
  { text: w, options: { bold: true, color: HEX.utama } }, { text: t, options: { color: HEX.navy } }])),
{ ...TBL, x: 0.6, y: 1.35, w: 12.1, colW: [2.4, 9.7], fontSize: 13, margin: [0.07, 0.1, 0.07, 0.1] });
s = pres.addSlide({ masterName: "JUDUL", sectionTitle: "Penutup" });
s.addText("Tanya jawab", { placeholder: "title" });
s.addText("Setiap layar di deck ini sudah dijalankan di aplikasi versi terbaru dengan akun peran. Temuan di kelas: catat nomor " +
  "pesanan + tangkapan layar, serahkan ke pelatih.", { placeholder: "body" });

(async () => {
  await pres.writeFile({ fileName: OUT });
  if (SKILL) {
    const { applyTheme } = require(path.join(SKILL, "scripts", "apply_theme.js"));
    await applyTheme(OUT, THEME);
  }
  console.log("PPTX:", OUT);
})();
