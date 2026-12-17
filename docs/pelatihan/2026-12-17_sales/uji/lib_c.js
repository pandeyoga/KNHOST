// Pembantu tambahan agen C (S3 harga khusus · S6 menagih) — Pelatihan Flow Krusial Sales (Des 2026).
// `lib.js` bersama tidak diubah. Pola disalin dari `lib_a.js` (POS, sorot & potret) dan `lib_b.js` (gudang lewat API) supaya
// skrip agen C tidak ikut patah bila berkas agen lain berubah.
const fs = require("fs");
const path = require("path");
const { api, assert, sleep, mongo, rp, num } = require("./lib");

const KSC = "ent_ksc";
const AWALAN = "Latihan C · ";
const SALES = "sales";                       // Ayu (sales@) — pemegang toko latihan agen C
const PRODUK = "HANAMI 12986 COKSU A";       // produk latihan agen C (agen A/B memakai DENIM TENCEL TAUPE A)

// Toko latihan agen C (PT Sukacita, dipegang sales@). Nama toko ≠ nama PIC.
const TOKO = {
  harga: { nama: `${AWALAN}Toko Kain Permata`, pic: "Ibu Lestari Handayani", hp: "081377300301", pos: "10110",
    alamat: "Jl. Kebon Jati No. 17, Tanah Abang", term: 30 },
  tagih: { nama: `${AWALAN}Toko Tekstil Berkah`, pic: "Pak Rudi Hartono", hp: "081377300302", pos: "11220",
    alamat: "Jl. Pancoran No. 12, Tambora", term: 14 },
};

// ── Data ─────────────────────────────────────────────────────────────────────────────────────────────────────────
function custByName(nama) {
  return mongo(`return db.customers.findOne({name:${JSON.stringify(nama)},entity_id:"${KSC}",status:{$ne:"merged"}},{_id:0})`);
}
function soDoc(id) { return mongo(`return db.sales_orders.findOne({id:"${id}"},{_id:0})`); }
function soByNumber(no) { return mongo(`return db.sales_orders.findOne({number:${JSON.stringify(no)},entity_id:"${KSC}"},{_id:0})`); }
function userId(akun) {
  return mongo(`return (db.users.findOne({email:${JSON.stringify(akun.includes("@") ? akun : akun + "@kainnusantara.id")}},{_id:0,id:1})||{}).id||null`);
}
function produk(nama = PRODUK) {
  const p = mongo(`const p=db.products.findOne({name:${JSON.stringify(nama)}},{_id:0,id:1,name:1,sku:1,base_unit:1});
    if(!p) return null; const ep=db.entity_prices.findOne({entity_id:"${KSC}",product_id:p.id},{_id:0});
    const n=db.inventory_rolls.countDocuments({product_id:p.id,owner_entity_id:"${KSC}",warehouse_id:"wh_jakarta",
      status:"available",grade:"A",reserved_ref:null,length_reserved:{$in:[null,0]}});
    return {...p, harga:(ep&&(ep.price||ep.sell_price))||0, roll_bebas:n}`);
  assert(p && p.harga > 0, `produk ${nama} tidak ada / tanpa harga PT`);
  assert(p.roll_bebas >= 4, `stok ${nama} di Jakarta tinggal ${p.roll_bebas} roll`);
  return p;
}
/** Sisa tagihan SO (grand total + nota debit − Σ payments[]) — sama dengan pustaka piutang Keuangan. */
function sisaSo(soId) {
  const o = mongo(`return db.sales_orders.findOne({id:"${soId}"},{_id:0,grand_total:1,total_amount:1,extra_billing_lines:1,payments:1})`);
  const gt = Number(o.grand_total ?? o.total_amount ?? 0) + (o.extra_billing_lines || []).reduce((s, x) => s + Number((x && x.gross) || 0), 0);
  const paid = (o.payments || []).reduce((s, p) => s + Number(p.amount || 0), 0);
  return Math.round((gt - paid) * 100) / 100;
}

