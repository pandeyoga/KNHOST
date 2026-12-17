// Pembantu tambahan agen A (S1 · S2 · S3 · S6) — Pelatihan Flow Krusial Sales (Des 2026).
// Tidak mengubah `lib.js` bersama; hanya membungkus pola yang sama dengan pustaka uji Keuangan
// (sorot tombol sebelum dipotret, menu lewat sidebar, tunggu teks/toast, jendela peran kedua).
const fs = require("fs");
const path = require("path");
const { api, assert, sleep, mongo, rp, num } = require("./lib");

const KSC = "ent_ksc";
const AWALAN = "Latihan A · ";
const SALES = "sales";            // Ayu — satu-satunya akun sales agen A
const PRODUK = "DENIM TENCEL TAUPE A";   // produk latihan agen A (agen B memakai produk lain/stok berbeda)
const BAHAN = path.join(__dirname, "bahan");

// Toko latihan agen A (semua di PT Sukacita, dipegang sales@ kecuali "lepas").
const TOKO = {
  kredit: { nama: `${AWALAN}Toko Kain Sinar`, pic: "Bu Ratna Dewi", hp: "081377100201", pos: "10110",
    alamat: "Jl. Kebon Kacang Raya No. 21, Tanah Abang", plafon: 5_000_000, term: 30 },
  harga: { nama: `${AWALAN}Butik Melati`, pic: "Pak Joko Susilo", hp: "081377100202", pos: "11220",
    alamat: "Jl. Pintu Kecil No. 8, Tambora", term: 30 },
  tagih: { nama: `${AWALAN}Toko Tagih Makmur`, pic: "Ibu Sari Wulandari", hp: "081377100203", pos: "10110",
    alamat: "Jl. Cideng Barat No. 45, Gambir", term: 14 },
  lepas: { nama: `${AWALAN}Toko Lepas Cempaka`, pic: "Pak Hasan Basri", hp: "081377100204", pos: "11220",
    alamat: "Jl. Pancoran Glodok No. 3, Tambora", term: 30, lepas: true },
};

function custByName(nama) {
  return mongo(`return db.customers.findOne({name:${JSON.stringify(nama)},entity_id:"${KSC}",status:{$ne:"merged"}},{_id:0})`);
}
function soDoc(id) { return mongo(`return db.sales_orders.findOne({id:"${id}"},{_id:0})`); }
function soByNumber(no) { return mongo(`return db.sales_orders.findOne({number:${JSON.stringify(no)}},{_id:0})`); }
function userId(email) {
  return mongo(`return (db.users.findOne({email:${JSON.stringify(email.includes("@") ? email : email + "@kainnusantara.id")}},{_id:0,id:1})||{}).id||null`);
}

/** Produk latihan: id, nama, harga PT, satuan. */
function produk(nama = PRODUK) {
  const p = mongo(`const p=db.products.findOne({name:${JSON.stringify(nama)}},{_id:0,id:1,name:1,sku:1,base_unit:1});
    if(!p) return null; const ep=db.entity_prices.findOne({entity_id:"${KSC}",product_id:p.id},{_id:0});
    const n=db.inventory_rolls.countDocuments({product_id:p.id,owner_entity_id:"${KSC}",warehouse_id:"wh_jakarta",
      status:"available",grade:"A",reserved_ref:null,length_reserved:{$in:[null,0]}});
    return {...p, harga:(ep&&(ep.price||ep.sell_price))||0, roll_bebas:n}`);
  assert(p && p.harga > 0, `produk ${nama} tidak ada / tanpa harga PT`);
  assert(p.roll_bebas >= 6, `stok ${nama} di Jakarta tinggal ${p.roll_bebas} roll`);
  return p;
}

// ── Layar ────────────────────────────────────────────────────────────────────────────────────────────────────────
const isi = async (loc) => (await loc.first().innerText()).replace(/\s+/g, " ").trim();

/** Sorot (garis merah) elemen yang dibaca/diklik peserta sebelum dipotret. */
async function sorot(...locs) {
  for (const loc of locs) {
    const l = loc.first();
    if (!(await l.count().catch(() => 0))) continue;
    await l.evaluate((e) => { e.style.outline = "3px solid #DC2626"; e.style.outlineOffset = "2px"; e.dataset.knSorot = "1"; })
      .catch(() => {});
  }
}
async function lepasSorot(r) {
  await r.page.evaluate(() => document.querySelectorAll("[data-kn-sorot]").forEach((e) => {
    e.style.outline = ""; e.style.outlineOffset = ""; delete e.dataset.knSorot;
  })).catch(() => {});
}
/** Potret satu layar penuh dengan elemen `locs` disorot. */
async function potret(r, nama, locs = [], opts = {}) {
  for (const l of locs) { await l.first().scrollIntoViewIfNeeded().catch(() => {}); }
  await sorot(...locs);
  try { return await r.shot(nama, opts); } finally { await lepasSorot(r); }
}

