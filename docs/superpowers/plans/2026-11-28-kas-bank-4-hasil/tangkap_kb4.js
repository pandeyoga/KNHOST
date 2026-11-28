// Kas & Bank bagian 4 (C7 batas uang muka karyawan per pemegang + Batalkan PD + tenggat LPJ; C8 akun uang muka pemasok
// 1-1410 + pindah saldo per PT + uang muka terbuka) — tangkapan untuk pemilik (lingkungan uji lokal, data acuan; BUKAN data
// nyata). Prasyarat: backend :8001 + frontend :3000 menyala pada cabang, DB `test_database` berisi data acuan
// (`bash scripts/dev_restore_demo.sh`). Tanpa skrip penyiapan terpisah: data dibuat di sini (lewat layar, atau lewat API
// akun peran untuk langkah yang bukan bagian 4 — persetujuan/pencairan PD, tagihan pemasok, kontrabon).
//
// Akun: PEMBUAT PD / PENYIAP pindah saldo Finance `finance@` (Sri Mulyani — cash_advance.*, accounting.manage, vendor_bill.*,
// contra_bon.*) · PENYETUJU Manajer `manager@` (Dewi Manager — cash_advance.approve/disburse, accounting.manage) · Admin
// `admin@` (Budi Santoso — jenjang 2–3 Aturan Persetujuan PD data acuan, pembuat tagihan pemasok, penjadwal, bacaan API).
// PT Sukacita Textile (KSC, `ent_ksc`). Karyawan HR pemegang uang: X = Slamet Riyadi, Y = Agus Setiawan (keduanya tanpa
// akun login). Pengaturan tidak diubah; satu perubahan data langsung di Mongo (fase `tenggat`: `lpj_jatuh_tempo` PD A
// digeser ke masa lalu supaya lencana "Lewat N hari" bisa dipotret) — dicatat di log.
//
// Fase (berurutan; `node tangkap_kb4.js <fase…>`, tanpa argumen = semua):
//   awal    API — keadaan awal PT KSC (saldo 1-1400/1-1410, PD, pengaturan kas.pd_terbuka_maks / kas.lpj_tenggat_hari,
//           mode uang muka pemasok, buku pembantu).
//   pd1     Finance — Kas Kecil › Ajukan dana: Pemegang uang (Saya sendiri / cari karyawan HR) → PD A untuk X → Ajukan;
//           API setujui (manager@, admin@) → cairkan (manager@, Kas Toko KSC) → lpj_jatuh_tempo = cair + 7 hari.
//   pd2     Finance — PD B untuk X → Ajukan mati + kalimat server; API ajukan → 409; PD C untuk Y → Ajukan lolos;
//           API setujui + cairkan PD C.
//   batal   Finance — Batalkan PD B (draf, alasan) → Dibatalkan; PD D "Saya sendiri" disetujui-belum-cair (API) →
//           Batalkan di layar → Dibatalkan; PD A (cair) → tanpa tombol Batalkan; API batal → 409.
//   tenggat Mongo — lpj_jatuh_tempo PD A = hari ini − 3 → Kas Kecil lencana; Meja Keuangan kartu "LPJ uang muka lewat
//           tenggat"; penjadwal `lpj_tenggat_reminder` dijalankan sekali → pemberitahuan.
//   pemasok API — tagihan pemasok VB-1 (CV Grey Mandiri Majalaya, KSC/PO-00001) dibayar lebih Rp 500.000 → keputusan
//           selisih "Kelebihan jadi uang muka supplier"; VB-2 belum dibayar → kontrabon draf dengan potongan uang muka
//           Rp 200.000 (penahan pindah saldo).
//   umt1    Finance — Kas Kecil › chip Uang muka terbuka (PT belum pindah: 1-1400 gabungan + catatan).
//   pum1    Finance — Pindah saldo uang muka pemasok: pratinjau + penahan kontrabon → kontrabon dibatalkan (API) →
//           pratinjau bersih → Siapkan → Setujui mati untuk penyiap + kalimat; API setujui oleh penyiap → ditolak.
//   inbox   Manajer — Pusat Persetujuan: antrean pindah saldo uang muka pemasok.
//   pum2    Manajer — Setujui (pop-up hitung ulang) → jurnal Dr 1-1410 / Cr 1-1400, PT pindah.
//   pum2b   Manajer — potret ulang layar sesudah disetujui dari posisi gulir atas (tanpa aksi).
//   sesudah API — VB-2 dibayar lebih Rp 100.000 → kas uang muka baru menjurnal 1-1410; Finance — Uang muka terbuka
//           sesudah pindah (1-1400 karyawan, 1-1410 pemasok).
//   tutup   Manajer — Tutup Buku › Pratinjau → daftar periksa "Uang muka cocok" (nilai "masalah").
//   cek     API — ringkasan akhir.
const { chromium } = require("playwright");
const fs = require("fs");
const { execFileSync } = require("child_process");
const DIR = __dirname;
const OUT = DIR + "/tangkapan";
fs.mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:3000";
const API = "http://localhost:8001/api";
const ENT = "ent_ksc";
const ADMIN = "admin@kainnusantara.id", FIN = "finance@kainnusantara.id", MGR = "manager@kainnusantara.id";
const LOGF = DIR + "/tangkap_kb4_log.txt";
const DATAF = DIR + "/kb4_data.json";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tid = (p, id) => p.locator(`[data-testid="${id}"]`);
const clean = (p) => p.evaluate(() => document.querySelectorAll("iframe#webpack-dev-server-client-overlay").forEach((e) => e.remove())).catch(() => {});
const rp = (x) => "Rp " + Number(x || 0).toLocaleString("id-ID", { maximumFractionDigits: 2 });
const satu = (s) => String(s || "").replace(/\s+/g, " ").trim();
function log(s) { console.log(s); fs.appendFileSync(LOGF, s + "\n"); }
const muat = () => (fs.existsSync(DATAF) ? JSON.parse(fs.readFileSync(DATAF, "utf8")) : {});
const simpan = (patch) => { const d = { ...muat(), ...patch }; fs.writeFileSync(DATAF, JSON.stringify(d, null, 2)); return d; };
let nKunci = 0;
const kunci = (s) => `kb4-${s}-${Date.now()}-${++nKunci}`;
const KEG = { A: "Ongkos bongkar kain retur gudang Jakarta", B: "Bensin antar sampel ke Majalaya",
  C: "Konsumsi stock opname gudang Jakarta", D: "Materai & fotokopi berkas tender" };

