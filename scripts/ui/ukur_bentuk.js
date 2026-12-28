#!/usr/bin/env node
/**
 * ukur_bentuk.js — ukuran nyata INV-UI-18 di peramban: buka setiap layar dan jendelanya, lalu hitung berapa yang bentuknya sama.
 * Penjaga `scripts/guardrails/verify_ui_satu_bentuk.py` membaca kodenya; alat ini mengukur hasilnya di layar.
 *
 *   ALAMAT=http://127.0.0.1:3000 SANDI=… node scripts/ui/ukur_bentuk.js [--jendela] [--bagian 1/4] [--akun admin] [--hp] [--foto dir] [--lembar 4]
 *
 * --jendela  selain layarnya, buka rincian baris pertama dan tombol utama tiap layar. Tidak ada yang disimpan: alat ini menolak semua
 *            permintaan selain baca (GET dan pratinjau) ke server.
 * --bagian   i/n, supaya beberapa proses berjalan sejajar. Hasil: satu baris JSON per layar, lalu ringkasan.
 */
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path");
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i < 0 ? d : (process.argv[i + 1] || "").startsWith("--") || !process.argv[i + 1] ? true : process.argv[i + 1]; };
const ALAMAT = (process.env.ALAMAT || "http://127.0.0.1:3000").replace(/\/$/, "");
const HP = !!arg("hp", false), JENDELA = !!arg("jendela", false), FOTO = arg("foto", ""), AKUN = arg("akun", "admin"), PT = process.env.PT || "";
const [bag, dari] = String(arg("bagian", "1/1")).split("/").map(Number);
const router = fs.readFileSync(path.join(__dirname, "../../frontend/src/AppViewRouter.jsx"), "utf8");
// Daftar layar = layar.json (termasuk layar pengaturan yang dibuka lewat pusatnya) + semua yang dikenal AppViewRouter, jadi layar baru ikut.
const SEMUA = arg("layar", "") ? String(arg("layar", "")).split(",")
  : [...new Set([...JSON.parse(fs.readFileSync(path.join(__dirname, "layar.json"), "utf8")), ...[...router.matchAll(/[vV]iew === "([\w-]+)"/g)].map((m) => m[1])])].sort();
const layar = SEMUA.filter((_, i) => i % dari === bag - 1);
const tidur = (ms) => new Promise((r) => setTimeout(r, ms));