/** Menu samping seperti peserta: buka grup bila item tersembunyi, lalu tab hub. */
async function bukaMenu(r, navId, tab = "", grup = "penjualan") {
  const nav = r.tid(`nav-${navId}`);
  if (!(await nav.isVisible().catch(() => false))) {
    const g = r.tid(`nav-group-toggle-${grup}`);
    if (await g.isVisible().catch(() => false)) await g.click();
    await nav.waitFor({ timeout: 8000 });
  }
  await nav.click();
  await r.idle(500);
  if (tab) {
    const t = r.tid(`hub-tab-${tab}`);
    await t.waitFor({ timeout: 10000 });
    await t.click();
    await r.idle(500);
  }
}

/** Tunggu sampai elemen ber-testid berisi teks cocok `re`. → teksnya. */
async function tungguTeks(r, testId, re, timeout = 15000) {
  const t0 = Date.now();
  let last = "";
  while (Date.now() - t0 < timeout) {
    try { last = (await r.tid(testId).first().innerText({ timeout: 500 })).replace(/\s+/g, " ").trim(); } catch (_) { last = ""; }
    if (re.test(last)) return last;
    await sleep(300);
  }
  throw new Error(`teks ${re} tidak muncul di ${testId} (terakhir: "${last.slice(0, 200)}")`);
}

const toastLoc = (r, re) => (re ? r.page.locator('li[role="status"]', { hasText: re }) : r.page.locator('li[role="status"]')).first();
async function tungguToast(r, re, timeout = 15000) {
  const t0 = Date.now();
  let last = "";
  while (Date.now() - t0 < timeout) {
    try { last = (await toastLoc(r, re).innerText({ timeout: 500 })).replace(/\s+/g, " ").trim(); } catch (_) { last = ""; }
    if (re.test(last)) return last;
    await sleep(300);
  }
  throw new Error(`toast ${re} tidak muncul (terakhir: "${last.slice(0, 200)}")`);
}

/** Teks di mana saja di layar (bukan testid). */
async function tungguTeksLayar(r, re, timeout = 15000) {
  const loc = r.page.getByText(re).first();
  await loc.waitFor({ timeout });
  return (await loc.innerText()).replace(/\s+/g, " ").trim();
}

/** Pilih opsi KNSelect berdasarkan teks (opsional mengetik untuk mencari). */
async function pilihTeks(r, testId, re, ketik = "") {
  await r.tid(testId).click();
  await sleep(300);
  if (ketik) { await r.page.keyboard.type(ketik); await sleep(900); }
  const opt = r.page.getByRole("option", { name: re }).first();
  await opt.waitFor({ timeout: 10000 });
  await opt.click();
  await sleep(300);
}

/** Login lewat layar; server sibuk (dua agen bersamaan) kadang lambat — diulang sekali. */
async function masuk(r, akun) {
  try { await r.login(akun); } catch (e) {
    r.note(`login ${akun} lambat (${String(e.message || e).split("\n")[0].slice(0, 80)}) — diulang`);
    await r.login(akun);
  }
}

/** Jendela peran kedua tanpa menutup layar peran pertama (mis. keranjang Sales tetap terbuka). */
async function jendelaLain(r, akun, fn) {
  const asal = { page: r.page, ctx: r.ctx, who: r.who };
  const ctx = await r.browser.newContext({ viewport: { width: 1366, height: 900 }, deviceScaleFactor: 1, locale: "id-ID", timezoneId: "Asia/Jakarta" });
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.setDefaultNavigationTimeout(45000);
  page.on("response", (res) => {
    const u = res.url();
    if (u.includes("/api/") && res.status() >= 500) r.httpErr.push(`${res.status()} ${res.request().method()} ${u.replace(/^.*\/api/, "/api")}`);
  });
  page.on("pageerror", (e) => r.consoleErr.push(String(e.message || e).slice(0, 300)));
  r.page = page; r.ctx = ctx;
  try {
    await masuk(r, akun);
    return await fn();
  } catch (e) {
    try { await r.shot(`GAGAL-jendela-${akun.split("@")[0]}`); } catch (_) { /* tertutup */ }
    throw e;
  } finally {
    r.page = asal.page; r.ctx = asal.ctx; r.who = asal.who;
    await ctx.close().catch(() => {});
  }
}