// ── API ────────────────────────────────────────────────────────────────────────────────────────────────────────────
const TOK = {};
async function api(email, method, path, body, { ent = ENT, extra = {} } = {}) {
  if (!TOK[email]) {
    const t = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password: "demo12345" }) }).then((r) => r.json());
    TOK[email] = t.token;
  }
  const h = { Authorization: `Bearer ${TOK[email]}`, "X-Entity-Id": ent, "Content-Type": "application/json", ...extra };
  if (method !== "GET" && !h["Idempotency-Key"]) h["Idempotency-Key"] = kunci(path.replace(/[^a-z0-9]+/gi, "-").slice(0, 40));
  const r = await fetch(`${API}${path}`, { method, headers: h, body: body ? JSON.stringify(body) : undefined });
  const ct = r.headers.get("content-type") || "";
  return { status: r.status, body: ct.includes("json") ? await r.json() : await r.text() };
}
const det = (r) => (typeof r.body === "object" ? (r.body.detail ? (typeof r.body.detail === "string" ? r.body.detail : JSON.stringify(r.body.detail)) : "") : String(r.body).slice(0, 300));
async function saldoAkun(kode, ent = ENT) {
  const r = await api(ADMIN, "GET", `/gl/accounts/${kode}/ledger?entity_id=${ent}`, null, { ent });
  return r.status === 200 ? Number(r.body.balance || 0) : NaN;
}
const AKUN = ["1-1400", "1-1410", "1-1110", "1-1100", "2-1100"];
async function saldoSemua(ent = ENT) {
  const out = {};
  for (const k of AKUN) out[k] = await saldoAkun(k, ent);
  return out;
}
const ringAkun = (s) => AKUN.map((k) => `${k} ${rp(s[k])}`).join(", ");
async function jurnal(id) {
  if (!id) return "(tanpa jurnal)";
  const j = (await api(ADMIN, "GET", `/gl/journal/${id}`)).body;
  const baris = (j.lines || []).map((l) => `${l.account_code} ${l.debit ? "D " + rp(l.debit) : "K " + rp(l.credit)}`).join(" / ");
  return `${j.number || id} (${j.status || ""}, ${j.source_type || ""}) tgl ${String(j.date || j.entry_date || "").slice(0, 10)} [${baris}]`;
}
function py(code) {
  const pre = `from pymongo import MongoClient\nimport json\ndb=MongoClient("mongodb://localhost:27017")["test_database"]\n`;
  return execFileSync("python3", ["-c", pre + code]).toString().trim();
}
const pdApi = async (id, email = FIN) => (await api(email, "GET", `/cash-advances/${id}`)).body;
const pdRing = (p) => `${p.number} ${rp(p.total_amount)} status ${p.status}, pemegang ${(p.pemegang || {}).nama || "-"} (${(p.pemegang || {}).jenis || "-"}), ` +
  `bisa_ajukan ${p.bisa_ajukan}${p.alasan_ajukan && p.bisa_ajukan === false ? ` ("${p.alasan_ajukan}")` : ""}, ` +
  `lpj_jatuh_tempo ${p.lpj_jatuh_tempo || "-"} tenggat ${p.tenggat_status || "-"}${p.tenggat_hari_lewat ? ` ${p.tenggat_hari_lewat} hari` : ""}`;
async function cariPd(kegiatan) {
  return ((await api(FIN, "GET", `/cash-advances?entity_id=${ENT}`)).body || []).find((x) => x.kegiatan === kegiatan);
}
/** Rantai persetujuan PD (data acuan: jenjang 1 manager@, jenjang 2–3 admin@ menurut Aturan Persetujuan). */
async function setujuiPd(pd) {
  const jejak = [];
  for (let i = 0; i < 6 && !["approved", "disbursed", "settled", "closed", "cancelled"].includes(pd.status); i++) {
    let ap = await api(MGR, "POST", `/cash-advances/${pd.id}/approve`, { note: "ok" });
    if (ap.status === 200) { jejak.push(`manager@ → ${ap.body.status}`); pd = ap.body; continue; }
    ap = await api(ADMIN, "POST", `/cash-advances/${pd.id}/approve`, { note: "ok" });
    if (ap.status === 200) { jejak.push(`admin@ → ${ap.body.status}`); pd = ap.body; continue; }
    log(`  GALAT setujui ${pd.number}: HTTP ${ap.status} ${det(ap)}`); return null;
  }
  if (jejak.length) log(`  [API] ${pd.number} persetujuan: ${jejak.join("; ")}`);
  return pd;
}
async function cairkanPd(pd) {
  const ds = await api(MGR, "POST", `/cash-advances/${pd.id}/disburse`, { cash_type: "kas_kecil", account_id: KAS_TOKO, note: "Tangkapan KB4" });
  if (ds.status !== 200) { log(`  GALAT cairkan ${pd.number}: HTTP ${ds.status} ${det(ds)}`); return null; }
  const d = ds.body.disbursement || {};
  const r = await pdApi(pd.id);
  const cair = d.disbursed_at ? new Date(Date.parse(d.disbursed_at) + 7 * 3600e3).toISOString().slice(0, 10) : "";   // tanggal WIB
  const plus7 = cair ? new Date(new Date(cair + "T00:00:00Z").getTime() + 7 * 864e5).toISOString().slice(0, 10) : "";
  log(`  [API] cairkan ${pd.number} (manager@): HTTP 200 kas ${d.cash_txn_number} dari Kas Toko KSC, jurnal ${d.je_number}; ` +
    `disbursed_at ${d.disbursed_at}; lpj_jatuh_tempo tersimpan "${ds.body.lpj_jatuh_tempo}" — cair ${cair} + 7 hari = ${plus7} ` +
    `(${String(ds.body.lpj_jatuh_tempo || "").slice(0, 10) === plus7 ? "SAMA" : "BEDA"}); rincian: tenggat ${r.tenggat_status}`);
  log(`  [API] jurnal pencairan: ${await jurnal(d.je_id || d.journal_entry_id)}`);
  return ds.body;
}

// ── Layar ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async function login(page, email) {
  await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector('[data-testid="login-email-input"]', { timeout: 120000 });
  await page.fill('[data-testid="login-email-input"]', email);
  await page.fill('[data-testid="login-password-input"]', "demo12345");
  await page.click('[data-testid="login-submit-button"]');
  await sleep(4500);
}
async function view(page, v, wait = 6500) {
  await page.goto(`${BASE}/?view=${v}&entity=${ENT}`, { waitUntil: "domcontentloaded" });
  await sleep(wait);
  await clean(page);
}
async function shot(page, name, full = false) {
  await clean(page);
  // Potret satu halaman penuh dari posisi gulir atas (dulu: halaman yang sudah tergulir memotret kepala lengket di tengah).
  if (full) await page.evaluate(() => window.scrollTo(0, 0)).catch(() => {});
  await sleep(400);
  await page.screenshot({ path: `${OUT}/${name}.jpg`, type: "jpeg", quality: 80, fullPage: full });
  log(`  potret ${name}.jpg`);
}
async function shotEl(loc, name) {
  await clean(loc.page());
  await loc.scrollIntoViewIfNeeded().catch(() => {});
  await sleep(400);
  await loc.screenshot({ path: `${OUT}/${name}.jpg`, type: "jpeg", quality: 80 });
  log(`  potret ${name}.jpg`);
}
async function teks(loc) { return satu(await loc.innerText({ timeout: 5000 }).catch(() => "")); }
async function konteks(browser) {
  return browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
}
async function toastTeks(p, pola) {
  const t = p.locator("li[role='status'], [data-state='open'][data-swipe-direction], [data-testid='pc-toast']").filter({ hasText: pola }).first();
  await t.waitFor({ timeout: 10000 }).catch(() => {});
  return teks(t);
}
async function sesi(browser, email) {
  const c = await konteks(browser);
  const p = await c.newPage();
  await login(p, email);
  return { c, p };
}
/** Kas Kecil › Ajukan dana → form PD terisi (pemegang: "pengguna" atau id karyawan HR). */
async function isiFormPd(p, { pemegang, cari, kegiatan, divisi, uraian, harga, potret }) {
  await tid(p, "pc-create-btn").click();
  await tid(p, "ca-form").waitFor({ timeout: 15000 });
  await sleep(2500);
  if (pemegang !== "pengguna") {
    await tid(p, "ca-pemegang").click();
    await sleep(1200);
    if (potret?.buka) {
      log(`  pilihan Pemegang uang (daftar awal): ${(await p.locator('[data-testid^="ca-pemegang-option-"]').allInnerTexts()).map(satu).join(" · ")}`);
      await shot(p, potret.buka);
    }
    await tid(p, "ca-pemegang-search").fill(cari);
    await sleep(1800);
    const opsi = (await p.locator('[data-testid^="ca-pemegang-option-"]').allInnerTexts()).map(satu);
    log(`  cari "${cari}" → opsi: ${opsi.join(" · ")}`);
    if (potret?.cari) await shot(p, potret.cari);
    await tid(p, `ca-pemegang-option-${pemegang}`).click();
    await sleep(700);
  }
  await tid(p, "ca-divisi").fill(divisi);
  await tid(p, "ca-kegiatan").fill(kegiatan);
  await tid(p, "ca-line-desc-0").fill(uraian);
  await tid(p, "ca-line-qty-0").fill("1");
  await tid(p, "ca-line-price-0").fill(String(harga));
  await sleep(600);
  log(`  form: Pemegang uang "${await teks(tid(p, "ca-pemegang"))}", Entitas "${await teks(tid(p, "ca-entity"))}", total "${await teks(tid(p, "ca-form-total"))}"`);
}
async function simpanFormPd(p) {
  const tunggu = p.waitForResponse((r) => /\/api\/cash-advances$/.test(r.url()) && r.request().method() === "POST", { timeout: 30000 });
  await tid(p, "ca-submit").click();
  const r = await tunggu;
  const b = await r.json().catch(() => ({}));
  await tid(p, "pc-detail-modal").waitFor({ timeout: 15000 });
  await sleep(3000);
  log(`  [API] POST /cash-advances: HTTP ${r.status()} ${b.number} status ${b.status} pemegang ${JSON.stringify(b.pemegang || {})}`);
  return b;
}

