#!/usr/bin/env node
/**
 * ukur_keadaan.js — ukuran nyata INV-UI-19 di peramban: tampilan yang sama harus tetap rapi saat datanya KOSONG, CONTOH, dan BANYAK,
 * pada tiga ukuran layar, termasuk yang baru muncul sesudah diklik (kalender, pemilih, menu, jendela).
 *
 *   ALAMAT=http://127.0.0.1:3000 SANDI=… node scripts/ui/ukur_keadaan.js --keadaan kosong|contoh|banyak
 *        [--ukuran 1905x905,1534x726,1366x768] [--bagian 1/4] [--layar a,b] [--tanpa-bukaan] [--tanpa-tab] [--foto dir] [--keluar hasil.jsonl] [--lembar 3]
 *
 * Datanya disiapkan `scripts/ui/data_keadaan.js`. Tidak ada yang disimpan: semua permintaan selain baca ditolak sebelum sampai ke server.
 * Keluar 1 bila ada yang merah. Yang diukur (tiap butir "benar dari berapa"):
 *   bentuk kosong      satu bentuk: ikon di ubin, kalimat di tengah, di dalam kartu, tidak ditimpa garis baris, dan tidak memenuhi layar
 *   aturan tab         pindah isi halaman di bilah putih paling atas; tab kedua menempel di kepala kartunya; paling banyak dua tingkat, tujuh tab
 *   di dalam kartu     tidak ada tulisan atau tombol yang melayang di latar halaman; hanya tab, pita keterangan, dan kartu
 *   daftar berbatas    tidak ada daftar lebih dari 25 baris (papan: 10 kartu) dan 1,5 layar tanpa halaman atau gulir sendiri
 *   judul sekali       judul tidak diulang jejak menu
 *   tab ditunjuk       tab yang ditunjuk kursor tidak sewarna dengan tab yang aktif
 *   baris bertanda     baris yang bisa ditekan terlihat bisa ditekan (nama biru, panah, atau tombol)
 *   nol tidak merah    jumlah 0 tidak berwarna merah
 *   koma desimal       angka pecahan memakai koma
 *   tidak terpotong    isian dan tombol utama utuh di dalam kotaknya; halaman tidak melebar ke samping
 *   kontras            tulisan ≥ 4,5:1 (huruf besar ≥ 3:1), juga di dalam semua yang dibuka
 *   kalender lurus     nama hari tepat di atas angkanya; hari ini biru
 */
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path");
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i < 0 ? d : !process.argv[i + 1] || process.argv[i + 1].startsWith("--") ? true : process.argv[i + 1]; };
const ALAMAT = (process.env.ALAMAT || "http://127.0.0.1:3000").replace(/\/$/, ""), AKUN = arg("akun", "admin"), PT = process.env.PT || "";
const KEADAAN = arg("keadaan", "contoh"), FOTO = arg("foto", ""), KELUAR = arg("keluar", "");
const BUKAAN = !arg("tanpa-bukaan", false), TAB = !arg("tanpa-tab", false);
const UKURAN = String(arg("ukuran", "1905x905,1534x726,1366x768")).split(",").map((u) => u.split("x").map(Number));
const [bag, dari] = String(arg("bagian", "1/1")).split("/").map(Number);
const router = fs.readFileSync(path.join(__dirname, "../../frontend/src/AppViewRouter.jsx"), "utf8");
const SEMUA = arg("layar", "") ? String(arg("layar", "")).split(",")
  : [...new Set([...JSON.parse(fs.readFileSync(path.join(__dirname, "layar.json"), "utf8")), ...[...router.matchAll(/[vV]iew === "([\w-]+)"/g)].map((m) => m[1])])].sort();
const layar = SEMUA.filter((_, i) => i % dari === bag - 1);
const tidur = (ms) => new Promise((r) => setTimeout(r, ms));
// Daftar yang memang dibaca utuh dari atas ke bawah (laporan, susunan bertingkat, aturan): tidak dibagi halaman.
const UTUH = "financial-statements,chart-of-accounts,general-ledger,hr-org-units,permission-matrix,approval-rules,rnd-divisions,incentive-rates,incentive-scheme,incentive-schemes".split(",");