/** Hapus potret lama skenario (nomor urut berubah antar-jalan). */
function bersihkanHasil(kode) {
  fs.rmSync(path.join(process.env.KN_OUT || path.join(__dirname, "hasil"), kode), { recursive: true, force: true });
}

/** Rekam respons 4xx di layar (bahan temuan). */
function rekam4xx(r) {
  const daftar = [];
  r.page.on("response", (res) => {
    const u = res.url();
    if (u.includes("/api/") && res.status() >= 400 && res.status() < 500)
      daftar.push(`${res.status()} ${res.request().method()} ${u.replace(/^.*\/api/, "/api").split("?")[0]} (${r.who})`);
  });
  return daftar;
}

// ── POS ──────────────────────────────────────────────────────────────────────────────────────────────────────────
/** POS: gerbang "Mulai jualan" (lokasi Jakarta + toko lewat pemilih) → [Buka katalog]. `nama` → potret gerbang. */
async function mulaiPos(r, toko, nama = "") {
  await bukaMenu(r, "sales", "", "penjualan");
  const gate = r.tid("pos-gate");
  if (!(await gate.isVisible({ timeout: 4000 }).catch(() => false))) {
    // Konteks jualan tersimpan per tab — ganti pelanggan lewat bilah atas bila gerbang tidak tampil.
    const ganti = r.tid("pos-change-context");
    if (await ganti.isVisible().catch(() => false)) { await ganti.click(); await gate.waitFor({ timeout: 8000 }); }
  }
  await gate.waitFor({ timeout: 10000 });
  const site = await isi(r.tid("pos-gate-site"));
  if (!/Jakarta/.test(site)) await pilihTeks(r, "pos-gate-site", /Jakarta/);
  if (await r.tid("pos-gate-customer-change").isVisible().catch(() => false)) await r.tid("pos-gate-customer-change").click();
  await r.tid("pos-gate-customer-search").fill(toko.nama);
  const pick = r.tid(`pos-gate-customer-pick-${toko.id}`);
  await pick.waitFor({ timeout: 15000 });
  await r.idle(300);
  if (nama) await potret(r, nama, [r.tid(`pos-gate-customer-row-${toko.id}`), pick]);
  await pick.click();
  await r.idle(300);
  await r.tid("pos-gate-start").click();
  await r.idle(800);
  await r.tid("pos-customer-bar").waitFor({ timeout: 15000 });
}

/** Katalog → kartu produk → [Beli per Roll] → centang `n` roll pertama (FEFO) → konfirmasi. → { count, subtotal } */
async function tambahRoll(r, prod, n, nama = "") {
  await r.tid("product-search-input").fill(prod.name.replace(/ A$/, ""));
  await r.idle(1200);
  const card = r.tid(`product-image-button-${prod.id}`);
  await card.waitFor({ timeout: 20000 });
  await card.click();
  await r.tid("product-quickview").waitFor();
  await r.tid("quickview-mode-roll").click();
  await r.tid("roll-picker").waitFor({ timeout: 20000 });
  await r.idle(600);
  const toggles = r.page.locator("[data-testid^=roll-toggle-]");
  for (let i = 0; i < n; i += 1) { await toggles.nth(i).click(); await sleep(300); }
  const count = num(await r.text("roll-picker-count"));
  assert(count === n, `roll terpilih ${count} ≠ ${n}`);
  const subtotal = num(await r.text("roll-picker-subtotal"));
  if (nama) await potret(r, nama, [r.tid("roll-picker-count"), r.tid("roll-picker-subtotal"), r.tid("roll-picker-confirm")]);
  await r.tid("roll-picker-confirm").click();
  await r.idle(800);
  if (await r.tid("quickview-close").isVisible().catch(() => false)) await r.tid("quickview-close").click();
  return { count, subtotal };
}

