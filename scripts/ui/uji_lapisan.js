#!/usr/bin/env node
/**
 * uji_lapisan.js — INV-UI-20 di peramban: jendela, pemilih, kalender, menu, pertanyaan, pemberitahuan, dan panduan yang dibuka terakhir
 * BENAR-BENAR terlihat di atas. Yang diuji titik tengahnya (`elementFromPoint`), bukan angka z-index, di komputer dan HP.
 *
 *   ALAMAT=http://127.0.0.1:3000 SANDI=… node scripts/ui/uji_lapisan.js [--hp] [--hanya tabel,hasil,produk] [--foto dir]
 *
 * Tidak menyimpan apa pun: semua permintaan selain baca ditolak sebelum sampai ke server. Keluar 1 bila ada yang tertutup.
 */
const { chromium } = require("playwright");
const path = require("path");
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i < 0 ? d : (process.argv[i + 1] || "").startsWith("--") || !process.argv[i + 1] ? true : process.argv[i + 1]; };
const ALAMAT = (process.env.ALAMAT || "http://127.0.0.1:3000").replace(/\/$/, "");
const HP = !!arg("hp", false), FOTO = arg("foto", ""), HANYA = String(arg("hanya", "") || "").split(",").filter(Boolean), PT = process.env.PT || "ent_ksc";
const tidur = (ms) => new Promise((r) => setTimeout(r, ms));
const T = (id) => `[data-testid="${id}"]`;
const MENU = "[data-radix-popper-content-wrapper]";
const hasil = [];
const catat = (nama, ok, ket = "") => { hasil.push(ok); console.log(`  [${ok ? "LULUS" : "GAGAL"}] ${nama}${ok || !ket ? "" : ` — ${ket}`}`); };

/**
 * Lima titik (tengah dan empat di dalam) harus memperlihatkan elemen itu sendiri. Kembalikan "" bila terlihat, atau penutupnya.
 * Jendela pustaka mematikan `pointer-events` halaman di belakangnya, jadi `elementFromPoint` biasa MELEWATI form yang menutupinya dan
 * menyebutnya terlihat (kerusakan T-29 lolos begitu). Karena itu semua elemen dibuat bisa disentuh selama mengukur, dan penutupnya =
 * elemen pertama dari atas yang berlatar, bukan yang bening.
 */
async function penutup(p, sel) {
  const el = p.locator(sel).last();
  try { await el.waitFor({ state: "visible", timeout: 8000 }); } catch { return "tidak muncul"; }
  let sebab = "";
  for (let i = 0; i < 12; i += 1) {   // gerak masuknya selesai dulu
    sebab = await el.evaluate((e) => {
      const r = e.getBoundingClientRect();
      const L = Math.max(r.left, 0), A = Math.max(r.top, 0), K = Math.min(r.right, window.innerWidth), B = Math.min(r.bottom, window.innerHeight);
      if (K - L < 8 || B - A < 8) return "di luar layar";
      const buka = document.createElement("style"); buka.textContent = "* { pointer-events: auto !important; }"; document.head.append(buka);
      const berisi = (t) => { const g = getComputedStyle(t); return Number(g.opacity) > 0.02 && (/^(IMG|VIDEO|CANVAS|IFRAME)$/.test(t.tagName) || g.backgroundImage !== "none" || !/^rgba\(.*, 0\)$|^transparent$/.test(g.backgroundColor)); };
      try {
        for (const [x, y] of [[0.5, 0.5], [0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]]) {
          const t = document.elementsFromPoint(L + (K - L) * x, A + (B - A) * y).find((n) => e === n || e.contains(n) || berisi(n));
          if (!t || !(e === t || e.contains(t))) return `titik ${x},${y} tertutup ${t?.closest("[data-testid]")?.dataset.testid || t?.tagName || "kosong"}`;
        }
        return "";
      } finally { buka.remove(); }
    });
    if (!sebab) return "";
    await tidur(80);
  }
  return sebab;
}

