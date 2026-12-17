// Pembantu tambahan agen B (S4 · S5 · S7). `lib.js` bersama tidak diubah — semua pembantu khusus ada di sini.
const fs = require("fs");
const path = require("path");
const { api, assert, sleep, mongo, BASE } = require(path.join(__dirname, "lib.js"));

const KSC = "ent_ksc";
const isiLayar = async (loc) => (await loc.first().innerText()).replace(/\s+/g, " ").trim();

function bersihkanHasil(kode) {
  fs.rmSync(path.join(process.env.KN_OUT || path.join(__dirname, "hasil"), kode), { recursive: true, force: true });
}

/** Garis merah di elemen yang dimaksud langkah (tombol yang diklik / hasil yang harus dilihat peserta). */
async function sorot(loc) {
  try {
    await loc.first().scrollIntoViewIfNeeded({ timeout: 3000 });
    await loc.first().evaluate((e) => { e.style.outline = "3px solid #DC2626"; e.style.outlineOffset = "2px"; });
  } catch (_) { /* elemen tidak ada — potret tetap diambil */ }
}
async function lepas(loc) {
  try { await loc.first().evaluate((e) => { e.style.outline = ""; e.style.outlineOffset = ""; }, null, { timeout: 1000 }); } catch (_) { /* hilang */ }
}
/** Sorot beberapa elemen → potret satu layar penuh → lepas sorotan. */
async function potret(r, nama, locs = [], opts = {}) {
  for (const l of locs) await sorot(l);
  if (opts.top) await r.page.evaluate(() => window.scrollTo(0, 0));
  await sleep(250);
  const f = await r.shot(nama, opts);
  for (const l of locs) await lepas(l);
  return f;
}

/** Masuk lewat layar login; server yang sibuk kadang lambat — diulang sekali. */
async function masuk(r, akun) {
  try { await r.login(akun); } catch (e) {
    r.note(`login ${akun} lambat (${String(e.message || e).split("\n")[0].slice(0, 80)}) — diulang`);
    await r.login(akun);
  }
}

/** Menu samping `nav-<id>` (grup dibuka bila tertutup) lalu tab hub `hub-tab-<tab>`. */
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

/** Pilih opsi KNSelect berdasarkan teks. */
async function pilihTeks(r, testId, re, ketik = "") {
  await r.tid(testId).click();
  await sleep(300);
  if (ketik) { await r.page.keyboard.type(ketik); await sleep(1000); }
  const opt = r.page.getByRole("option", { name: re }).first();
  await opt.waitFor({ timeout: 10000 });
  await opt.click();
  await sleep(300);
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

/** Jendela kedua (peran lain) tanpa menutup layar pertama. */
async function jendelaLain(r, akun, fn) {
  const asal = { page: r.page, ctx: r.ctx, who: r.who };
  const ctx = await r.browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "id-ID", timezoneId: "Asia/Jakarta" });
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on("response", (res) => {
    const u = res.url();
    if (u.includes("/api/") && res.status() >= 500) r.httpErr.push(`${res.status()} ${res.request().method()} ${u.replace(/^.*\/api/, "/api")}`);
  });
  page.on("pageerror", (e) => r.consoleErr.push(String(e.message || e).slice(0, 300)));
  r.page = page; r.ctx = ctx;
  try {
    await masuk(r, akun);
    return await fn();
  } finally {
    r.page = asal.page; r.ctx = asal.ctx; r.who = asal.who;
    await ctx.close().catch(() => {});
  }
}