/** Keranjang → Checkout langkah 1 → [Lanjut] → langkah 2 (termin bawaan) → berhenti di langkah 2. */
async function checkoutLangkah2(r, tokoNama) {
  await r.tid("floating-cart-button").click();
  await r.tid("checkout-step-1").waitFor();
  const sel = await isi(r.tid("checkout-selected-customer"));
  assert(sel.includes(tokoNama), `pelanggan checkout: ${sel}`);
  await r.tid("checkout-next").click();
  await r.tid("checkout-step-2").waitFor();
  await r.idle(500);
}
async function keLangkah3(r) {
  await r.tid("checkout-next").click();
  await r.tid("checkout-step-3").waitFor();
  await r.tid("credit-gate-box").waitFor({ timeout: 20000 });
  await r.idle(800);
}

// ── API: kirim SO (persiapan S6, tidak dipotret) ─────────────────────────────────────────────────────────────────
/** SO roll utuh lewat API (akun sales@): `nRoll` roll FEFO produk latihan, termin `term`. */
async function buatSoApi(toko, prod, nRoll, term = "NET14") {
  const s = await api(SALES);
  const cust = custByName(toko.nama);
  const rolls = mongo(`return db.inventory_rolls.find({product_id:"${prod.id}",owner_entity_id:"${KSC}",warehouse_id:"wh_jakarta",
    status:"available",grade:"A",reserved_ref:null,length_reserved:{$in:[null,0]}},{_id:0,id:1,length_remaining:1})
    .sort({created_at:-1}).limit(${nRoll}).toArray()`);
  const q = Math.round(rolls.reduce((t, x) => t + Number(x.length_remaining), 0) * 100) / 100;
  const body = { customer_id: cust.id, shipping_address_id: ((cust.addresses || [])[0] || {}).id || "",
    items: [{ product_id: prod.id, quantity: q, unit: prod.base_unit, purchase_mode: "roll", qty_rolls: rolls.length,
      roll_lines: rolls.map((x) => ({ roll_id: x.id, take_qty: x.length_remaining })) }],
    entity_id: KSC, payment_term_code: term, allow_backorder: false, confirm_mixed_lot: true };
  return s.post("/sales-orders", body, KSC);
}

/** Majukan SO sampai surat jalan terbit: Admin Sales periksa & lepas → Gudang ambil (pindai roll) → Manajer
 *  pengecualian Final Loading Check (roll latihan tanpa RFID) → Gudang kirim. */
async function kirimSoApi(soId) {
  const sa = await api("salesadmin");
  const mgr = await api("manager");
  const wh = await api("warehouse");
  await sa.post(`/sales-orders/${soId}/review-release`, { note: "Latihan A: alamat, termin & isi pesanan lengkap" }, KSC);
  let so = soDoc(soId);
  assert(so.status === "confirmed", `SO ${so.number} belum dilepas: ${so.status}`);
  const tasks = mongo(`return db.wms_tasks.find({order_id:"${soId}",flow_type:"outbound"},{_id:0}).toArray()`);
  assert(tasks.length, "tugas ambil gudang tidak lahir");
  for (const t of tasks) {
    try { await wh.post(`/outbound/tasks/${t.id}/release`, {}, KSC); } catch (_) { /* sudah dilepas */ }
    const rolls = mongo(`return db.inventory_rolls.find({"reserved_ref.id":"${soId}",product_id:"${t.product_id}"},{_id:0,id:1,roll_no:1}).toArray()`);
    for (const x of rolls) await wh.post(`/outbound/tasks/${t.id}/scan-pick?roll_id=${encodeURIComponent(x.roll_no || x.id)}`, {}, KSC);
  }
  await mgr.post(`/outbound/so/${soId}/loading-check/override`, { reason: "Latihan A: roll latihan belum bertag RFID, muatan dicek manual" }, KSC);
  for (const t of tasks) await wh.post(`/outbound/tasks/${t.id}/dispatch`, {}, KSC);
  so = soDoc(soId);
  const sj = mongo(`return db.shipments.findOne({order_id:"${soId}"},{_id:0,shipment_no:1,status:1})`);
  assert(sj, `surat jalan ${so.number} tidak terbit`);
  return { so, sj };
}

module.exports = { KSC, AWALAN, SALES, PRODUK, BAHAN, TOKO, custByName, soDoc, soByNumber, userId, produk, isi, sorot,
  lepasSorot, potret, bukaMenu, tungguTeks, toastLoc, tungguToast, tungguTeksLayar, pilihTeks, masuk, jendelaLain,
  bersihkanHasil, rekam4xx, mulaiPos, tambahRoll, checkoutLangkah2, keLangkah3, buatSoApi, kirimSoApi, rp, num, mongo };