/** Dijalankan di halaman. `opsi.kontrasSaja` = hanya kontras dan kalender (untuk yang baru dibuka). */
function ukur(opsi) {
  const gaya = (e) => getComputedStyle(e), kotak = (e) => e.getBoundingClientRect(), teks = (e) => (e.innerText || "").replace(/\s+/g, " ").trim();
  const angka = (c) => { const m = (c.match(/[\d.]+/g) || [0, 0, 0, 0]).map(Number); return m.length > 3 ? m : [...m.slice(0, 3), 1]; };
  const token = (n) => { const d = document.createElement("i"); d.style.color = `var(${n})`; document.body.appendChild(d); const c = gaya(d).color; d.remove(); return angka(c); };
  const dekat = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) < 40;
  const bening = (c) => angka(c)[3] < 0.05;
  const tampak = (e) => {
    const r = kotak(e); if (r.width < 3 || r.height < 3) return false;
    for (let x = e, i = 0; x && i < 6; x = x.parentElement, i += 1) {
      const g = gaya(x); if (g.visibility === "hidden" || g.display === "none" || +g.opacity < 0.05) return false;
      if (/^rect\(0/.test(g.clip) || /inset\(50/.test(g.clipPath) || (kotak(x).width <= 2 && g.overflow === "hidden")) return false;
    }
    return true;
  };
  const nama = (e) => e.closest("[data-testid]")?.dataset.testid || (e.className?.baseVal ?? e.className ?? "").toString().slice(0, 40);
  const h = { cek: {}, beda: [] };
  const catat = (jenis, ok, ket) => { const c = (h.cek[jenis] ||= [0, 0]); c[1] += 1; if (ok) c[0] += 1; else h.beda.push(`${jenis}: ${ket}`); };
  const PAGE = token("--kn-page"), BIRU = token("--kn-action"), MERAH = token("--kn-danger-text");
  const akar = document.querySelector("#main-content") || document.querySelector("main, .m-shell") || document.body;
  // latar terdekatnya = latar halaman (tidak ada kartu, pita, atau bilah di antaranya)
  const dasar = (e) => { for (let x = e; x && x !== document.documentElement; x = x.parentElement) { if (x === akar) return true; const g = gaya(x); if (!bening(g.backgroundColor) || g.backgroundImage !== "none") return false; } return true; };

  // ── kontras: warna huruf di atas semua lapis latarnya
  const terang = (c) => { const f = (v) => { const x = v / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const tumpuk = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  if (!opsi.tanpaKontras) {
    const jalan = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), sudah = new Set();
    while (jalan.nextNode()) {
      const e = jalan.currentNode.parentElement, s = jalan.currentNode.textContent.trim();
      if (!s || !e || sudah.has(e) || e.closest("script, style, noscript, svg, option, .leaflet-container, :disabled, [aria-disabled=true]") || !tampak(e)) continue;
      sudah.add(e);
      let tembus = 1, gambar = false; const lapis = [];
      for (let x = e; x; x = x.parentElement) {
        const g = gaya(x), c = angka(g.backgroundColor); tembus *= +g.opacity;
        if (g.backgroundImage !== "none" && !/radial-gradient|repeating-linear/.test(g.backgroundImage)) gambar = true;
        if (c[3] > 0) { lapis.push(c); if (c[3] >= 0.99) break; }
      }
      if (gambar || tembus < 0.99) continue;      // di atas gambar, atau "Memuat…" yang berkedip
      const b = lapis.reverse().reduce((bawah, c) => tumpuk(c, bawah), [255, 255, 255, 1]), f = tumpuk(angka(gaya(e).color), b);
      const [t1, t2] = [terang(f), terang(b)].sort((x, y) => y - x), k = (t1 + 0.05) / (t2 + 0.05), px = parseFloat(gaya(e).fontSize);
      catat("kontras", k >= (px >= 24 || (px >= 18.66 && +gaya(e).fontWeight >= 700) ? 3 : 4.5) - 0.01, `${k.toFixed(1)} "${s.slice(0, 30)}" di ${nama(e)}`);
    }
  }
  for (const t of document.querySelectorAll(".kn-kalender table")) {
    const [kep, ...bar] = [...t.querySelectorAll("tr")].filter(tampak); if (!kep || !bar.length) continue;
    const pusat = (e) => (kotak(e).left + kotak(e).right) / 2;
    catat("kalender lurus", [...kep.children].every((x, i) => bar[0].children[i] && Math.abs(pusat(x) - pusat(bar[0].children[i])) <= 1.5), nama(t));
    const kini = t.querySelector(".bg-accent"); if (kini) catat("kalender lurus", dekat(angka(gaya(kini).color), BIRU) || dekat(angka(gaya(kini).backgroundColor), BIRU), `hari ini tidak biru (${gaya(kini).backgroundColor})`);
  }
  if (opsi.kontrasSaja) return h;

  const latar = (e) => { for (let x = e; x && x !== akar.parentElement; x = x.parentElement) if (!bening(gaya(x).backgroundColor)) return angka(gaya(x).backgroundColor); return PAGE; };
  // ── bentuk kosong
  const BUNYI = /^(belum ada|tidak ada|semua antrean bersih|belum pernah|kosong\b|belum tersedia)/i;
  const LUAR = "button, [role=tab], select, option, th, dd, dl, label, .kn-pager, .kn-badge, .metric-card, .kn-toolbar, .kn-papan-slot, [data-testid*=badge], .kn-grafik-kosong, .kn-antrean-nol, [role=listbox]";
  const kosong = [...akar.querySelectorAll(".kn-empty")].filter((e) => tampak(e) && e.dataset.kind !== "loading");
  for (const e of kosong) {
    const ikon = e.querySelector(".kn-empty-icon"), k = e.querySelector(".kn-empty-title"), rt = e.closest(".rt-state"), r = kotak(e);
    catat("bentuk kosong", !!ikon && !!k && tampak(ikon) && Math.abs((kotak(ikon).left + kotak(ikon).right) / 2 - (r.left + r.right) / 2) < 3, `tanpa ikon atau tidak di tengah, ${nama(e)}`);
    catat("bentuk kosong", !dekat(latar(e), PAGE), `melayang di latar halaman, ${nama(e)}`);
    if (parseFloat(gaya(e).borderTopWidth) > 0) catat("bentuk kosong", dekat(latar(e.parentElement), PAGE), `kartu di dalam kartu, ${nama(e)}`);
    if (rt) catat("bentuk kosong", !bening(gaya(e).backgroundColor), `garis baris menembus kalimatnya, ${nama(e)}`);
    if (rt) catat("bentuk kosong", kotak(rt).height <= Math.max(260, r.height + 48), `kerangkanya ${Math.round(kotak(rt).height)} px, ${nama(e)}`);
  }
  const daun = [...akar.querySelectorAll("*")].filter((e) => !(e instanceof SVGElement) && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && tampak(e));
  for (const e of daun) {
    const t = teks(e); if (t.length > 170 || !BUNYI.test(t) || /\bdipilih\b/.test(t) || e.closest(".kn-empty") || e.closest(LUAR)) continue;
    if (gaya(e).display === "inline" && [...(e.parentElement?.childNodes || [])].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;   // kata tebal di tengah kalimat
    const td = e.closest("td"); if (td && td.colSpan < 2) continue;
    if (e.parentElement && [...e.parentElement.children].some((x) => x !== e && tampak(x) && kotak(x).right <= kotak(e).left + 2 && Math.abs(kotak(x).top - kotak(e).top) < 14 && teks(x))) continue;   // nilai di samping labelnya
    catat("bentuk kosong", !dasar(e), `teks biasa di latar halaman "${t.slice(0, 40)}", ${nama(e)}`);
  }
  // ── satu aturan tab (INV-UI-14): bilah atas menempel di bawah bilah judul, tab kedua menempel di kepala kartunya, tidak ada bentuk lain
  const DALAM_KARTU = '[role="dialog"], .modal-overlay, .m-sheet, .section-card, .kn-bagian, .form-section', bilahTab = [...akar.querySelectorAll(".tab-bar")].filter((e) => tampak(e) && !e.closest(DALAM_KARTU));
  const atas = bilahTab.filter((e) => e.closest(".hub-tabs-wrap")), kedua = bilahTab.filter((e) => !e.closest(".hub-tabs-wrap")), judulAtas = document.querySelector(".topbar");
  for (const e of bilahTab) {
    const n = [...e.querySelectorAll(".tab-button")].filter(tampak).length;
    catat("aturan tab", n <= 7 || (n === 8 && e.dataset.testid === "hub-tabs-products-pricing"), `${n} tab dalam satu bilah, ${nama(e)}`);
  }
  if (atas.length && judulAtas && akar.scrollTop === 0 && scrollY === 0) catat("aturan tab", Math.abs(kotak(atas[0].closest(".hub-tabs-wrap")).top - kotak(judulAtas).bottom) < 3, `bilah atas tidak menempel di bilah judul, ${nama(atas[0])}`);
  if (kedua.length) catat("aturan tab", kedua.length === 1 && atas.length === 1 && !!kedua[0].closest(".kn-tab-kartu"), `tab di luar bilah atas dan kepala kartu, ${kedua.map(nama).join(", ")}`);
  for (const e of akar.querySelectorAll(".kn-tab-kartu")) {
    let x = e.nextElementSibling; while (x && !tampak(x)) x = x.nextElementSibling;
    const celah = x ? kotak(x).top - kotak(e).bottom : 12;
    catat("aturan tab", celah < 1.5 || celah > 7, `tab kedua berjarak ${Math.round(celah)} px dari isinya, ${nama(e)}`);
  }
  for (const e of akar.querySelectorAll(".filter-chips")) if (tampak(e) && !e.closest(`${DALAM_KARTU}, .kn-toolbar, .rt, form`)) catat("aturan tab", false, `pil bulat lepas di latar, ${nama(e)}`);

  // ── tidak ada yang melayang: di latar halaman hanya boleh ada tab, pita keterangan, dan kartu. Tulisan atau tombol yang latar terdekatnya
  //    warna halaman = belum punya kartu (T-02, T-09, T-33, T-38). Tombol setinggi atau selebar kartu (kartu angka, kepala kelompok yang bisa dibuka) adalah kartu.
  const lepas = new Map();
  const jalanLepas = document.createTreeWalker(akar, NodeFilter.SHOW_ELEMENT);
  while (jalanLepas.nextNode()) {
    const e = jalanLepas.currentNode, kendali = e.matches("button, input, select, textarea, a.secondary-button, a.primary-button, .search-box, .field");
    const tulis = !kendali && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if ((!kendali && !tulis) || !tampak(e) || (kendali && (kotak(e).height > 52 || (kotak(e).width > innerWidth * 0.55 && !bening(gaya(e).backgroundColor)))) || e.closest('[role="dialog"], .hub-tabs-wrap, .no-print-lepas') || !dasar(kendali ? e.parentElement : e)) continue;
    // Keterangan satu-dua baris di dekat kartunya boleh (paragraf tanpa isian; tautan di dalam kalimat ikut).
    const par = e.closest("p, [role=note], [role=status], [role=alert]"); if (par && kotak(par).height <= 44 && !par.querySelector("button:not(.link-button, [class*=underline], [class*=help]), input, select")) continue;
    const wadah = e.closest("[data-testid]"), k = wadah && wadah !== akar ? wadah.dataset.testid : nama(e);
    if (!lepas.has(k)) lepas.set(k, teks(e).slice(0, 36) || e.getAttribute("aria-label") || e.tagName.toLowerCase());
  }
  catat("di dalam kartu", lepas.size === 0, [...lepas].slice(0, 7).map(([k, t]) => `${k} "${t}"`).join(" · "));

  // ── daftar tanpa batas
  for (const w of akar.querySelectorAll("tbody, ul, ol, div, section")) {
    if (w.closest("thead, .leaflet-container, .recharts-wrapper, .rdp, table table") || (w.tagName !== "TBODY" && w.closest("table"))) continue;
    // Satu halaman = paling banyak 25 baris (papan: 10 kartu). Yang diperiksa hanya yang lebih dari itu dan lebih tinggi dari 1,5 layar.
    const batas = w.classList.contains("kn-papan-isi") ? 10 : 25, a = [...w.children].filter((x) => tampak(x) && !x.matches(".rt-below")); if (a.length <= batas) continue;
    const sama = a.filter((x) => x.tagName === a[a.length >> 1].tagName), r1 = kotak(sama[0]), r9 = kotak(sama[sama.length - 1]);
    if (sama.length <= batas || r9.bottom - r1.top < innerHeight * 1.5) continue;
    let aman = false;
    for (let x = w, i = 0; x && x !== akar.parentElement; x = x.parentElement, i += 1) {
      if (/auto|scroll/.test(gaya(x).overflowY) && x.scrollHeight > x.clientHeight + 4 && x !== akar) aman = true;
      if (i < 6 && [...x.querySelectorAll(":scope .kn-pager, :scope .kn-papan-lagi")].some(tampak)) aman = true;
    }
    catat("daftar berbatas", aman || opsi.utuh, `${sama.length} baris, ${Math.round(r9.bottom - r1.top)} px, ${nama(w)}`);
  }
  // ── judul, baris bertanda, nol merah, koma
  const judul = teks(document.querySelector(".topbar h1") || document.body).toLowerCase();
  if (document.querySelector(".topbar h1")) catat("judul sekali", ![...document.querySelectorAll(".topbar .crumb")].some((c) => teks(c).replace(/^›\s*/, "").toLowerCase() === judul), judul.slice(0, 40));
  for (const t of akar.querySelectorAll("table")) {
    const b = [...t.querySelectorAll("tbody tr.rt-clickable")].find(tampak); if (!b) continue;
    catat("baris bertanda", !!b.querySelector("button, .link-button, svg[class*=chevron]") || [...b.querySelectorAll("*")].some((x) => x.childNodes.length && dekat(angka(gaya(x).color), BIRU) && teks(x)), nama(t));
  }
  for (const e of daun) {
    const t = teks(e);
    if (/^0([.,]0+)?(\s*(roll|yard|kg|meter|m|pcs))?(\s*·\s*0([.,]0+)?\s*\w+)?$/.test(t)) catat("nol tidak merah", !dekat(angka(gaya(e).color), MERAH), `"${t}" di ${nama(e)}`);
    // Hanya pecahan yang bersatuan: "17.16" tanpa satuan adalah jam.
    const m = t.length < 200 && !e.closest("input, textarea, code") && t.match(/(?<![\d.,:/v-])\d{1,6}\.\d{1,2}\s*(%|(gsm|kg|cm|m|yard|meter|inci|jam|hari)\b)/);
    if (m) catat("koma desimal", false, `"${t.slice(Math.max(0, m.index - 12), m.index + 14)}" di ${nama(e)}`);
  }
  // ── terpotong
  catat("tidak terpotong", document.documentElement.scrollWidth - innerWidth <= 1, `halaman melebar ${document.documentElement.scrollWidth - innerWidth} px`);
  for (const e of akar.querySelectorAll("textarea, input, .primary-button")) {
    if (!tampak(e)) continue; let r = kotak(e), ok = true, oleh = "";
    for (let x = e.parentElement; x && x !== document.body && ok; x = x.parentElement) {
      if (/auto|scroll/.test(gaya(x).overflowY)) { r = kotak(x); continue; }        // bisa digulir: yang diperiksa wadahnya
      if (!/hidden|clip/.test(gaya(x).overflowY)) continue;
      const q = kotak(x); if (q.height > 40 && r.bottom > q.bottom + 1) { ok = false; oleh = nama(x); }
    }
    catat("tidak terpotong", ok, `${nama(e)} terpotong oleh ${oleh}`);
  }
  return h;
}

(async () => {
  const b = await chromium.launch({ args: ["--no-proxy-server", "--disable-dev-shm-usage"] });
  const ctx = await b.newContext({ viewport: { width: UKURAN[0][0], height: UKURAN[0][1] }, locale: "id-ID", timezoneId: "Asia/Jakarta", serviceWorkers: "block" });
  const masuk = await ctx.newPage();
  await masuk.goto(`${ALAMAT}/`);
  await masuk.getByTestId("login-email-input").fill(`${AKUN}@kainnusantara.id`);
  await masuk.getByTestId("login-password-input").fill(process.env.SANDI || "");
  await masuk.getByTestId("login-submit-button").click();
  await masuk.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 40000 });
  await tidur(1200); await masuk.close();
  // Hanya membaca: simpan/hapus dan alamat luar ditolak di sini.
  await ctx.route("**/*", (r) => {
    const u = new URL(r.request().url());
    if (!/^(127\.0\.0\.1|localhost)$/.test(u.hostname) && u.origin !== new URL(ALAMAT).origin && !/^(data|blob):/.test(u.protocol)) return r.abort();
    if (/^\/api\//.test(u.pathname) && r.request().method() !== "GET" && !/preview|pratinjau|search|query|check|estimate|refresh/.test(u.pathname)) return r.abort();
    return r.continue();
  });
  const jumlah = {}, tulis = KELUAR ? fs.createWriteStream(KELUAR) : null, antre = [...layar], pernah = {}; let gagal = 0, merah = 0;
  const baris = (o) => { const s = JSON.stringify(o); if (tulis) tulis.write(`${s}\n`); if (o.gagal || o.beda || !tulis) console.log(s); };
  const tambah = (v, bagian, ukuran, h) => {
    for (const [j, [ok, n]] of Object.entries(h.cek)) { const c = (jumlah[j] ||= [0, 0]); c[0] += ok; c[1] += n; }
    merah += h.beda.length;
    baris({ keadaan: KEADAAN, layar: v, bagian, ukuran, cek: h.cek, beda: h.beda.length ? [...new Set(h.beda)].slice(0, 12) : undefined });
  };
  await Promise.all(Array.from({ length: Number(arg("lembar", 3)) }, async () => {
    const p = await ctx.newPage(); p.setDefaultTimeout(4000);
    let jalan = 0, akhir = Date.now();
    const api = (r) => /\/api\//.test(r.url()) && !/stream|live|sse|events/.test(r.url());
    p.on("request", (r) => { if (api(r)) { jalan += 1; akhir = Date.now(); } });
    for (const ev of ["requestfinished", "requestfailed"]) p.on(ev, (r) => { if (api(r)) { jalan = Math.max(0, jalan - 1); akhir = Date.now(); } });
    const isi = () => p.evaluate(() => {
      const a = document.querySelector("#main-content") || document.querySelector("main, .m-shell"), t = (e) => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
      return !!a && a.innerText.trim().length > 10 && ![...a.querySelectorAll('[class*="animate-pulse"],[class*="skeleton"],[class*="animate-spin"]')].some(t);
    }).catch(() => false);
    const tenang = async (maks) => {
      const t0 = Date.now(); let siap = 0;
      while (Date.now() - t0 < maks) { if (jalan === 0 && Date.now() - akhir > 350 && await isi()) { siap += 1; if (siap >= 2) return true; } else siap = 0; await tidur(120); }
      return false;
    };
    const foto = (n) => (FOTO ? p.screenshot({ path: path.join(FOTO, `${n.replace(/[^\w-]+/g, "_").slice(0, 100)}.jpg`), type: "jpeg", quality: 72 }).catch(() => {}) : null);
    const ukurSemua = async (v, bagian) => {
      for (const [i, [w, t]] of UKURAN.entries()) {
        if (i) { await p.setViewportSize({ width: w, height: t }); await tidur(260); }
        tambah(v, bagian, `${w}x${t}`, await p.evaluate(ukur, { tanpaKontras: i > 0, utuh: UTUH.includes(v) }));
        await foto(`${v}__${bagian}__${w}`);
      }
      if (UKURAN.length > 1) { await p.setViewportSize({ width: UKURAN[0][0], height: UKURAN[0][1] }); await tidur(150); }
    };
    const lapisan = () => p.evaluate(() => document.querySelectorAll("[data-radix-popper-content-wrapper], [role=menu], [role=listbox], [role=dialog]").length);
    /** Buka tiap jenis pembuka (kalender, pemilih, menu, bantuan) dan ukur isinya. Jenis yang sama cukup beberapa kali di seluruh layar. */
    const bukaSemua = async (v, dalam) => {
      const daftar = await p.evaluate((d) => {
        const a = d ? [...document.querySelectorAll("[role=dialog]")].pop() : document.querySelector("#main-content"); if (!a) return [];
        return [...a.querySelectorAll("button, [role=combobox], [aria-haspopup]")].map((e, i) => {
          e.setAttribute("data-buka", i); const r = e.getBoundingClientRect(), ikon = [...e.querySelectorAll("svg")].map((s) => [...s.classList].find((x) => x.startsWith("lucide-")) || "").join();
          const jenis = `${e.getAttribute("role") || ""}|${e.getAttribute("aria-haspopup") || ""}|${e.dataset.isian !== undefined ? "tanggal" : ""}`;
          return { i, jenis: `${jenis}|${(e.className || "").toString().slice(0, 40)}`, nama: (e.innerText || e.getAttribute("aria-label") || "").trim().slice(0, 24), ok: r.width > 0 && !e.disabled && (/\w/.test(jenis) || /chevron-down|calendar|circle-help|ellipsis/.test(ikon)) };
        }).filter((x) => x.ok);
      }, dalam);
      for (const x of daftar) {
        const k = `${dalam ? "J|" : ""}${x.jenis}`; if ((pernah[k] || 0) >= 3) continue; pernah[k] = (pernah[k] || 0) + 1;
        try {
          const n = await lapisan(); await p.locator(`[data-buka="${x.i}"]`).first().click({ timeout: 2500 }); await tidur(420);
          if (await lapisan() > n) {
            tambah(v, `buka ${x.nama}`, "", await p.evaluate(ukur, { kontrasSaja: true })); await foto(`${v}__buka_${x.nama}`);
            if (await p.locator(".kn-kalender-judul").count()) { await p.locator(".kn-kalender-judul").first().click(); await tidur(200); tambah(v, "kalender bulan", "", await p.evaluate(ukur, { kontrasSaja: true })); }
          }
        } catch (e) { /* pembuka yang tertutup jendela lain dilewati */ }
        await p.keyboard.press("Escape").catch(() => {}); await tidur(150);
        if (dalam && !(await p.locator("[role=dialog]").count())) return;
      }
    };
    while (antre.length) {
      const v = antre.shift();
      const ke = async () => { jalan = 0; akhir = Date.now(); await p.goto(`${ALAMAT}/?view=${v}${PT ? `&entity=${PT}` : ""}`, { waitUntil: "domcontentloaded", timeout: 30000 }); await p.waitForSelector("#main-content, main, .m-shell", { timeout: 15000 }); await tidur(450); await tenang(15000); };
      try {
        await ke(); await ukurSemua(v, "layar");
        const tab = p.locator(".hub-tabs .tab-button:not(.active):not(:disabled), #main-content .tab-button:not(.active):not(:disabled)").first();
        if (await tab.count() && await tab.isVisible()) {
          await tab.hover().catch(() => {}); await tidur(220);
          const sama = await tab.evaluate((e) => { const a = [...(e.closest(".tab-bar") || e.parentElement).querySelectorAll(".tab-button.active")][0]; return !!a && getComputedStyle(a).color === getComputedStyle(e).color; });
          tambah(v, "tab", "", { cek: { "tab ditunjuk": [sama ? 0 : 1, 1] }, beda: sama ? ["tab ditunjuk: sewarna dengan tab aktif"] : [] }); await p.mouse.move(2, 2);
        }
        if (BUKAAN) {
          await bukaSemua(v, false);
          for (const s of ["#main-content .primary-button:enabled", "#main-content .rt-clickable"]) {
            if (await lapisan() || !p.url().includes(`view=${v}`)) await ke();
            const l = p.locator(s).first(); if (!await l.count()) continue;
            await (s.includes("rt-") ? l.locator("td").first() : l).click({ timeout: 2500 }).catch(() => {}); await tidur(500); akhir = Date.now(); await tenang(6000);
            if (!await p.locator("[role=dialog]").count()) continue;
            tambah(v, s.includes("rt-") ? "rincian" : "tombol utama", "", await p.evaluate(ukur, { kontrasSaja: true })); await foto(`${v}__${s.includes("rt-") ? "rincian" : "utama"}`);
            await bukaSemua(v, true);
          }
        }
        if (TAB) {   // tab dalam: isinya sering berbeda bentuk dari layar pertamanya
          if (await lapisan() || !p.url().includes(`view=${v}`)) await ke();
          const DALAM = "#main-content .page-tabs .tab-button", n = await p.locator(DALAM).count();   // tab menu = layar lain, sudah diukur sendiri
          for (let i = 0; i < Math.min(n, 8); i += 1) {
            const t = p.locator(DALAM).nth(i); if (!await t.count() || await t.evaluate((e) => e.classList.contains("active") || e.disabled || e.getBoundingClientRect().width === 0)) continue;
            const nm = (await t.innerText()).replace(/\s*\d+$/, "").trim(); await t.click({ timeout: 2500 }).catch(() => {}); await tidur(350); akhir = Date.now(); await tenang(9000); await ukurSemua(v, `tab ${nm}`);
          }
        }
      } catch (e) { gagal += 1; baris({ keadaan: KEADAAN, layar: v, gagal: e.message.split("\n")[0].slice(0, 140) }); }
    }
  }));
  await b.close(); if (tulis) tulis.end();
  console.log(`RINGKASAN ${JSON.stringify({ keadaan: KEADAAN, layar: layar.length, gagal, merah, jumlah })}`);
  process.exitCode = merah || gagal ? 1 : 0;
})().catch((e) => { console.error(e.message.split("\n")[0]); process.exit(2); });