/** Dijalankan di halaman: bentuk nyata bagian yang sedang tampil (`akar` = main atau jendela teratas). */
function ukur(jendela) {
  const gaya = (e) => getComputedStyle(e);
  const tampak = (e) => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; };
  const token = (n) => { const d = document.createElement("i"); d.style.color = `var(${n})`; document.body.appendChild(d); const c = gaya(d).color; d.remove(); return c; };
  const HEAD = token("--kn-head"), SIDE = token("--kn-side"), PAGE = token("--kn-page");
  let akar = document.querySelector("main") || document.querySelector(".m-shell") || document.body, nama = "";
  if (jendela) {
    akar = [...document.querySelectorAll('[role="dialog"]')].filter(tampak).pop();
    if (!akar) return null;
    nama = akar.dataset.testid || akar.getAttribute("aria-label") || "";
  }
  const h = { nama, cek: {}, beda: [] };
  const catat = (jenis, ok, ket) => { const c = (h.cek[jenis] ||= [0, 0]); c[1] += 1; if (ok) c[0] += 1; else h.beda.push(`${jenis}: ${ket}`); };
  const dekat = (e) => e.closest("[data-testid]")?.dataset.testid || e.className?.toString().slice(0, 40);
  if (jendela) {
    const kep = akar.querySelector(".kn-modal-head");
    catat("kepala jendela", !!kep && gaya(kep).backgroundColor === SIDE, nama);
    catat("tombol tutup", akar.querySelectorAll('.kn-modal-head [aria-label^="Tutup"]').length === 1, nama);
  } else if (!/gagal ditampilkan/.test(document.body.innerText)) {
    catat("latar halaman", gaya(document.body).backgroundColor === PAGE, gaya(document.body).backgroundColor);
  } else catat("layar terbuka", false, "Layar ini gagal ditampilkan");
  // Tabel data berkepala biru tua; tabel lain (kalender, pratinjau dokumen) justru tidak boleh kena warna itu (T-21). Tanpa pengecualian.
  for (const t of akar.querySelectorAll("table")) {
    const th = [...t.querySelectorAll(":scope > thead > tr > th")].filter(tampak);
    if (!th.length) continue;
    const data = t.matches(".data-table") || !!t.querySelector(":scope > thead.kn-kepala-baris");
    catat("kepala tabel", data ? th.every((x) => gaya(x).backgroundColor === HEAD) : !th.some((x) => gaya(x).backgroundColor === HEAD), dekat(t));
  }
  for (const i of akar.querySelectorAll('input[placeholder^="Cari"], input[type="search"]')) {
    if (!tampak(i) || i.closest('[role="listbox"], .kn-select-isi')) continue;
    catat("kotak cari", !!i.closest(".search-box"), i.dataset.testid || i.placeholder);
  }
  for (const b of akar.querySelectorAll(".kn-toolbar")) {
    const k = [...b.querySelectorAll(":scope > .search-box, :scope > .field, :scope > * > .field, :scope > .kn-toolbar-actions > button")].filter(tampak);
    const t = [...new Set(k.map((x) => Math.round(x.getBoundingClientRect().height)))];
    if (k.length > 1) catat("tinggi bilah", Math.max(...t) - Math.min(...t) <= 1, `${dekat(b)} ${t.join("/")}`);
  }
  // Daftar yang barisnya melayang langsung di atas latar halaman (bukan di kartu/tabel) = rata dan tanpa bagian yang jelas.
  if (!jendela) {
    const latar = (e) => { for (let x = e; x && x !== document.documentElement; x = x.parentElement) { const c = gaya(x).backgroundColor; if (!/, 0\)$|transparent/.test(c)) return c; } return PAGE; };
    for (const w of akar.querySelectorAll("div, ul, section")) {
      const a = [...w.children].filter(tampak);
      const k = a.findIndex((x, i) => i + 2 < a.length && x.className && x.className === a[i + 1].className && x.className === a[i + 2].className);
      if (k < 0) continue;
      const b = a[k + 1], r = b.getBoundingClientRect(), g = gaya(b);
      if (r.width < 320 || r.height > 140 || r.height < 24 || parseFloat(g.borderBottomWidth) + parseFloat(g.borderTopWidth) === 0) continue;
      catat("baris dalam kartu", latar(b) !== PAGE, dekat(b));
    }
  }
  // Bilah daftar yang langsung diikuti tabel harus menempel: satu kartu, bukan dua kotak terpisah.
  for (const b of akar.querySelectorAll(".kn-toolbar")) {
    if (!tampak(b)) continue;
    let x = b, n = null;
    for (; x && x !== akar && !n; x = x.parentElement) { let s = x.nextElementSibling; while (s && !tampak(s)) s = s.nextElementSibling; n = s; }
    for (; n && !n.classList.contains("rt"); n = [...n.children].filter(tampak)[0]) if ([...n.children].filter(tampak).length !== 1) { n = null; break; }
    if (n) catat("bilah menempel tabel", Math.abs(n.getBoundingClientRect().top - b.getBoundingClientRect().bottom) <= 1.5, dekat(b));
  }
  if (!jendela) for (const k of akar.querySelectorAll("div, section, article, ul, form, details")) {
    const g = gaya(k), r = k.getBoundingClientRect();
    if (r.width < 240 || r.height < 60 || parseFloat(g.borderTopLeftRadius) < 6 || g.borderTopStyle !== "solid") continue;
    if (Math.min(parseFloat(g.borderTopWidth), parseFloat(g.borderLeftWidth), parseFloat(g.borderBottomWidth)) < 1 || /, 0\)$/.test(g.borderTopColor)) continue;
    let dasar = null; for (let x = k; x && x !== document.documentElement; x = x.parentElement) { const c = gaya(x).backgroundColor; if (!/, 0\)$|transparent/.test(c)) { dasar = c; break; } }
    catat("kotak berlatar", (dasar || PAGE) !== PAGE, dekat(k));
  }
  for (const f of akar.querySelectorAll(".rt .kn-pager")) {
    const i = f.querySelector(".kn-pager-info"); if (!i || !tampak(i)) continue;
    catat("kaki daftar berjarak", i.getBoundingClientRect().left - f.closest(".rt").getBoundingClientRect().left >= 8, dekat(f));
  }
  for (const k of akar.querySelectorAll(".section-card, .metric-card")) {
    if (!tampak(k) || k.parentElement.closest(".section-card, .metric-card")) continue;
    catat("kartu bertepi", parseFloat(gaya(k).borderTopWidth) >= 1 && gaya(k).borderTopColor !== "rgba(0, 0, 0, 0)", dekat(k));
  }
  return h;
}

