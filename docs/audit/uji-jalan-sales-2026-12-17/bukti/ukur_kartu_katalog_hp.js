// Ukur angka stok yang terpotong di kartu katalog HP (temuan USJ-UI-01).
// Jalankan dari folder ini dengan aplikasi hidup di :3000 / :8001:
//   node ukur_kartu_katalog_hp.js
// Hasil: ukur_kartu_katalog_hp.json + PNG per lebar layar (PNG tidak di-commit).
const path = require("path");
const fs = require("fs");
const { Run } = require("../../../pelatihan/2026-12-17_sales/uji/lib.js");

const LEBAR = [360, 412];

(async () => {
  const hasil = [];
  for (const w of LEBAR) {
    const run = await new Run("USJ-UI-01", "Kartu katalog HP").start({ width: w, height: 800, scale: 2 });
    run.dir = __dirname;
    await run.login("sales");
    await run.page.goto(require("../../../pelatihan/2026-12-17_sales/uji/lib.js").BASE + "/");
    await run.idle(1500);
    await run.page.getByRole("button", { name: /^Katalog$/ }).last().click();
    await run.idle(1500);
    // Gerbang toko (PLG): pilih toko pertama milik sales ini.
    const pick = run.page.locator('[data-testid^="m-pos-gate-customer-pick-"]:not([disabled])').first();
    if (await pick.count()) { await pick.click(); await run.idle(1500); }
    await run.page.getByRole("button", { name: /Buka katalog/ }).click();
    await run.idle(2000);
    await run.page.waitForSelector('[data-testid^="mobile-product-stock-figures-"]', { timeout: 30000 });
    await run.idle(1200);
    const kartu = await run.page.evaluate(() => {
      const out = [];
      document.querySelectorAll('article[data-testid^="mobile-product-"]').forEach((art) => {
        const a = art.getBoundingClientRect();
        const nama = art.querySelector('[data-testid^="mobile-product-name-"]')?.innerText || "";
        const baris = [];
        art.querySelectorAll('[data-testid$="-local-qty"], [data-testid$="-global-qty"]').forEach((q) => {
          const r = q.getBoundingClientRect();
          const label = q.closest("div")?.querySelector("span.truncate");
          baris.push({
            jenis: q.dataset.testid.endsWith("-local-qty") ? "lokal" : "grup",
            teks: q.innerText,
            lebar_teks: Math.round(r.width),
            terpotong_px: Math.max(0, Math.round(r.right - (a.right - 1))),
            label: label?.innerText || "",
            label_terpotong: label ? label.scrollWidth > label.clientWidth : false,
          });
        });
        const kotak = art.querySelector('[data-testid^="mobile-product-stock-figures-"]');
        out.push({ nama, lebar_kartu: Math.round(a.width), lebar_kotak_stok: kotak ? Math.round(kotak.getBoundingClientRect().width) : null, baris });
      });
      return out;
    });
    await run.page.evaluate(() => {
      const el = document.querySelector('article [data-testid^="mobile-product-stock-figures-"]');
      if (el) el.scrollIntoView({ block: "center" });
    });
    await run.idle(500);
    const f = path.join(__dirname, `katalog-hp-${w}px.png`);
    await run.page.screenshot({ path: f });
    const terpotong = kartu.filter((k) => k.baris.some((b) => b.terpotong_px > 0)).length;
    hasil.push({ lebar_layar: w, kartu_diukur: kartu.length, kartu_angka_terpotong: terpotong, kartu });
    console.log(`${w}px: ${terpotong}/${kartu.length} kartu angka stoknya terpotong`);
    await run.browser.close();
  }
  fs.writeFileSync(path.join(__dirname, "ukur_kartu_katalog_hp.json"), JSON.stringify(hasil, null, 2));
})().catch((e) => { console.error(e); process.exit(1); });