// ═══ awal ═════════════════════════════════════════════════════════════════════════════════════════════════════════
async function awal() {
  const s = await saldoSemua();
  log(`[API] saldo akun PT KSC awal: ${ringAkun(s)}`);
  const pds = (await api(FIN, "GET", `/cash-advances?entity_id=${ENT}`)).body || [];
  log(`[API] PD PT KSC awal: ${pds.length}`);
  const cv = py(`print(json.dumps(list(db.config_values.find({"key":{"$in":["kas.pd_terbuka_maks","kas.lpj_tenggat_hari","kontrol.pindah_uang_muka_pemasok.min_orang","kontrol.admin_tetap_dua_orang"]}},{"_id":0,"key":1,"scope_id":1,"value":1}))))`);
  log(`[API] config_values kas.pd_terbuka_maks / kas.lpj_tenggat_hari / kontrol pindah tersimpan: ${cv} (kosong = bawaan katalog: batas 1, tenggat 7 hari)`);
  const pen = py(`d=db.system_settings.find_one({"scope":"__migrations__"}) or {}\nprint(d.get("kb4_lpj_tenggat_aktif_sejak",""))`);
  log(`[API] penanda tenggat LPJ aktif sejak ${pen}`);
  const pv = (await api(FIN, "GET", `/uang-muka-pemasok/pindah/${ENT}/pratinjau`)).body;
  log(`[API] pratinjau pindah saldo KSC awal: aktif ${pv.aktif}, total ${rp(pv.total)}, baris ${(pv.baris || []).length}, saldo 1-1400 ${rp(pv.saldo_1_1400)}, ` +
    `akun pemasok ${pv.akun_pemasok} saldo ${rp(pv.saldo_akun_pemasok)}, penahan ${(pv.penahan || []).length}, bisa_siapkan ${pv.bisa_siapkan}`);
  const um = (await api(FIN, "GET", `/uang-muka/terbuka?entity_id=${ENT}`)).body;
  log(`[API] uang muka terbuka KSC awal: ${JSON.stringify(um).slice(0, 600)}`);
  simpan({ saldo_awal: s });
}

// ═══ pd1 — PD A untuk karyawan X ══════════════════════════════════════════════════════════════════════════════════
async function pd1(browser) {
  let ada = await cariPd(KEG.A);
  if (!ada) {
    const { c, p } = await sesi(browser, FIN);
    log(`PD1 Finance (finance@) — Kas Kecil › Ajukan dana: Pemegang uang → cari "Slamet" → ${EMP_X.name}`);
    await view(p, "petty-cash", 7000);
    await isiFormPd(p, { pemegang: EMP_X.id, cari: "Slamet", kegiatan: KEG.A, divisi: "Gudang", uraian: "Upah bongkar 2 orang",
      harga: 750000, potret: { buka: "01_form_pd_pemegang_uang_pilihan", cari: "02_form_pd_pemegang_cari_karyawan" } });
    await shot(p, "03_form_pd_A_terisi_pemegang_karyawan");
    const b = await simpanFormPd(p);
    log(`  rincian: Pemegang uang "${await teks(tid(p, "ca-detail-pemegang"))}"; status "${await teks(tid(p, "ca-detail-status"))}"; ` +
      `Ajukan ${await tid(p, "ca-submit-btn").count() ? `ada, nonaktif ${await tid(p, "ca-submit-btn").isDisabled()}` : "tidak ada"}`);
    const tunggu = p.waitForResponse((r) => r.url().includes(`/cash-advances/${b.id}/submit`), { timeout: 30000 });
    await tid(p, "ca-submit-btn").click();
    const r = await tunggu;
    await sleep(2500);
    log(`  Ajukan (layar): HTTP ${r.status()}; toast "${await toastTeks(p, /diajukan/)}"; status "${await teks(tid(p, "ca-detail-status"))}"`);
    await shot(p, "04_pd_A_diajukan");
    await c.close();
    ada = await cariPd(KEG.A);
  }
  let pd = await pdApi(ada.id);
  if (!["approved", "disbursed", "settled"].includes(pd.status)) pd = await setujuiPd(pd);
  if (!pd) return;
  if (pd.status === "approved") await cairkanPd(pd);
  pd = await pdApi(ada.id);
  log(`  [API] PD A: ${pdRing(pd)}`);
  simpan({ A: { id: pd.id, number: pd.number } });
}