// ── Layar ────────────────────────────────────────────────────────────────────────────────────────────────────────
const isi = async (loc) => (await loc.first().innerText()).replace(/\s+/g, " ").trim();

async function sorot(...locs) {
  for (const loc of locs) {
    const l = loc.first();
    if (!(await l.count().catch(() => 0))) continue;
    await l.evaluate((e) => { e.style.outline = "3px solid #DC2626"; e.style.outlineOffset = "-3px"; e.dataset.knSorot = "1"; }).catch(() => {});
  }
}
async function lepasSorot(r) {
  await r.page.evaluate(() => document.querySelectorAll("[data-kn-sorot]").forEach((e) => {
    e.style.outline = ""; e.style.outlineOffset = ""; delete e.dataset.knSorot;
  })).catch(() => {});
}
/** Potret satu layar penuh dengan elemen `locs` disorot garis merah. */
async function potret(r, nama, locs = [], opts = {}) {
  if (!opts.tanpaGulir) for (const l of locs) { await l.first().scrollIntoViewIfNeeded().catch(() => {}); }
  await sorot(...locs);
  // Gulir mendatar dikembalikan ke kiri (teks pemberitahuan panjang di bilah atas bisa menggeser halaman).
  await r.page.evaluate(() => document.querySelectorAll("*").forEach((e) => { if (e.scrollLeft) e.scrollLeft = 0; })).catch(() => {});
  await sleep(250);
  try { return await r.shot(nama, opts); } finally { await lepasSorot(r); }
}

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