// ── POS ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
/** Penjualan › POS → gerbang "Mulai jualan": lokasi Jakarta + toko (pemilih toko server) → [Buka katalog]. */
async function mulaiPos(r, toko, { potretGerbang = "" } = {}) {
  await bukaMenu(r, "sales", "", "penjualan");
  await r.idle(600);
  if (!(await r.tid("pos-gate").isVisible().catch(() => false))) {
    // Konteks POS tersimpan per tab: ganti toko lewat bilah pelanggan.
    const ganti = r.tid("pos-context-change");
    if (await ganti.isVisible().catch(() => false)) { await ganti.click(); await r.idle(500); }
  }
  await r.tid("pos-gate").waitFor({ timeout: 15000 });
  const site = await isiLayar(r.tid("pos-gate-site"));
  if (!/Jakarta/.test(site)) await pilihTeks(r, "pos-gate-site", /^Jakarta/);
  if (await r.tid("pos-gate-customer-change").isVisible().catch(() => false)) await r.tid("pos-gate-customer-change").click();
  await r.tid("pos-gate-customer-search").fill(toko.name);
  const pick = r.tid(`pos-gate-customer-pick-${toko.id}`);
  await pick.waitFor({ timeout: 15000 });
  await r.idle(300);
  if (potretGerbang) await potret(r, potretGerbang, [r.tid(`pos-gate-customer-row-${toko.id}`), pick]);
  await pick.click();
  await r.idle(300);
  await r.tid("pos-gate-start").click();
  await r.idle(800);
}

/** Katalog → produk → [Beli per Roll] → centang `n` roll pertama → [Tambah ke Keranjang]. → { count, subtotal, rolls } */
async function tambahRoll(r, prod, n) {
  const { num } = require(path.join(__dirname, "lib.js"));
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
  // Agen lain bisa memesan produk yang sama bersamaan: roll pertama (FEFO) sering bentrok (409) — mulai dari roll acak.
  const total = await toggles.count();
  const mulai = Math.max(0, Math.min(total - n, 3 + Math.floor(Math.random() * 20)));
  for (let i = 0; i < n; i += 1) { await toggles.nth(mulai + i).click(); await sleep(300); }
  const count = num(await r.text("roll-picker-count"));
  assert(count === n, `roll terpilih ${count} ≠ ${n}`);
  const subtotal = num(await r.text("roll-picker-subtotal"));
  await r.tid("roll-picker-confirm").click();
  await r.idle(800);
  if (await r.tid("quickview-close").isVisible().catch(() => false)) await r.tid("quickview-close").click();
  return { count, subtotal };
}

/** Nomor SO dari pemberitahuan "KSC/SO-… dibuat". */
function soByNumber(no) { return mongo(`return db.sales_orders.findOne({number:${JSON.stringify(no)},entity_id:"${KSC}"},{_id:0})`); }
function soDoc(id) { return mongo(`return db.sales_orders.findOne({id:"${id}"},{_id:0})`); }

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

module.exports = { KSC, isiLayar, bersihkanHasil, sorot, lepas, potret, masuk, bukaMenu, pilihTeks, tungguTeksId, toastLoc,
  tungguToast, jendelaLain, mulaiPos, tambahRoll, soByNumber, soDoc, bukaSo, BASE, api, mongo, assert, sleep };

// ── GUDANG (Barang Keluar) ──────────────────────────────────────────────────────────────────────────────────────────
/** Tugas ambil gudang (outbound) milik SO. */
function tugasGudang(soId) {
  return mongo(`return db.wms_tasks.findOne({order_id:"${soId}",flow_type:"outbound",status:{$ne:"cancelled"}},{_id:0,id:1,status:1,quantity:1,picked_qty:1,shipped_qty:1})`);
}

/** Gudang & Logistik › Operasi Gudang › tab Barang Keluar → cari nomor SO → klik tugasnya (panel "Ambil & Kirim"). */
async function bukaTugasGudang(r, so, task) {
  await bukaMenu(r, "wms-operations", "wms-outbound", "gudang");
  await r.tid("outbound-scan-panel").waitFor({ timeout: 20000 });
  await r.page.locator('[data-testid="outbound-filters"] input').first().fill(so.number.replace("KSC/", ""));
  await r.idle(600);
  const t = r.tid(`outbound-task-${task.id}`);
  await t.waitFor({ timeout: 20000 });
  await t.click();
  await r.tid("outbound-task-panel").waitFor();
  await r.idle(800);
}