// ═══ pd2 — PD B untuk X tertahan, PD C untuk Y lolos ══════════════════════════════════════════════════════════════
async function pd2(browser) {
  const { A } = muat();
  const { c, p } = await sesi(browser, FIN);
  let B = await cariPd(KEG.B);
  await view(p, "petty-cash", 7000);
  if (!B) {
    log(`PD2 Finance — PD B kedua untuk ${EMP_X.name} (masih memegang ${A.number} yang sudah cair)`);
    await isiFormPd(p, { pemegang: EMP_X.id, cari: "Slamet", kegiatan: KEG.B, divisi: "Gudang", uraian: "Bensin motor 20 liter", harga: 250000 });
    B = await simpanFormPd(p);
  } else {
    await tid(p, `pc-row-${B.id}`).click();
    await tid(p, "pc-detail-modal").waitFor({ timeout: 15000 });
    await sleep(3000);
  }
  const btn = tid(p, "ca-submit-btn");
  log(`  rincian PD B: Pemegang "${await teks(tid(p, "ca-detail-pemegang"))}"; Ajukan ${await btn.count() ? `ada, nonaktif ${await btn.isDisabled()}` : "tidak ada"}; ` +
    `aria-describedby "${await btn.getAttribute("aria-describedby").catch(() => "")}"; kalimat: "${await teks(tid(p, "ca-submit-reason"))}"`);
  await shot(p, "05_pd_B_ajukan_mati_kalimat_server");
  const rb = await pdApi(B.id);
  log(`  [API] GET /cash-advances/${B.id}: bisa_ajukan ${rb.bisa_ajukan}, alasan_ajukan "${rb.alasan_ajukan}"`);
  const sb = await api(FIN, "POST", `/cash-advances/${B.id}/submit`, {});
  log(`  [API] POST /cash-advances/${B.number}/submit (finance@): HTTP ${sb.status} "${det(sb)}"`);
  simpan({ B: { id: B.id, number: B.number } });
  await p.keyboard.press("Escape");
  await sleep(1500);

  let C = await cariPd(KEG.C);
  if (!C) {
    log(`PD2 Finance — PD C untuk ${EMP_Y.name} (karyawan lain; batas per pemegang)`);
    await view(p, "petty-cash", 7000);
    await isiFormPd(p, { pemegang: EMP_Y.id, cari: "Agus", kegiatan: KEG.C, divisi: "Gudang", uraian: "Nasi kotak 12 orang", harga: 600000 });
    C = await simpanFormPd(p);
    const btnC = tid(p, "ca-submit-btn");
    log(`  rincian PD C: Pemegang "${await teks(tid(p, "ca-detail-pemegang"))}"; Ajukan nonaktif ${await btnC.isDisabled()}`);
    const tunggu = p.waitForResponse((r) => r.url().includes(`/cash-advances/${C.id}/submit`), { timeout: 30000 });
    await btnC.click();
    const r = await tunggu;
    await sleep(2500);
    log(`  Ajukan PD C (layar): HTTP ${r.status()}; toast "${await toastTeks(p, /diajukan/)}"; status "${await teks(tid(p, "ca-detail-status"))}"`);
    await shot(p, "06_pd_C_karyawan_lain_diajukan");
  }
  await c.close();
  let pc = await pdApi(C.id);
  if (!["approved", "disbursed", "settled"].includes(pc.status)) pc = await setujuiPd(pc);
  if (pc && pc.status === "approved") await cairkanPd(pc);
  pc = await pdApi(C.id);
  log(`  [API] PD C: ${pdRing(pc)}`);
  simpan({ C: { id: pc.id, number: pc.number } });
}

// ═══ batal — Batalkan PD ═══════════════════════════════════════════════════════════════════════════════════════════
async function bukaPanel(p, id) {
  const row = tid(p, `pc-row-${id}`);
  await row.waitFor({ timeout: 15000 });
  await row.click();
  await tid(p, "pc-detail-modal").waitFor({ timeout: 15000 });
  await sleep(3000);
}
async function batalkanDiLayar(p, pd, alasan, potretPopup, potretHasil) {
  await bukaPanel(p, pd.id);
  log(`  rincian ${pd.number}: status "${await teks(tid(p, "ca-detail-status"))}"; Batalkan PD ${await tid(p, "ca-cancel-btn").count() ? "ada" : "TIDAK ADA"}`);
  await tid(p, "ca-cancel-btn").click();
  await tid(p, "ca-cancel-confirm-reason").waitFor({ timeout: 10000 });
  await sleep(600);
  log(`  pop-up: "${await teks(tid(p, "ca-cancel-confirm-message"))}"; tombol nonaktif saat kosong ${await tid(p, "ca-cancel-confirm-confirm").isDisabled()}`);
  await tid(p, "ca-cancel-confirm-reason").fill(alasan);
  await sleep(500);
  if (potretPopup) await shot(p, potretPopup);
  const tunggu = p.waitForResponse((r) => r.url().includes(`/cash-advances/${pd.id}/cancel`), { timeout: 30000 });
  await tid(p, "ca-cancel-confirm-confirm").click();
  const r = await tunggu;
  const b = await r.json().catch(() => ({}));
  await sleep(3000);
  log(`  [API] POST cancel: HTTP ${r.status()} status ${b.status} dari ${b.cancelled_from} alasan "${b.cancelled_reason}" oleh ${b.cancelled_by}`);
  log(`  rincian sesudah: status "${await teks(tid(p, "ca-detail-status"))}"; baris Dibatalkan "${await teks(tid(p, "ca-detail-cancelled"))}"; ` +
    `toast "${await toastTeks(p, /dibatalkan/)}"`);
  if (potretHasil) await shot(p, potretHasil);
  await p.keyboard.press("Escape");
  await sleep(1500);
}
async function batal(browser) {
  const { A, B } = muat();
  let D = await cariPd(KEG.D);
  if (!D) {
    const cr = await api(FIN, "POST", "/cash-advances", { entity_id: ENT, divisi: "Keuangan", kegiatan: KEG.D, payment_method: "cash",
      pemegang: { jenis: "pengguna" }, lines: [{ description: "Materai 10.000 × 10 + fotokopi", qty: 1, satuan: "paket", unit_price: 250000 }],
      catatan: "Tangkapan KB4" });
    if (cr.status !== 200) { log(`  GALAT buat PD D: HTTP ${cr.status} ${det(cr)}`); return; }
    D = cr.body;
    const sb = await api(FIN, "POST", `/cash-advances/${D.id}/submit`, {});
    log(`  [API] PD D ${D.number} "Saya sendiri" (Sri Mulyani) dibuat & diajukan finance@: HTTP ${sb.status} ${sb.body.status || det(sb)}`);
    D = await setujuiPd(sb.body);
  }
  D = await pdApi(D.id);
  log(`  [API] PD D: ${pdRing(D)}`);
  simpan({ D: { id: D.id, number: D.number } });

  const { c, p } = await sesi(browser, FIN);
  await view(p, "petty-cash", 7000);
  const b0 = await pdApi(B.id);
  if (b0.status !== "cancelled") {
    log(`BATAL Finance — Batalkan ${B.number} (draf, pemegang ${EMP_X.name})`);
    await batalkanDiLayar(p, b0, "Bensin sudah dibayar dari PD sebelumnya, pengajuan dobel", "07_batalkan_pd_draf_popup_alasan", "08_pd_draf_dibatalkan");
  }
  if (D.status !== "cancelled") {
    log(`BATAL Finance — Batalkan ${D.number} (disetujui, belum cair)`);
    await batalkanDiLayar(p, D, "Tender ditunda bulan depan, dana belum dibutuhkan", null, "09_pd_disetujui_belum_cair_dibatalkan");
  }
  log(`BATAL Finance — ${A.number} (sudah cair): rincian`);
  await bukaPanel(p, A.id);
  log(`  rincian ${A.number}: status "${await teks(tid(p, "ca-detail-status"))}"; Batalkan PD ${await tid(p, "ca-cancel-btn").count() ? "ADA (salah)" : "tidak ada"}; ` +
    `Tenggat LPJ "${await teks(tid(p, "ca-detail-tenggat"))}"; Pemegang "${await teks(tid(p, "ca-detail-pemegang"))}"`);
  await shot(p, "10_pd_cair_tanpa_batalkan_tenggat_lpj");
  await c.close();
  const ra = await api(FIN, "POST", `/cash-advances/${A.id}/cancel`, { alasan: "Coba batalkan PD yang sudah cair" });
  log(`  [API] POST /cash-advances/${A.number}/cancel (finance@): HTTP ${ra.status} "${det(ra)}"`);
  const rm = await api(MGR, "POST", `/cash-advances/${A.id}/cancel`, { alasan: "Coba batalkan PD yang sudah cair" });
  log(`  [API] POST /cash-advances/${A.number}/cancel (manager@, izin tolak): HTTP ${rm.status} "${det(rm)}"`);
  const pb = await pdApi(B.id);
  log(`  [API] sesudah batal: ${pdRing(pb)}; ${pdRing(await pdApi(D.id))}`);
}