async function tungguTeksId(r, testId, re, timeout = 15000) {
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
async function tungguToast(r, re, timeout = 20000) {
  const t0 = Date.now();
  let last = "";
  while (Date.now() - t0 < timeout) {
    try { last = (await toastLoc(r, re).innerText({ timeout: 500 })).replace(/\s+/g, " ").trim(); } catch (_) { last = ""; }
    if (re.test(last)) return last;
    await sleep(300);
  }
  const semua = await r.page.locator('li[role="status"]').allInnerTexts().catch(() => []);
  throw new Error(`toast ${re} tidak muncul (toast: "${semua.join(" | ").replace(/\s+/g, " ").slice(0, 300)}")`);
}

async function pilihTeks(r, testId, re, ketik = "") {
  await r.tid(testId).click();
  await sleep(300);
  if (ketik) { await r.page.keyboard.type(ketik); await sleep(900); }
  const opt = r.page.getByRole("option", { name: re }).first();
  await opt.waitFor({ timeout: 10000 });
  await opt.click();
  await sleep(300);
}

const BULAN = ["januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober", "november", "desember"];
/** Pilih tanggal ISO di KNDatePicker `testId` lewat kalender (pola `uji/variasi/vlib.js` Keuangan). */
async function pilihTanggal(r, testId, iso) {
  const [y, m, d] = iso.split("-").map(Number);
  await r.tid(testId).first().click();
  const pop = r.tid(`${testId}-popover`);
  await pop.waitFor();
  for (let i = 0; i < 24; i++) {
    const cap = (await pop.locator('[aria-live="polite"]').first().innerText()).trim().toLowerCase();
    const [bn, th] = cap.split(/\s+/);
    const diff = (y - Number(th)) * 12 + (m - (BULAN.indexOf(bn) + 1));
    if (diff === 0) break;
    await pop.locator(`button[name="${diff > 0 ? "next-month" : "previous-month"}"]`).click();
    await sleep(80);
  }
  await pop.locator('button[name="day"]:not(.day-outside)').filter({ hasText: new RegExp(`^${d}$`) }).first().click();
  await pop.waitFor({ state: "hidden" });
}

async function masuk(r, akun) {
  try { await r.login(akun); } catch (e) {
    r.note(`login ${akun} lambat (${String(e.message || e).split("\n")[0].slice(0, 80)}) — diulang`);
    await r.login(akun);
  }
}

/** Layar Sales/Manajer punya sambungan data seketika yang tak pernah "network idle" → `Run.idle` bawaan selalu menunggu
 *  12 dtk. Untuk uji agen C batas tunggu diperpendek (3 dtk) supaya satu jalan tidak memakan > 6 menit. */
function percepat(r) {
  r.idle = async (ms = 600) => {
    try { await r.page.waitForLoadState("networkidle", { timeout: 3000 }); } catch (_) { /* layar polling */ }
    await sleep(ms);
  };
  return r;
}

function bersihkanHasil(kode) {
  fs.rmSync(path.join(process.env.KN_OUT || path.join(__dirname, "hasil"), kode), { recursive: true, force: true });
}

// ── POS ──────────────────────────────────────────────────────────────────────────────────────────────────────────
/** Penjualan › POS → gerbang "Mulai jualan" (lokasi Jakarta + toko lewat pemilih) → [Buka katalog]. */
async function mulaiPos(r, toko) {
  await bukaMenu(r, "sales", "", "penjualan");
  await r.idle(600);
  const gate = r.tid("pos-gate");
  if (!(await gate.isVisible().catch(() => false))) {
    for (const id of ["pos-change-context", "pos-context-change"]) {
      const g = r.tid(id);
      if (await g.isVisible().catch(() => false)) { await g.click(); break; }
    }
  }
  await gate.waitFor({ timeout: 15000 });
  const site = await isi(r.tid("pos-gate-site"));
  if (!/Jakarta/.test(site)) await pilihTeks(r, "pos-gate-site", /^Jakarta/);
  if (await r.tid("pos-gate-customer-change").isVisible().catch(() => false)) await r.tid("pos-gate-customer-change").click();
  await r.tid("pos-gate-customer-search").fill(toko.nama);
  const pick = r.tid(`pos-gate-customer-pick-${toko.id}`);
  await pick.waitFor({ timeout: 15000 });
  await r.idle(300);
  await pick.click();
  await r.idle(300);
  await r.tid("pos-gate-start").click();
  await r.idle(800);
  await r.tid("pos-customer-bar").waitFor({ timeout: 15000 });
}

/** Katalog → produk → [Beli per Roll] → centang `n` roll pertama → konfirmasi. → { count, subtotal } */
async function tambahRoll(r, prod, n) {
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
  await r.tid("roll-picker-confirm").click();
  await r.idle(800);
  if (await r.tid("quickview-close").isVisible().catch(() => false)) await r.tid("quickview-close").click();
  return { count, subtotal };
}

/** Penjualan › Pesanan → cari nomor SO → kartu → [Lihat detail & aksi] (rincian penuh). */
async function bukaSo(r, so, { penuh = true } = {}) {
  await bukaMenu(r, "sales-orders", "", "penjualan");
  await r.tid("orders-search-input").fill(so.number);
  await r.idle(1000);
  const card = r.tid(`order-card-${so.id}`);
  await card.waitFor({ timeout: 20000 });
  await card.click();
  await r.idle(800);
  if (penuh) {
    const full = r.tid("so-open-full-detail");
    if (await full.isVisible().catch(() => false)) { await full.click(); await r.idle(1000); }
  }
}

// ── API (persiapan, tidak dipotret) ─────────────────────────────────────────────────────────────────────────────
/** SO roll utuh lewat API resmi (akun sales@). `minta` = { price, reason } → baris minta harga khusus. */
async function buatSoApi(toko, prod, nRoll, term, minta = null) {
  const s = await api(SALES);
  const cust = custByName(toko.nama);
  const rolls = mongo(`return db.inventory_rolls.find({product_id:"${prod.id}",owner_entity_id:"${KSC}",warehouse_id:"wh_jakarta",
    status:"available",grade:"A",reserved_ref:null,length_reserved:{$in:[null,0]}},{_id:0,id:1,length_remaining:1})
    .sort({created_at:-1}).limit(${nRoll}).toArray()`);
  const q = Math.round(rolls.reduce((t, x) => t + Number(x.length_remaining), 0) * 100) / 100;
  const item = { product_id: prod.id, quantity: q, unit: prod.base_unit, purchase_mode: "roll", qty_rolls: rolls.length,
    roll_lines: rolls.map((x) => ({ roll_id: x.id, take_qty: x.length_remaining })), discount_percent: 0 };
  if (minta) Object.assign(item, { requested_price: minta.price, special_price_reason: minta.reason });
  const body = { customer_id: cust.id, shipping_address_id: ((cust.addresses || [])[0] || {}).id || "",
    items: [item], entity_id: KSC, payment_term_code: term, allow_backorder: false, confirm_mixed_lot: true };
  return s.post("/sales-orders", body, KSC);
}

/** Batalkan SO latihan lama milik toko `custId` yang masih terbuka (belum dikirim/dibayar) — supaya jalan ulang bersih. */
async function batalkanSoLama(custId, alasan) {
  const s = await api(SALES);
  const lama = mongo(`return db.sales_orders.find({customer_id:"${custId}",status:{$in:["reserved","approved","waiting_approval","draft"]}},
    {_id:0,id:1,number:1}).toArray()`);
  const out = [];
  for (const o of lama) {
    try { await s.post(`/sales-orders/${o.id}/cancel`, { reason: alasan }, KSC); out.push(o.number); }
    catch (e) { out.push(`${o.number} (gagal: ${String(e.message).slice(0, 80)})`); }
  }
  return out;
}

function tugasGudang(soId) {
  return mongo(`return db.wms_tasks.findOne({order_id:"${soId}",flow_type:"outbound",status:{$ne:"cancelled"}},{_id:0,id:1,status:1,quantity:1,picked_qty:1})`);
}

/** Majukan SO sampai Surat Jalan terbit (pola `lib_b.js`): Admin Sales periksa & lepas → Gudang pindai-ambil semua roll →
 *  Manajer pengecualian Pemeriksaan Muat Akhir (roll latihan tanpa RFID) → Gudang kirim semua. */
async function kirimSoApi(soId) {
  const sa = await api("salesadmin");
  const wh = await api("warehouse");
  const mgr = await api("manager");
  await sa.post(`/sales-orders/${soId}/review-release`, { note: "Latihan C: alamat, termin & isi pesanan lengkap", hold: false }, KSC);
  let so = soDoc(soId);
  assert(so.status === "confirmed", `SO ${so.number} belum dilepas: ${so.status}`);
  const task = tugasGudang(soId);
  assert(task, "tugas ambil gudang tidak lahir");
  for (const x of so.allocations.flatMap((a) => a.rolls || [])) {
    const roll = mongo(`return db.inventory_rolls.findOne({id:"${x.roll_id}"},{_id:0,id:1,length_remaining:1,lot:1,batch:1,bin_id:1})`);
    const q = new URLSearchParams({ roll_id: roll.id, actual_qty: String(roll.length_remaining), lot: roll.lot || "",
      batch: roll.batch || "", bin_id: roll.bin_id || "" });
    await wh.post(`/outbound/tasks/${task.id}/scan-pick?${q}`, {}, KSC);
  }
  await mgr.post(`/outbound/so/${soId}/loading-check/override`, { reason: "Latihan C: roll latihan belum bertag RFID, muatan dicek manual", warehouse_id: "wh_jakarta" }, KSC);
  await wh.post(`/outbound/tasks/${task.id}/dispatch`, {}, KSC);
  so = soDoc(soId);
  const sj = mongo(`return db.shipments.findOne({order_id:"${soId}"},{_id:0,shipment_no:1,number:1,status:1})`);
  assert(sj, `surat jalan ${so.number} tidak terbit`);
  return { so, sj };
}

module.exports = { KSC, AWALAN, SALES, PRODUK, TOKO, custByName, soDoc, soByNumber, userId, produk, sisaSo, isi, sorot,
  lepasSorot, potret, bukaMenu, tungguTeksId, toastLoc, tungguToast, pilihTeks, pilihTanggal, masuk, percepat, bersihkanHasil,
  mulaiPos, tambahRoll, bukaSo, buatSoApi, batalkanSoLama, tugasGudang, kirimSoApi, rp, num, mongo, api, assert, sleep };