/** Ketik nomor roll → Enter → [Kirim Pengambilan]; tunggu "Pengambilan tercatat". */
async function ambilRoll(r, task, rollNo) {
  await r.tid("outbound-roll-code").fill(rollNo);
  await r.page.keyboard.press("Enter");
  await r.tid("outbound-roll-info").waitFor({ timeout: 15000 });
  const info = await isiLayar(r.tid("outbound-roll-info"));
  assert(info.includes(rollNo), `info roll: ${info}`);
  await r.tid(`scan-task-${task.id}`).click();
  await tungguToast(r, /Pengambilan tercatat/, 20000);
  await r.idle(1200);
  return info;
}

/** Manajer: Pemeriksaan Muat Akhir → alasan → [Override] (roll latihan tanpa tag RFID). */
async function overrideMuat(r, alasan) {
  await r.tid("loading-check-panel").waitFor({ timeout: 20000 });
  await r.tid("lc-override-reason").fill(alasan);
  await r.tid("lc-override").click();
  return tungguTeksId(r, "lc-last-result", /OVERRIDE/, 20000);
}

/** [Kirim Sebagian] (qty) atau [Kirim Semua] → [Kirim Sekarang]; tunggu "Barang terkirim". → teks toast */
async function kirim(r, task, qty = null) {
  const lama = new Set((await r.page.locator('li[role="status"]').allInnerTexts().catch(() => [])).map((t) => t.replace(/\s+/g, " ").trim()));
  if (qty) {
    await r.tid("dispatch-qty-input").fill(String(qty));
    await r.tid(`dispatch-partial-${task.id}`).click();
  } else {
    await r.tid(`dispatch-all-${task.id}`).click();
  }
  await r.tid("outbound-dispatch-confirm").waitFor();
  await r.tid("outbound-dispatch-confirm-confirm").click();
  // Toast muatan sebelumnya bisa masih tampil: tunggu toast "Barang terkirim" yang BARU.
  let t = "";
  for (let i = 0; i < 100 && !t; i += 1) {
    const semua = (await r.page.locator('li[role="status"]').allInnerTexts().catch(() => [])).map((x) => x.replace(/\s+/g, " ").trim());
    t = semua.find((x) => /Barang terkirim/.test(x) && !lama.has(x)) || "";
    if (!t) await sleep(300);
  }
  assert(t, "toast 'Barang terkirim' baru tidak muncul");
  await sleep(800);
  return t;
}

module.exports.tugasGudang = tugasGudang;
module.exports.bukaTugasGudang = bukaTugasGudang;
module.exports.ambilRoll = ambilRoll;
module.exports.overrideMuat = overrideMuat;
module.exports.kirim = kirim;

// ── Rekening penerimaan: "Tampil di dokumen pelanggan" (sementara, lalu DIKEMBALIKAN) ───────────────────────────────
/** Data acuan: rekening BCA Operasional KSC belum ber-"Atas nama" & belum "Tampil di dokumen pelanggan" → kartu Instruksi
 *  Pembayaran tidak menampilkan kode bayar. `setel(nilai)` mengubah dua isian itu lewat API resmi (admin@; bila kontrol
 *  dua orang menahan → manager@ menyetujui) dan mengembalikan nilai lama untuk dipulihkan. */
const REKENING = "BCA Operasional KSC";
function rekening() {
  return mongo(`return db.bank_accounts.findOne({name:"${REKENING}",entity_id:"${KSC}"},{_id:0,id:1,holder_name:1,show_on_documents:1})`);
}
async function setelRekening(nilai, alasan) {
  const acc = rekening();
  assert(acc, `rekening ${REKENING} tidak ada`);
  const lama = { holder_name: acc.holder_name || "", show_on_documents: !!acc.show_on_documents };
  const admin = await api("admin");
  const out = await admin.patch(`/bank-accounts/${acc.id}`, { ...nilai, reason: alasan }, KSC);
  const ch = out && (out.change || (out.detail && out.detail.change));
  if (ch && ch.id && ch.status === "menunggu") {
    const mgr = await api("manager");
    await mgr.post(`/bank-account-changes/${ch.id}/decision`, { decision: "approve", note: alasan }, KSC);
  }
  const kini = rekening();
  return { id: acc.id, lama, kini: { holder_name: kini.holder_name || "", show_on_documents: !!kini.show_on_documents } };
}
module.exports.rekening = rekening;
module.exports.setelRekening = setelRekening;