// ═══ tenggat — lencana, Meja Keuangan, pemberitahuan ═══════════════════════════════════════════════════════════════
async function tenggat(browser) {
  const { A, C } = muat();
  const a0 = await pdApi(A.id);
  const lalu = new Date(new Date(String(a0.lpj_jatuh_tempo).slice(0, 10) + "T00:00:00Z").getTime() - 10 * 864e5).toISOString().slice(0, 10);
  const asli = py(`print(json.dumps(db.cash_advances.find_one({"id":"${A.id}"},{"_id":0,"lpj_jatuh_tempo":1,"disbursement.disbursed_at":1})))`);
  py(`db.cash_advances.update_one({"id":"${A.id}"},{"$set":{"lpj_jatuh_tempo":"${lalu}"}})`);
  log(`TENGGAT Mongo — UBAH DATA UJI LANGSUNG: cash_advances ${A.number} lpj_jatuh_tempo ${JSON.stringify(JSON.parse(asli).lpj_jatuh_tempo)} → "${lalu}" ` +
    `(hari ini − 3; hanya supaya lencana lewat tenggat bisa dipotret; data acuan lokal)`);
  const a1 = await pdApi(A.id), c1 = await pdApi(C.id);
  log(`  [API] ${pdRing(a1)}`);
  log(`  [API] ${pdRing(c1)}`);
  const { c, p } = await sesi(browser, FIN);
  log("TENGGAT Finance — Kas Kecil › Pengajuan dana: lencana tenggat");
  await view(p, "petty-cash", 8000);
  for (const x of [A, C]) {
    log(`  baris ${x.number}: "${await teks(tid(p, `pc-row-${x.id}`))}"; lencana "${await teks(tid(p, `pc-tenggat-${x.id}`))}" ` +
      `title "${await tid(p, `pc-tenggat-${x.id}`).locator("[title]").first().getAttribute("title").catch(() => "") || await tid(p, `pc-tenggat-${x.id}`).getAttribute("title").catch(() => "")}"`);
  }
  await shot(p, "11_kas_kecil_lencana_tenggat_lpj");
  log("TENGGAT Finance — Meja Keuangan: kartu LPJ uang muka lewat tenggat");
  await view(p, "finance-desk", 9000);
  const kartu = tid(p, "fin-desk-queue-lpj_uang_muka");
  if (await kartu.count()) {
    log(`  kartu: "${(await teks(kartu)).slice(0, 400)}"`);
    await shotEl(kartu, "12_meja_keuangan_lpj_uang_muka_lewat_tenggat");
    await shot(p, "12b_meja_keuangan_layar");
  } else {
    log(`  TEMUAN/GALAT: kartu fin-desk-queue-lpj_uang_muka tidak tampil untuk finance@ — kelompok: ${(await p.locator('[data-testid^="fin-desk-queue-"]').evaluateAll((e) => e.map((x) => x.dataset.testid))).join(", ")}`);
    await shot(p, "12_meja_keuangan_tanpa_kartu");
  }
  const desk = await api(FIN, "GET", `/finance/desk?entity_id=${ENT}`);
  const q = ((desk.body || {}).queues || []).find((x) => (x.key || x.id) === "lpj_uang_muka_lewat_tenggat");
  log(`  [API] GET /finance/desk (finance@): HTTP ${desk.status}; antrean ${q ? `"${q.label}" ${(q.rows || q.items || []).length} baris: ` +
    (q.rows || q.items || []).map((x) => `${x.number} · ${x.subtitle || x.title || ""} · ${rp(x.amount || x.value)}`).join("; ") : "TIDAK ADA"}`);
  log("TENGGAT API — penjadwal lpj_tenggat_reminder dijalankan sekali (admin@)");
  const run = await api(ADMIN, "POST", "/scheduler/jobs/lpj_tenggat_reminder/run", {});
  log(`  [API] POST /scheduler/jobs/lpj_tenggat_reminder/run: HTTP ${run.status} status ${run.body.status} created ${run.body.created} "${run.body.detail || det(run)}"`);
  const run2 = await api(ADMIN, "POST", "/scheduler/jobs/lpj_tenggat_reminder/run", {});
  log(`  [API] dijalankan lagi (idempoten): HTTP ${run2.status} created ${run2.body.created} "${run2.body.detail || ""}"`);
  const n = py(`print(json.dumps(list(db.notifications.find({"type":"lpj_uang_muka_tenggat"},{"_id":0,"title":1,"body":1,"severity":1,"user_id":1,"target_user_ids":1,"ref":1,"entity_id":1}))))`);
  log(`  [API] notifications lpj_uang_muka_tenggat: ${n}`);
  log("TENGGAT Finance — lonceng pemberitahuan");
  await view(p, "petty-cash", 6000);
  await tid(p, "notif-bell").click();
  await tid(p, "notif-panel").waitFor({ timeout: 10000 });
  await sleep(2000);
  const item = p.locator('[data-testid="notif-list"] >> text=/LPJ uang muka/').first();
  log(`  panel: ${await item.count() ? `"${(await teks(p.locator('[data-testid="notif-list"]'))).slice(0, 400)}"` : "pemberitahuan LPJ tidak tampil di daftar"}`);
  await shot(p, "13_pemberitahuan_lpj_lewat_tenggat");
  await c.close();
}