(async () => {
  const b = await chromium.launch({ args: ["--no-proxy-server", "--disable-dev-shm-usage"] });
  const ctx = await b.newContext({ viewport: HP ? { width: 390, height: 844 } : { width: 1536, height: 864 }, isMobile: HP, hasTouch: HP, locale: "id-ID", timezoneId: "Asia/Jakarta" });
  const masuk = await ctx.newPage();
  await masuk.goto(`${ALAMAT}/`);
  await masuk.getByTestId("login-email-input").fill(`${AKUN}@kainnusantara.id`);
  await masuk.getByTestId("login-password-input").fill(process.env.SANDI || "");
  await masuk.getByTestId("login-submit-button").click();
  await masuk.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 25000 });
  await tidur(1200); await masuk.close();
  // Hanya membaca: simpan/hapus ditolak di sini, sebelum sampai ke server.
  await ctx.route(/\/api\//, (r) => (r.request().method() === "GET" || /preview|pratinjau|search|query|check|estimate/.test(r.request().url()) ? r.continue() : r.abort()));
  const jumlah = {}, antre = [...layar]; let gagal = 0;
  const tambah = (v, bagian, h) => {
    for (const [j, [ok, n]] of Object.entries(h.cek)) { const c = (jumlah[j] ||= [0, 0]); c[0] += ok; c[1] += n; }
    console.log(JSON.stringify({ layar: v, bagian, jendela: h.nama || undefined, cek: h.cek, beda: h.beda.length ? h.beda : undefined }));
  };
  await Promise.all(Array.from({ length: Number(arg("lembar", 4)) }, async () => {
    const p = await ctx.newPage(); p.setDefaultTimeout(4000);
    let jalan = 0, akhir = Date.now();
    const api = (r) => /\/api\//.test(r.url()) && !/stream|live|sse|events/.test(r.url());
    p.on("request", (r) => { if (api(r)) { jalan += 1; akhir = Date.now(); } });
    for (const ev of ["requestfinished", "requestfailed"]) p.on(ev, (r) => { if (api(r)) { jalan = Math.max(0, jalan - 1); akhir = Date.now(); } });
    // Tenang = tidak ada permintaan berjalan, kerangka abu-abu sudah hilang, dan isinya ada. Tanpa ini layar diukur saat masih kosong.
    const isi = (jendela) => p.evaluate((j) => {
      const tampak = (e) => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
      const a = j ? [...document.querySelectorAll('[role="dialog"]')].filter(tampak).pop() : document.querySelector("main") || document.querySelector(".m-shell");
      return !!a && a.innerText.trim().length > 25 && ![...a.querySelectorAll('[class*="animate-pulse"],[class*="skeleton"],[class*="animate-spin"]')].some(tampak);
    }, jendela).catch(() => false);
    const tenang = async (maks, jendela = false) => {
      const t0 = Date.now(); let siap = 0;
      while (Date.now() - t0 < maks) {
        if (jalan === 0 && Date.now() - akhir > 400 && await isi(jendela)) { siap += 1; if (siap >= 3) return true; } else siap = 0;
        await tidur(150);
      }
      return false;
    };
    const foto = (n) => (FOTO ? p.screenshot({ path: path.join(FOTO, `${n}.png`) }) : null);
    while (antre.length) {
      const v = antre.shift();
      const ke = async () => { jalan = 0; akhir = Date.now(); await p.goto(`${ALAMAT}/?view=${v}${PT ? `&entity=${PT}` : ""}`, { waitUntil: "domcontentloaded" }); await p.waitForSelector("main, .m-shell", { timeout: 12000 }); await tidur(500); if (!await tenang(20000)) throw new Error("isi layar tidak selesai dimuat dalam 20 detik"); };
      try {
        await ke(); tambah(v, "layar", await p.evaluate(ukur, false)); await foto(v);
        if (!JENDELA) continue;
        const baris = p.locator("main table.data-table tbody tr").first();
        if (await baris.count()) {
          const tombol = baris.locator("td").first().locator("button, a").first();
          await ((await tombol.count()) ? tombol : baris.locator("td").nth(1)).click({ timeout: 2500 }).catch(() => {});
          await tidur(350); await tenang(6000, true);
          const h = await p.evaluate(ukur, true); if (h) { tambah(v, "rincian", h); await foto(`${v}__rincian`); }
        }
        const utama = p.locator("main .primary-button:visible").first();
        if (await p.evaluate(() => !!document.querySelector('[role="dialog"]')) || !p.url().includes(`view=${v}`)) await ke();
        if (await utama.count() && !(await utama.isDisabled())) {
          await utama.click({ timeout: 2500 }).catch(() => {}); await tidur(350); await tenang(5000, true);
          const h = await p.evaluate(ukur, true); if (h) { tambah(v, "utama", h); await foto(`${v}__utama`); }
        }
      } catch (e) { gagal += 1; console.log(JSON.stringify({ layar: v, gagal: e.message.split("\n")[0].slice(0, 120) })); }
    }
  }));
  await b.close();
  console.log("RINGKASAN " + JSON.stringify({ layar: layar.length, gagal, jumlah }));
})();