// ── Persiapan cepat lewat POS (layar) + API resmi (gudang) ──────────────────────────────────────────────────────────
/** Sales (sudah login) membuat SO `n` roll di POS dengan termin bawaan toko. → dokumen SO. */
async function buatSoPos(r, toko, produk, n) {
  await mulaiPos(r, toko);
  await tambahRoll(r, produk, n);
  await r.tid("floating-cart-button").click();
  await r.tid("checkout-step-1").waitFor();
  await r.tid("checkout-next").click();
  await r.tid("checkout-step-2").waitFor();
  await r.idle(800);
  await r.tid("checkout-next").click();
  await r.tid("checkout-step-3").waitFor();
  await r.tid("credit-gate-box").waitFor({ timeout: 20000 });
  await r.idle(800);
  await r.tid("checkout-submit").click();
  if (await r.tid("mixed-lot-modal").isVisible({ timeout: 3000 }).catch(() => false)) await r.tid("mixed-lot-confirm").click();
  const msg = await tungguTeksId(r, "system-notice-text", /KSC\/SO-\d+ dibuat/, 30000);
  const so = soByNumber(msg.match(/KSC\/SO-\d+/)[0]);
  assert(so, `SO tidak ada: ${msg}`);
  return so;
}

/** Admin Sales (API): Periksa & lepas ke gudang. */
async function apiLepas(soId, note = "Latihan B: diperiksa & dilepas") {
  const sa = await api("salesadmin");
  return sa.post(`/sales-orders/${soId}/review-release`, { note, hold: false }, KSC);
}

/** Gudang (API): pindai-ambil roll yang dicadangkan SO (semua, atau `rollNos` saja). */
async function apiAmbil(soId, rollNos = null) {
  const wh = await api("warehouse");
  const so = soDoc(soId);
  const task = tugasGudang(soId);
  assert(task, "tugas gudang belum ada");
  const rolls = so.allocations.flatMap((a) => a.rolls || []).filter((x) => !rollNos || rollNos.includes(x.roll_no));
  for (const x of rolls) {
    const roll = mongo(`return db.inventory_rolls.findOne({id:"${x.roll_id}"},{_id:0,id:1,length_remaining:1,lot:1,batch:1,bin_id:1})`);
    const q = new URLSearchParams({ roll_id: roll.id, actual_qty: String(roll.length_remaining), lot: roll.lot || "",
      batch: roll.batch || "", bin_id: roll.bin_id || "" });
    await wh.post(`/outbound/tasks/${task.id}/scan-pick?${q}`, {}, KSC);
  }
  return tugasGudang(soId);
}

/** Manajer (API): pengecualian Pemeriksaan Muat Akhir (roll latihan tanpa tag RFID). */
async function apiOverrideMuat(soId, reason = "Roll latihan belum bertag RFID, muatan dicek manual") {
  const mgr = await api("manager");
  return mgr.post(`/outbound/so/${soId}/loading-check/override`, { reason, warehouse_id: "wh_jakarta" }, KSC);
}

/** Gudang (API): kirim `qty` (sebagian) atau semua yang sudah diambil. → shipment */
async function apiKirim(soId, qty = null) {
  const wh = await api("warehouse");
  const task = tugasGudang(soId);
  const out = await wh.post(`/outbound/tasks/${task.id}/dispatch${qty ? `?ship_qty=${qty}` : ""}`, {}, KSC);
  return out.shipment || out;
}

Object.assign(module.exports, { buatSoPos, apiLepas, apiAmbil, apiOverrideMuat, apiKirim });