// ═══ pemasok — uang muka pemasok KSC + penahan kontrabon ══════════════════════════════════════════════════════════
async function buatTagihan(noInv, qty) {
  const ada = py(`print(json.dumps(db.vendor_bills.find_one({"supplier_invoice_no":"${noInv}"},{"_id":0,"id":1,"bill_number":1,"status":1,"grand_total":1,"outstanding":1})))`);
  if (ada !== "null") return JSON.parse(ada);
  const r = await api(ADMIN, "POST", "/vendor-bills", { po_id: PO.id, supplier_invoice_no: noInv, match_mode: "ordered", entity_id: ENT,
    items: [{ product_id: PO.product_id, billed_qty: qty }], submit_now: true, notes: "Tangkapan KB4" });
  log(`  [API] POST /vendor-bills ${noInv} (admin@, ${qty} yard × ${rp(PO.price)}): HTTP ${r.status} ${r.body.bill_number || det(r)} status ${r.body.status} ` +
    `grand_total ${rp(r.body.grand_total)}`);
  let b = r.body;
  if (b.status === "pending_approval") {
    const ap = await api(MGR, "POST", `/vendor-bills/${b.id}/approve`, {});
    log(`  [API] setujui tagihan (manager@): HTTP ${ap.status} ${ap.body.status || det(ap)}`);
    b = ap.body;
  }
  return { id: b.id, bill_number: b.bill_number, status: b.status, grand_total: b.grand_total };
}
async function bayarLebih(bill, lebih, email = FIN) {
  const sudah = py(`print(json.dumps(db.cash_transactions.find_one({"ref_type":"ap_advance","ref_id":"${bill.id}"},{"_id":0,"id":1,"number":1,"amount":1,"journal_entry_id":1,"account_code":1})))`);
  if (sudah !== "null") return JSON.parse(sudah);
  const v = await api(email, "GET", `/vendor-bills/${bill.id}`);
  const sisa = Number(v.body.outstanding ?? v.body.grand_total);
  const r = await api(email, "POST", `/vendor-bills/${bill.id}/pay`, { amount: sisa + lebih, bank_account_id: BCA, method: "transfer",
    notes: "Tangkapan KB4 — transfer lebih", variance: { kind: "ap_advance", reason_code: "supplier_advance", note: "Kelebihan transfer disepakati jadi uang muka" } });
  log(`  [API] POST /vendor-bills/${bill.bill_number}/pay (${email.split("@")[0]}@): ${rp(sisa + lebih)} (sisa ${rp(sisa)} + lebih ${rp(lebih)}) → HTTP ${r.status} ` +
    `${r.status === 200 ? `status ${r.body.status}, financials ${JSON.stringify(r.body.financials || {}).slice(0, 160)}, keputusan ${(r.body.variance_decision || {}).kind || "-"} ` +
    `${(r.body.variance_decision || {}).number || ""}, peringatan "${r.body.warning || ""}"` : det(r)}`);
  const kas = py(`print(json.dumps(db.cash_transactions.find_one({"ref_type":"ap_advance","ref_id":"${bill.id}"},{"_id":0,"id":1,"number":1,"amount":1,"journal_entry_id":1,"account_code":1})))`);
  return kas === "null" ? null : JSON.parse(kas);
}
async function pemasok() {
  log(`PEMASOK API — uang muka pemasok ${SUP.name} di PT KSC (lewat tagihan dari ${PO.number})`);
  const s0 = await saldoSemua();
  const vb1 = await buatTagihan("KB4-GMM-001", 100);
  const adv1 = await bayarLebih(vb1, 500000);
  if (!adv1) return;
  log(`  [API] kas uang muka ${adv1.number} ${rp(adv1.amount)}; jurnal ${await jurnal(adv1.journal_entry_id)} (PT belum pindah → 1-1400)`);
  const s1 = await saldoSemua();
  log(`  [API] saldo: 1-1400 ${rp(s0["1-1400"])} → ${rp(s1["1-1400"])}, 1-1410 ${rp(s1["1-1410"])}`);
  const vb2 = await buatTagihan("KB4-GMM-002", 50);
  let cb = JSON.parse(py(`print(json.dumps(db.contra_bons.find_one({"entity_id":"${ENT}","bills.bill_id":"${vb2.id}","status":{"$ne":"cancelled"}},{"_id":0,"id":1,"number":1,"status":1})))`));
  if (!cb) {
    const r = await api(FIN, "POST", "/contra-bons", { supplier_id: SUP.id, entity_id: ENT, bills: [{ bill_id: vb2.id }], notes: "Tangkapan KB4" });
    log(`  [API] POST /contra-bons (finance@, ${vb2.bill_number}): HTTP ${r.status} ${r.body.number || det(r)} status ${r.body.status}`);
    if (r.status !== 200) return;
    cb = r.body;
    const kr = await api(FIN, "GET", `/contra-bons/prepare?supplier_id=${SUP.id}&entity_id=${ENT}`);
    const tawaran = ((kr.body || {}).credits || kr.body.available_credits || {}).supplier_advances || [];
    log(`  [API] potongan uang muka yang ditawarkan kontrabon: ${JSON.stringify(tawaran).slice(0, 300)}`);
    const d = await api(FIN, "POST", `/contra-bons/${cb.id}/deductions`, { kind: "supplier_advance", ref_id: adv1.id, amount: 200000,
      reason_code: "supplier_advance", note: "Potong sebagian uang muka" });
    log(`  [API] POST /contra-bons/${cb.number}/deductions supplier_advance ${rp(200000)} dari ${adv1.number}: HTTP ${d.status} ` +
      `${d.status === 200 ? `potongan ${(d.body.deductions || []).length}, net ${rp((d.body.totals || {}).net_payable)}, status ${d.body.status}` : det(d)}`);
  }
  simpan({ vb1, vb2, adv1: { id: adv1.id, number: adv1.number }, cb: { id: cb.id, number: cb.number } });
  const pv = (await api(FIN, "GET", `/uang-muka-pemasok/pindah/${ENT}/pratinjau`)).body;
  log(`  [API] pratinjau: baris ${(pv.baris || []).map((b) => `${b.nama} kas ${rp(b.dari_kas)} dipotong ${rp(b.dipotong_terjurnal)} kasus ${rp(b.dari_kasus)} refund ${rp(b.refund_kasus)} sisa ${rp(b.sisa)}`).join("; ")}; ` +
    `total ${rp(pv.total)}; penahan ${JSON.stringify((pv.penahan || []).map((x) => x.kalimat))}; bisa_siapkan ${pv.bisa_siapkan}`);
}

// ═══ umt — Kas Kecil › Uang muka terbuka ═════════════════════════════════════════════════════════════════════════
async function umt(browser, nama, judul) {
  const { c, p } = await sesi(browser, FIN);
  log(`${judul} Finance — Kas Kecil › chip Uang muka terbuka`);
  await view(p, "petty-cash", 7000);
  await tid(p, "pc-bagian-uang-muka-terbuka").click();
  await tid(p, "umt-accounts").waitFor({ timeout: 20000 }).catch(() => {});
  await sleep(2500);
  log(`  chip: "${await teks(tid(p, "pc-bagian"))}"; mode "${await teks(tid(p, "umt-mode"))}"`);
  log(`  akun: "${await teks(tid(p, "umt-accounts"))}"`);
  log(`  karyawan: "${await teks(tid(p, "umt-sec-employee"))}"`);
  log(`  pemasok: "${await teks(tid(p, "umt-sec-supplier"))}"`);
  await shot(p, nama, true);
  const um = (await api(FIN, "GET", `/uang-muka/terbuka?entity_id=${ENT}`)).body;
  log(`  [API] GET /uang-muka/terbuka: akun ${JSON.stringify((um.akun || um.accounts || []).map((a) => ({ akun: a.akun, saldo: a.saldo, daftar: a.daftar ?? a.jumlah_daftar, selisih: a.selisih, ket: a.keterangan })))}`);
  await c.close();
}
const umt1 = (b) => umt(b, "14_uang_muka_terbuka_sebelum_pindah", "UMT1");