(async () => {
  const b = await chromium.launch({ args: ["--no-proxy-server", "--disable-dev-shm-usage"] });
  const ctx = await b.newContext({ viewport: HP ? { width: 390, height: 844 } : { width: 1440, height: 900 }, isMobile: HP, hasTouch: HP, locale: "id-ID", timezoneId: "Asia/Jakarta", serviceWorkers: "block" });
  const masuk = async (akun) => {
    await ctx.clearCookies();
    const m = await ctx.newPage();
    await m.goto(`${ALAMAT}/`); await m.evaluate(() => { localStorage.clear(); sessionStorage.clear(); }); await m.goto(`${ALAMAT}/`);
    await m.fill(T("login-email-input"), `${akun}@kainnusantara.id`); await m.fill(T("login-password-input"), process.env.SANDI || "");
    await m.click(T("login-submit-button"));
    await m.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 25000 });
    await tidur(1200); await m.close();
  };
  await masuk("admin");
  await ctx.route(/\/api\//, (r) => (r.request().method() === "GET" || /auth|preview|pratinjau|search|query|check|estimate/.test(r.request().url()) ? r.continue() : r.abort()));
  let p, nama, urut = 0;
  const buka = async (view) => { await p.goto(`${ALAMAT}/?view=${view}&entity=${PT}`, { waitUntil: "domcontentloaded" }); await p.waitForSelector("main, .m-shell", { timeout: 15000 }); await tidur(1500); };
  const terlihat = async (ket, sel) => {
    const s = await penutup(p, sel); catat(`${nama}: ${ket}`, !s, s);
    if (FOTO) await p.screenshot({ path: path.join(FOTO, `${HP ? "hp" : "pc"}_${nama}_${String(urut += 1).padStart(2, "0")}.png`) });
    return !s;
  };
  const klik = (sel) => p.locator(sel).first().click({ timeout: 8000 });
  const ada = (sel) => p.locator(sel).count();
  /** Esc menutup `atas` saja; `bawah` tetap terbuka. */
  const esc = async (ket, atas, bawah) => {
    await p.keyboard.press("Escape"); await tidur(450);
    for (let i = 0; i < 10 && await ada(atas); i += 1) await tidur(250);   // mesin yang sibuk: gerak menutupnya selesai belakangan
    const [a, z] = [await ada(atas), await ada(bawah)];
    catat(`${nama}: Esc menutup ${ket} saja`, a === 0 && z > 0, `yang atas ${a ? "masih terbuka" : "tertutup"}, yang bawah ${z ? "terbuka" : "ikut tertutup"}`);
  };
  /** Buka pemilih kain dasar dari dalam form, uji, tutup dengan Esc, lalu buka lagi dan pilih baris pertama. */
  const pemilih = async (id, form, pilih = true) => {
    await klik(T(`${id}-trigger`));
    if (!await terlihat(`pemilih ${id} di atas form`, T(`${id}-dialog`))) { await p.keyboard.press("Escape"); await tidur(300); return; }
    await esc(`pemilih ${id}`, T(`${id}-dialog`), T(form));
    if (!pilih) return;
    await klik(T(`${id}-trigger`));
    const baris = p.locator(`[data-testid^="${id}-option-"]:not([disabled])`).first();
    try { await baris.waitFor({ timeout: 8000 }); await baris.click(); await tidur(300); catat(`${nama}: baris pemilih ${id} bisa diklik`, !await ada(T(`${id}-dialog`)) && await ada(T(form)) > 0); }
    catch (e) { catat(`${nama}: baris pemilih ${id} bisa diklik`, false, e.message.split("\n")[0]); await p.keyboard.press("Escape"); }
  };
  const menu = async (id, form, ket) => { await klik(T(id)); await terlihat(`${ket} di atas form`, MENU); await esc(ket, MENU, T(form)); };
  const tanya = async (form, tutup = `${T(form)} .kn-modal-head [aria-label^="Tutup"]`) => { await klik(tutup); await terlihat("pertanyaan Buang isian di atas form", `${T("buang-isian")} [role="dialog"]`); await esc("pertanyaan", T("buang-isian"), T(form)); };

  const SKENARIO = {
    async tabel() {   // jendela yang dibuka dari kolom Aksi yang menempel (Tahan roll, 28 Des): dulu kepala tabel dan Aksi baris lain di atasnya
      await buka("operations"); await p.getByRole("tab", { name: "Roll", exact: true }).first().click(); await p.locator('[data-testid^="roll-hold-btn-"]').first().waitFor({ timeout: 20000 }); await tidur(900);
      const F = "roll-hold-dialog", lekat = await ada("td.rt-sticky");
      if (!HP) catat("tabel: kolom Aksi memang menempel pada data ini", lekat > 0, "perkecil layarnya supaya tabelnya bergeser");
      await klik('[data-testid^="roll-hold-btn-"]'); await terlihat("jendela Tahan roll di atas tabel", T(F));
      const lain = await p.locator(T(F)).evaluate((e) => {
        const tutup = [...document.querySelectorAll("thead th, td.rt-sticky")].filter((c) => { const g = c.getBoundingClientRect(), n = document.elementFromPoint(g.left + g.width / 2, g.top + g.height / 2); return g.width && n && c.contains(n); }).length;
        const teks = e.querySelector(".kn-modal-body");
        return { tutup, di: e.closest("td, tr, table") ? "di dalam tabel" : "", samping: teks.scrollWidth - teks.clientWidth };
      });
      catat("tabel: kepala dan kolom Aksi tabel ada di belakang jendela", lain.tutup === 0 && !lain.di, `${lain.tutup} sel masih di atas ${lain.di}`);
      catat("tabel: kalimat di jendela turun baris, tidak bergeser ke samping", lain.samping <= 1, `lebih ${lain.samping} piksel`);
      await p.locator(`${T(F)} .kn-modal-body`).click({ position: { x: 8, y: 8 } }); await tidur(600);
      catat("tabel: menekan isi jendela tidak membuka rincian barisnya", await ada('[role="dialog"]') === 1 && await ada(T(F)) === 1);
      await p.locator(`${T(F)} textarea`).fill("uji lapisan"); await tanya(F, `${T(F)} .kn-modal-foot button:first-child`);
      await klik(`${T(F)} .kn-modal-foot button:first-child`); await p.locator(T("buang-isian")).waitFor(); await p.locator(`${T("buang-isian")} .kn-modal-foot button`).last().click(); await tidur(500);
      catat("tabel: buang isian menutup jendelanya, tabelnya tetap", !await ada(T(F)) && await ada('[data-testid^="roll-hold-btn-"]') > 0);
      if (HP) { await klik('[data-testid^="roll-hold-btn-"]'); await p.locator(T(F)).waitFor(); await tidur(400); await p.goBack().catch(() => {}); await tidur(600); catat("tabel: Kembali di HP menutup jendela saja", !await ada(T(F)) && await ada('[data-testid^="roll-hold-btn-"]') > 0); }
    },
    async hasil() {
      await buka("makloon-yield-rules"); await klik(T("yield-rules-add"));
      const F = "yield-rule-modal"; await terlihat("form aturan hasil", T(F));
      await menu("yield-rule-stage", F, "daftar tahap");
      await klik(T("yield-rule-artikel-trigger")); await tidur(400);
      const judul = await p.locator(`${T("yield-rule-artikel-dialog")} h2`).first().innerText().catch(() => "");
      const kosong = await p.locator(T("yield-rule-artikel-none")).innerText().catch(() => "");
      catat("hasil: judul pemilih sesuai isian, nilai kosong berbunyi Semua artikel", /artikel hasil/i.test(judul) && /Semua artikel/.test(kosong) && !/Tidak ada/.test(kosong), `${judul} / ${kosong.replace(/\s+/g, " ")}`);
      await p.keyboard.press("Escape"); await tidur(400);
      if (!await ada(T(F))) { await klik(T("yield-rules-add")); }
      catat("hasil: isian kosong berbunyi Semua artikel", /Semua artikel/.test(await p.locator(T("yield-rule-artikel-value")).innerText()));
      await pemilih("yield-rule-artikel", F);
      if (HP) {   // tombol Kembali di HP mengikuti aturan yang sama dengan Esc
        await klik(T("yield-rule-artikel-trigger")); await p.locator(T("yield-rule-artikel-dialog")).waitFor(); await tidur(300);
        await p.goBack().catch(() => {}); await tidur(500);
        catat("hasil: Kembali di HP menutup pemilih saja", !await ada(T("yield-rule-artikel-dialog")) && await ada(T(F)) > 0);
      }
      await klik(T("yield-rule-mitra")); await terlihat("pemilih mitra di atas form", T("makloon-select-modal")); await esc("pemilih mitra", T("makloon-select-modal"), T(F));
      await menu("yield-rule-mulai", F, "kalender");
      await p.fill(T("yield-rule-alasan"), "uji lapisan"); await tanya(F, T("yield-rule-modal-cancel"));
      if (!HP) { await p.keyboard.press("Control+k"); await terlihat("palet menu di atas form", '[role="dialog"]:has([cmdk-root])'); await esc("palet menu", '[role="dialog"]:has([cmdk-root])', T(F)); }
    },
    async produk() {
      await buka("md-products"); await klik(T("catalog-create"));
      const F = await p.locator('[role="dialog"]').last().getAttribute("data-testid"); await terlihat("form Tambah produk", T(F));
      if (!await p.locator(T("family-base-fabric-trigger")).isVisible().catch(() => false)) await klik(T("family-sec-extra-toggle"));
      await pemilih("family-base-fabric", F); await pemilih("family-base-fabric-alt-add", F, false);
      await p.fill(T("family-description"), "uji lapisan"); await tanya(F);
      // Jendela yang dibuka dari rincian yang menempel (PRODUK-1): kartu `sticky` punya lapisan sendiri, dulu kepala tabel dan bilah atas menutupinya.
      await buka("md-products"); await klik('[data-testid^="catalog-open-"]'); await p.locator(T("catalog-artikel")).waitFor({ timeout: 10000 }); await tidur(1800);
      if (HP && !await ada(T("catalog-variant-detail"))) { await klik('[data-testid^="catalog-select-"]'); await tidur(1200); }
      const R = "catalog-variant-detail";
      for (const [ket, tombol, jendela] of [["rincian stok", "catalog-selected-figures", "catalog-stok-rincian"], ["Buat mockup", "media-ai-toggle", "media-ai-form"], ["Ambil dari desain", "media-design-toggle", "media-design-form"], ["Minta barang", "catalog-minta-barang-buka", "pin-create-modal"]]) {
        if (!await ada(T(tombol))) { console.log(`  [LEWAT] produk: ${ket} tidak ditawarkan pada data ini`); continue; }
        await klik(T(tombol)); await terlihat(`${ket} dari rincian varian`, T(jendela));
        const penuh = await p.locator(T(jendela)).last().evaluate((e) => { const o = e.closest(".modal-overlay") || e; return [[12, 12], [innerWidth - 12, 12], [innerWidth / 2, 12]].every(([x, y]) => o.contains(document.elementFromPoint(x, y))); });
        catat(`${nama}: ${ket} menutup bilah atas dan menu`, penuh, "bilah atas atau menu masih di atas jendela");
        await esc(ket, T(jendela), T(R));
      }
    },
    async sample() {
      await buka("rnd-samples"); await klik(T("rnd-sample-create-button"));
      const F = "sample-form-modal"; await terlihat("form Buat sample", T(F));
      await klik('[data-testid="sample-type-proofing"]'); await tidur(900);
      const id = (await p.locator('[data-testid$="-base-fabric-trigger"]').first().getAttribute("data-testid")).replace(/-trigger$/, "");
      await pemilih(id, F);
    },
    async spesifikasi() {
      await buka("rnd-specs"); await klik(T("rnd-spec-create-button"));
      const F = "spec-form-modal"; await terlihat("form Spesifikasi baru", T(F)); await pemilih("spec-base-fabric", F);
      await buka("rnd-specs");
      const baris = p.locator(HP ? '[data-testid^="rnd-specs-table"] [data-testid*="spec"]' : "main table.data-table tbody tr"); let terbuka = false;
      for (let i = 0; i < Math.min(await baris.count(), 12) && !terbuka; i += 1) {
        await baris.nth(i).click().catch(() => {}); await tidur(1300);
        terbuka = await ada(T("spec-edit-button")) > 0;
        if (!terbuka && await ada(T("spec-detail-modal"))) { await p.keyboard.press("Escape"); await tidur(500); }
      }
      if (!terbuka) { catat("spesifikasi: rincian yang bisa diubah ditemukan", false, "tidak ada baris yang bisa diubah"); return; }
      await terlihat("rincian spesifikasi", T("spec-detail-modal"));
      await klik(T("spec-edit-button")); await terlihat("form ubah di atas rincian", T(F));
      await pemilih("spec-base-fabric", F);
      await p.fill(T("spec-title-input"), "uji lapisan"); await tanya(F); await tanya(F);
      await klik(`${T(F)} .kn-modal-head [aria-label^="Tutup"]`); await p.locator(T("buang-isian")).waitFor(); await p.locator(`${T("buang-isian")} .kn-modal-foot button`).last().click(); await tidur(500);
      catat("spesifikasi: buang isian menutup form, rincian tetap", !await ada(T(F)) && await ada(T("spec-detail-modal")) > 0);
    },
    async pemberitahuan() {
      await buka("makloon-yield-rules"); await klik(T("yield-rules-add")); await tidur(500);
      await p.evaluate(() => { const t = document.createElement("button"); t.disabled = true; t.title = "Uji pemberitahuan"; document.body.append(t); t.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "touch" })); t.remove(); });
      await terlihat("pemberitahuan di atas form", ".kn-pemberitahuan > li");
    },
    async panduan() {
      await buka("makloon-yield-rules");
      await p.locator(T("help-tours-button")).last().click(); await tidur(400);
      await p.locator('[data-testid^="tour-menu-item-"]').first().click(); await tidur(1200);
      await p.evaluate(() => document.querySelector('[data-testid="yield-rules-add"]')?.click()); await tidur(600);
      catat("panduan: form terbuka di belakang panduan", await ada(T("yield-rule-modal")) > 0);
      await terlihat("kartu panduan di atas form", T("tour-tooltip"));
    },
    async foto() {   // foto ukuran penuh di atas jendela rincian
      await buka("rnd-samples"); const kartu = p.locator('[data-testid^="rnd-sample-card-"], [data-testid^="rnd-sample-row-"]');
      const daftar = await p.evaluate(async (pt) => (await (await fetch("/api/rnd/samples?limit=200", { headers: { "X-Entity-Id": pt } })).json()).items || [], PT).catch(() => []);
      const berfoto = daftar.find((x) => (x.rounds || []).some((r) => (r.attachments || []).length));
      let ketemu = false;
      if (berfoto) {
        await p.locator("main .search-box input").first().fill(berfoto.number); await tidur(1800);
        await kartu.first().click(); await tidur(1500); ketemu = await ada('[data-testid^="round-file-"]') > 0;
      }
      if (!ketemu) { console.log("  [LEWAT] foto: tidak ada sample berfoto di data ini"); return; }
      await klik('[data-testid^="round-file-"]'); await terlihat("foto ukuran penuh di atas rincian", '[data-testid^="round-lightbox-"]');
      await esc("foto", '[data-testid^="round-lightbox-"]', T("sample-detail-modal"));
    },
    async lembarHp() {   // aplikasi HP sales: lembar bawah, dan jendela di atasnya
      if (!HP) return;
      await masuk("sales"); await buka("");
      const lonceng = p.locator('[data-testid*="notif"]').first();
      if (!await lonceng.count()) { console.log("  [LEWAT] lembarHp: tombol notifikasi tidak ada"); return; }
      await lonceng.click(); await terlihat("lembar notifikasi", ".m-sheet");
      await klik(T("mobile-notif-filter-sev")); await terlihat("daftar saringan di atas lembar", MENU);
      await buka(""); await klik(T("mobile-tab-btn-catalog")); await tidur(2500);
      const toko = p.locator('[data-testid^="m-pos-gate-customer-pick-"]').first();   // gerbang "Mulai jualan": lokasi dan pelanggan dulu
      if (await toko.count()) { await toko.click(); await tidur(1200); }
      const mulai = p.locator(T("m-pos-gate-start")); if (await mulai.count() && await mulai.isEnabled()) { await mulai.click(); await tidur(1200); }
      const kain = p.locator('[data-testid^="mobile-product-image-"]').first(); await kain.waitFor({ timeout: 8000 }).catch(() => {});
      if (!await kain.count()) { console.log("  [LEWAT] lembarHp: katalog HP tidak berisi barang"); return; }
      await kain.click(); await terlihat("lembar barang", `${T("mobile-quickview")} .m-sheet`);
    },
  };
  for (const [k, jalan] of Object.entries(SKENARIO)) {
    if (HANYA.length && !HANYA.includes(k)) continue;
    nama = k; p = await ctx.newPage(); p.setDefaultTimeout(8000);
    try { await jalan(); } catch (e) { catat(`${k}: jalan sampai selesai`, false, e.message.split("\n")[0].slice(0, 160)); if (FOTO) await p.screenshot({ path: path.join(FOTO, `${HP ? "hp" : "pc"}_${k}_galat.png`) }).catch(() => {}); }
    await p.close();
  }
  await b.close();
  const gagal = hasil.filter((x) => !x).length;
  console.log(`RINGKASAN ${HP ? "HP" : "komputer"}: ${hasil.length - gagal} lulus, ${gagal} gagal`);
  process.exit(gagal ? 1 : 0);
})().catch((e) => { console.error(String(e).slice(0, 300)); process.exit(1); });