// ═══ pum1 — pratinjau, penahan, siapkan ══════════════════════════════════════════════════════════════════════════
async function pum1(browser) {
  const { cb } = muat();
  const { c, p } = await sesi(browser, FIN);
  log("PUM1 Finance — Kas & Bank › Pindah saldo uang muka pemasok (KSC)");
  await view(p, "uang-muka-pemasok", 9000);
  const cbs = JSON.parse(py(`print(json.dumps(db.contra_bons.find_one({"id":"${cb.id}"},{"_id":0,"status":1})))`)) || {};
  if (cbs.status !== "cancelled") {
    log(`  mode "${await teks(tid(p, "pum-mode"))}"; alasan Siapkan mati "${await teks(tid(p, "pum-prepare-why"))}"; Siapkan nonaktif ${await tid(p, "pum-prepare").isDisabled().catch(() => "?")}`);
    log(`  penahan: "${await teks(tid(p, "pum-holds"))}"`);
    log(`  pemasok: "${await teks(tid(p, "pum-sec-suppliers"))}"`);
    await shot(p, "15_pindah_saldo_pratinjau_penahan_kontrabon", true);
    const x = await api(FIN, "POST", `/contra-bons/${cb.id}/cancel`, { reason_code: "supplier_advance", note: "Dibatalkan dulu: potongan uang muka diputus sesudah pindah saldo" });
    log(`  [API] POST /contra-bons/${cb.number}/cancel (finance@): HTTP ${x.status} ${x.body.status || det(x)}`);
    await tid(p, "pum-refresh").click();
    await sleep(4000);
  }
  log(`  mode "${await teks(tid(p, "pum-mode"))}"; Siapkan nonaktif ${await tid(p, "pum-prepare").isDisabled().catch(() => "?")}; penahan ${await tid(p, "pum-holds").count() ? "MASIH ADA" : "tidak ada"}`);
  log(`  pemasok: "${await teks(tid(p, "pum-sec-suppliers"))}"`);
  log(`  akun: "${await teks(tid(p, "pum-sec-accounts"))}"`);
  log(`  jurnal: "${await teks(tid(p, "pum-sec-journal"))}"`);
  log(`  peringatan: "${await teks(tid(p, "pum-warnings"))}"`);
  await shot(p, "16_pindah_saldo_pratinjau_siap", true);
  const pv = (await api(FIN, "GET", `/uang-muka-pemasok/pindah/${ENT}/pratinjau`)).body;
  log(`  [API] pratinjau: total ${rp(pv.total)}, saldo 1-1400 ${rp(pv.saldo_1_1400)}, PD terbuka ${rp(pv.pd_terbuka)}, akun ${pv.akun_1_1400} → ${pv.akun_pemasok}, ` +
    `rencana jurnal ${JSON.stringify(pv.baris_jurnal)}, sidik ${pv.sidik}, peringatan ${JSON.stringify(pv.peringatan)}, bisa_siapkan ${pv.bisa_siapkan}`);
  if (!pv.usulan) {
    await tid(p, "pum-prepare").click();
    await tid(p, "pum-prepare-confirm-confirm").waitFor({ timeout: 10000 });
    await sleep(700);
    log(`  konfirmasi Siapkan: "${await teks(tid(p, "pum-prepare-confirm-message"))}"`);
    await shot(p, "17_siapkan_konfirmasi");
    const tunggu = p.waitForResponse((r) => r.url().includes(`/uang-muka-pemasok/pindah/${ENT}/siapkan`), { timeout: 30000 });
    await tid(p, "pum-prepare-confirm-confirm").click();
    const r = await tunggu;
    const u = await r.json().catch(() => ({}));
    await sleep(4000);
    log(`  [API] POST siapkan: HTTP ${r.status()} ${u.id} status ${u.status} total ${rp(u.total)} sidik ${u.sidik} disiapkan_oleh ${u.disiapkan_oleh}`);
    simpan({ usulan: { id: u.id, label: u.label } });
  }
  const { usulan } = muat();
  log(`  baris usulan: "${await teks(tid(p, `pum-proposal-${usulan.id}`))}"`);
  log(`  Setujui nonaktif ${await tid(p, `pum-approve-${usulan.id}`).isDisabled().catch(() => "?")}; kalimat "${await teks(tid(p, `pum-approve-why-${usulan.id}`))}"; ` +
    `Siapkan nonaktif ${await tid(p, "pum-prepare").isDisabled().catch(() => "?")} "${await teks(tid(p, "pum-prepare-why"))}"`);
  await tid(p, "pum-sec-proposal").scrollIntoViewIfNeeded().catch(() => {});
  await shot(p, "18_usulan_menunggu_setujui_mati_penyiap");
  const pv2 = (await api(FIN, "GET", `/uang-muka-pemasok/pindah/${ENT}/pratinjau`)).body;
  log(`  [API] usulan.kontrol untuk finance@: ${JSON.stringify((pv2.usulan || {}).kontrol || {})}`);
  const st = await api(FIN, "POST", `/uang-muka-pemasok/pindah/${usulan.id}/setujui`, { sidik: pv2.sidik });
  log(`  [API] POST setujui oleh penyiap (finance@): HTTP ${st.status} "${det(st)}"`);
  await c.close();
}

// ═══ inbox — Pusat Persetujuan ════════════════════════════════════════════════════════════════════════════════════
async function inbox(browser) {
  const { c, p } = await sesi(browser, MGR);
  log("INBOX Penyetuju (manager@) — Persetujuan › Pusat Persetujuan");
  await view(p, "approval-inbox", 9000);
  const chip = tid(p, "approval-inbox-backlog-pindah_uang_muka_pemasok");
  if (await chip.count()) {
    await chip.scrollIntoViewIfNeeded();
    log(`  antrean: "${await teks(chip)}", title "${await chip.getAttribute("title")}"`);
    await shot(p, "19_pusat_persetujuan_antrean_pindah_saldo");
    await chip.click();
    await sleep(6000);
    log(`  klik antrean → ${p.url().replace(BASE, "")}`);
  } else {
    log(`  TEMUAN/GALAT: antrean approval-inbox-backlog-pindah_uang_muka_pemasok tidak tampil`);
    await shot(p, "19_pusat_persetujuan_tanpa_antrean");
  }
  const bl = await api(MGR, "GET", `/approvals/backlog?entity_id=${ENT}`);
  const q = bl.status === 200 ? ((bl.body.items || bl.body.queues || []).find((x) => x.key === "pindah_uang_muka_pemasok") || {}) : {};
  log(`  [API] GET /approvals/backlog: HTTP ${bl.status} "${q.label || "-"}" ${q.count ?? "-"} view ${q.view || ""}`);
  await c.close();
}

// ═══ pum2 — setujui ═══════════════════════════════════════════════════════════════════════════════════════════════
async function pum2(browser) {
  const { usulan } = muat();
  const s0 = await saldoSemua();
  const { c, p } = await sesi(browser, MGR);
  log(`PUM2 Penyetuju (manager@) — Setujui ${usulan.label}`);
  await view(p, "uang-muka-pemasok", 9000);
  const btn = tid(p, `pum-approve-${usulan.id}`);
  await btn.waitFor({ timeout: 15000 });
  log(`  Setujui aktif ${!(await btn.isDisabled())}; kalimat "${await teks(tid(p, `pum-approve-why-${usulan.id}`))}"`);
  await btn.click();
  await tid(p, "pum-approve-form").waitFor({ timeout: 10000 });
  await tid(p, "pum-approve-summary").waitFor({ timeout: 15000 }).catch(() => {});
  await sleep(1500);
  log(`  pop-up: "${await teks(tid(p, "pum-approve-summary"))}"; tombol nonaktif ${await tid(p, "pum-approve-submit").isDisabled()}`);
  await shot(p, "20_setujui_popup_hitung_ulang");
  const tunggu = p.waitForResponse((r) => r.url().includes(`/uang-muka-pemasok/pindah/${usulan.id}/setujui`), { timeout: 60000 });
  await tid(p, "pum-approve-submit").click();
  const r = await tunggu;
  const h = await r.json().catch(() => ({}));
  await sleep(5000);
  log(`  [API] POST setujui (manager@): HTTP ${r.status()} status ${h.status} total_dipindah ${rp(h.total_dipindah)} disetujui_oleh ${h.disetujui_oleh}; ` +
    `jurnal ${h.journal_entry_id || h.je_id || ""} ${h.journal_number || h.je_number || ""}`);
  const jid = h.journal_entry_id || h.je_id || JSON.parse(py(`print(json.dumps((db.journal_entries.find_one({"entity_id":"${ENT}","source_type":"pindah_uang_muka_pemasok"},{"_id":0,"id":1}) or {}).get("id","")))`));
  log(`  [API] jurnal reklas: ${await jurnal(jid)}`);
  const s1 = await saldoSemua();
  log(`  [API] saldo: 1-1400 ${rp(s0["1-1400"])} → ${rp(s1["1-1400"])}, 1-1410 ${rp(s0["1-1410"])} → ${rp(s1["1-1410"])}`);
  const md = py(`print(json.dumps(list(db.system_settings.find({"scope":{"$regex":"uang_muka|supplier_adv"}},{"_id":0}))))`);
  const pv = (await api(FIN, "GET", `/uang-muka-pemasok/pindah/${ENT}/pratinjau`)).body;
  log(`  [API] pratinjau sesudah: aktif ${pv.aktif} sejak ${pv.aktif_sejak}; saldo akun pemasok ${rp(pv.saldo_akun_pemasok)} = buku pembantu ${rp(pv.total)}; ` +
    `bisa_siapkan ${pv.bisa_siapkan} "${pv.alasan}"; penanda ${md.slice(0, 300)}`);
  log(`  layar: mode "${await teks(tid(p, "pum-mode"))}"; pemeriksa "${await teks(tid(p, "pum-active-ok"))}${await teks(tid(p, "pum-active-check"))}"; ` +
    `usulan "${await teks(tid(p, `pum-proposal-${usulan.id}`))}"`);
  await shot(p, "21_pindah_saldo_disetujui_pt_pindah", true);
  await c.close();
}

// Potret ulang 21 (layar sesudah disetujui) dari posisi gulir atas — tanpa aksi.
async function pum2b(browser) {
  const { c, p } = await sesi(browser, MGR);
  log("PUM2b Penyetuju (manager@) — potret ulang layar Pindah saldo sesudah disetujui (potret 21 pertama tergulir)");
  await view(p, "uang-muka-pemasok", 9000);
  log(`  layar: mode "${await teks(tid(p, "pum-mode"))}"; pemeriksa "${await teks(tid(p, "pum-active-ok"))}"`);
  await shot(p, "21_pindah_saldo_disetujui_pt_pindah", true);
  await c.close();
}

// ═══ sesudah — uang muka baru ke 1-1410 ═══════════════════════════════════════════════════════════════════════════
async function sesudah(browser) {
  const { vb2 } = muat();
  log("SESUDAH API — uang muka pemasok baru sesudah PT pindah");
  const s0 = await saldoSemua();
  const adv2 = await bayarLebih(vb2, 100000);
  if (adv2) {
    log(`  [API] kas uang muka ${adv2.number} ${rp(adv2.amount)}; jurnal ${await jurnal(adv2.journal_entry_id)}`);
    const s1 = await saldoSemua();
    log(`  [API] saldo: 1-1400 ${rp(s0["1-1400"])} → ${rp(s1["1-1400"])}, 1-1410 ${rp(s0["1-1410"])} → ${rp(s1["1-1410"])}`);
    simpan({ adv2: { id: adv2.id, number: adv2.number } });
  }
  await umt(browser, "22_uang_muka_terbuka_sesudah_pindah", "UMT2");
}

// ═══ tutup — daftar periksa tutup buku ═══════════════════════════════════════════════════════════════════════════
async function tutup(browser) {
  const { c, p } = await sesi(browser, MGR);
  log("TUTUP Manajer (manager@) — Tutup Buku › Pratinjau → daftar periksa");
  await view(p, "closing", 8000);
  await tid(p, "closing-preview-btn").click();
  await tid(p, "closing-check-uang_muka_cocok").waitFor({ timeout: 30000 }).catch(() => {});
  await sleep(3000);
  const b = tid(p, "closing-check-uang_muka_cocok");
  log(`  butir: "${await teks(b)}"; status "${await teks(tid(p, "closing-check-uang_muka_cocok-status"))}"; nilai "${await teks(tid(p, "closing-check-uang_muka_cocok-value"))}"`);
  if (await b.count()) await shotEl(tid(p, "closing-checklist"), "23_tutup_buku_butir_uang_muka_cocok");
  else await shot(p, "23_tutup_buku_tanpa_butir");
  const bulan = new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 7);
  const r = await api(MGR, "GET", `/finance/closing/checklist?period_type=month&period_key=${bulan}&entity_id=${ENT}`);
  const it = ((r.body || {}).items || []).find((x) => x.key === "uang_muka_cocok") || {};
  log(`  [API] GET /finance/closing/checklist ${bulan}: HTTP ${r.status} uang_muka_cocok status ${it.status} value ${it.value} ` +
    `masalah ${JSON.stringify((it.rincian || {}).masalah)} pd_lewat ${JSON.stringify((it.rincian || {}).pd_lewat_tenggat)} detail "${it.detail}"`);
  await c.close();
}

// ═══ cek ════════════════════════════════════════════════════════════════════════════════════════════════════════
async function cek() {
  const d = muat();
  log("CEK — ringkasan akhir PT KSC");
  const s = await saldoSemua();
  log(`  awal:  ${ringAkun(d.saldo_awal || {})}`);
  log(`  akhir: ${ringAkun(s)}`);
  for (const k of ["A", "B", "C", "D"]) if (d[k]) log(`  ${pdRing(await pdApi(d[k].id))}`);
  const um = (await api(FIN, "GET", `/uang-muka/terbuka?entity_id=${ENT}`)).body;
  log(`  uang muka terbuka: ${JSON.stringify(um).slice(0, 900)}`);
}

let EMP_X = { name: "Slamet Riyadi" }, EMP_Y = { name: "Agus Setiawan" }, SUP = { name: "CV Grey Mandiri Majalaya" }, PO = {};
let BCA = "", KAS_TOKO = "";
function siapkanId() {
  const r = JSON.parse(py(`b=lambda n: (db.bank_accounts.find_one({"name":n,"entity_id":"${ENT}"},{"_id":0,"id":1}) or {}).get("id","")
e=lambda n: (db.hr_employees.find_one({"name":n,"entity_id":"${ENT}","status":"active"},{"_id":0,"id":1}) or {}).get("id","")
s=(db.suppliers.find_one({"name":"${SUP.name}"},{"_id":0,"id":1}) or {}).get("id","")
po=db.purchase_orders.find_one({"entity_id":"${ENT}","supplier_id":s},{"_id":0,"id":1,"po_number":1,"items":1}) or {}
it=(po.get("items") or [{}])[0]
print(json.dumps({"bca":b("BCA Operasional KSC"),"kas_toko":b("Kas Toko KSC"),"x":e("${EMP_X.name}"),"y":e("${EMP_Y.name}"),"sup":s,"po":po.get("id",""),"po_number":po.get("po_number",""),"prod":it.get("product_id",""),"price":it.get("price",0)}))`));
  if (Object.values(r).some((v) => !v)) throw new Error(`id data acuan tidak lengkap: ${JSON.stringify(r)}`);
  BCA = r.bca; KAS_TOKO = r.kas_toko; EMP_X.id = r.x; EMP_Y.id = r.y; SUP.id = r.sup;
  PO = { id: r.po, number: r.po_number, product_id: r.prod, price: r.price };
  log(`[data acuan] BCA ${BCA} · Kas Toko KSC ${KAS_TOKO} · X ${EMP_X.name} ${EMP_X.id} · Y ${EMP_Y.name} ${EMP_Y.id} · ${SUP.name} ${SUP.id} · ${PO.number} ${PO.id} (${PO.product_id} @ ${rp(PO.price)})`);
}
const FASE = { awal, pd1, pd2, batal, tenggat, pemasok, umt1, pum1, inbox, pum2, pum2b, sesudah, tutup, cek };
(async () => {
  const pilih = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(FASE);
  siapkanId();
  const browser = await chromium.launch();
  for (const f of pilih) {
    log(`── fase ${f} (${new Date().toISOString()})`);
    try { await FASE[f](browser); } catch (e) { log(`  GALAT fase ${f}: ${e.message.slice(0, 400)}`); break; }
  }
  await browser.close();
})();
