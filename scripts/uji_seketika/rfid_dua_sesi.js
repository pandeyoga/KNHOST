// DS-T19 — uji dua sesi "data seketika" untuk RFID (spec §13; rencana Task 19 Step 1). Dijalankan di image kn-uji-pw:1
// lewat `bash scripts/uji_seketika/jalankan_rfid_docker.sh` (runner itu menyiapkan & membersihkan data uji per id).
//
// Data uji (`rfid_data_uji.py siapkan`): gudang uji bersama di situs Rancamalang, perangkat gerbang OUT bertanda uji
// (profil V2 + kunci), satu roll uji untuk job cetak — semua ber-penanda UJI_DS_RFID. Tidak ada dokumen nyata diikat.
// Pelaku: A = admin@ (API, PT ent_ksc) dan perangkat uji (jalur reader, X-Device-Key); B = manager@ (PT aktif ent_ksc,
// tiga halaman); C = warehouse.rancamalang@ (gudang Rancamalang, PT aktif = PT bawaannya, BUKAN ent_ksc).
// Langkah (masing-masing `OK <ms>` atau `GAGAL <alasan>`; waktu = jawaban simpan/close diterima → layar berubah;
// tanpa page.reload di dalam langkah; polling layar disinkronkan, dan GET yang membawa perubahan dicatat sumbernya —
// muat sinyal (berangkat sesudah sinyal rfid terpantau) atau polling; polling = GAGAL):
//   R1 simulasi ERP (A, skenario `empty`) → baris lintasan baru di Operasi U300 B DAN C (PT lain, gudang bersama).
//   R2 lintasan reader (perangkat uji, `reversed_with_rolls` + EPC asing → KUNING) → kasus baru di Antrean periksa B;
//      baris lintasan baru di Operasi U300 B dan C.
//   R3 job cetak (A, label QR roll uji) → baris job baru di Antrean Printer B.
//   R4 lonceng PT lain: kontrol — To-do PT aktif C untuk C → lonceng C naik; lalu To-do PT ent_ksc untuk C → selama
//      3 dtk C tidak meminta /api/notifications* dan angka lonceng tetap (layar RFID C di tab yang sama `anyEntity`).
// Hasil: <KN_HASIL>/rfid_dua_sesi.json. To-do & notifikasinya dibersihkan di sini; sisanya oleh `rfid_data_uji.py bersihkan`.
"use strict";
const { chromium } = require("playwright");
const fs = require("fs");
const net = require("net");
const path = require("path");
const { execFile, execFileSync } = require("child_process");

const BASE = process.env.KN_BASE || "http://localhost:3000";
const API = process.env.KN_API || "http://localhost:8001/api";                     // lewat penerus port
const API_LANGSUNG = process.env.KN_API_LANGSUNG || "http://kn-dev-backend-1:8001/api"; // helper Python & SSE
const PASS = process.env.KN_PASS || "demo12345";
const HASIL = process.env.KN_HASIL || "/hasil";
const DATA = JSON.parse(fs.readFileSync(process.env.KN_DATA || path.join(HASIL, "rfid_data_uji.json"), "utf8"));
const PT = DATA.pt;                                                                  // ent_ksc
const AKUN = {
  A: process.env.KN_AKUN_A || "admin@kainnusantara.id",
  B: process.env.KN_AKUN_B || "manager@kainnusantara.id",
  C: process.env.KN_AKUN_C || "warehouse.rancamalang@kainnusantara.id",
};
const TANDA = `${DATA.tanda} DS-T19 — abaikan`;
const BATAS_MS = 2000;            // spec §2/§13: ≤ 2 dtk
const JENDELA_PT_MS = 3000;
const TUNGGU_MAKS_MS = 15000;
const SENYAP_RFID_MS = 6000;      // > jarak pemuat berat U300 (5 dtk): tidak ada muat sinyal tertunda saat A menulis
const LINTASAN_PY = path.join(__dirname, "rfid_lintasan.py");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (s) => console.log(s);
const hasil = { mulai: new Date().toISOString(), base: BASE, data: { ...DATA, device: { ...DATA.device, key: "(rahasia uji)" } },
  langkah: [], sinyal: [], data_uji: { todo: [] }, bersih: [], catatan: [] };

function teruskanPort() {
  const peta = (process.env.KN_TERUSKAN || "").split(",").map((x) => x.trim()).filter(Boolean);
  return Promise.all(peta.map((p) => new Promise((resolve, reject) => {
    const [lokal, tujuan] = p.split("=");
    const [host, port] = tujuan.split(":");
    const srv = net.createServer((c) => {
      const s = net.connect(Number(port), host);
      c.pipe(s); s.pipe(c);
      const tutup = () => { c.destroy(); s.destroy(); };
      c.on("error", tutup); s.on("error", tutup); c.on("close", tutup); s.on("close", tutup);
    });
    srv.on("error", reject);
    srv.listen(Number(lokal), "127.0.0.1", () => { log(`teruskan 127.0.0.1:${lokal} → ${host}:${port}`); resolve(srv); });
  })));
}

async function panggil(tok, method, p, body, entity, headers = {}) {
  const h = { "Content-Type": "application/json", ...headers };
  if (tok) h.Authorization = `Bearer ${tok}`;
  if (entity) h["X-Entity-Id"] = entity;
  const r = await fetch(API + p, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
  const txt = await r.text();
  let data; try { data = txt ? JSON.parse(txt) : {}; } catch (_) { data = txt; }
  if (!r.ok) throw new Error(`${method} ${p} → ${r.status}: ${JSON.stringify(data).slice(0, 300)}`);
  return data;
}
const masukApi = async (email) => { const d = await panggil(null, "POST", "/auth/login", { email, password: PASS }); return { token: d.token, user: d.user }; };

function mongo(js) {
  const out = execFileSync("mongosh", [process.env.KN_MONGO_URL || "mongodb://mongo:27017/test_database", "--quiet", "--eval",
    `JSON.stringify((()=>{${js}})())`]).toString().trim();
  return JSON.parse(out || "null");
}

function py(args) {   // helper lintasan reader (jam epoch kontainer yang sama dengan peramban)
  return new Promise((resolve, reject) => {
    execFile("python3", [LINTASAN_PY, "--data", process.env.KN_DATA || path.join(HASIL, "rfid_data_uji.json"),
      "--api", API_LANGSUNG, ...args], { timeout: 120000 }, (err, stdout, stderr) => {
      const baris = String(stdout || "").trim().split("\n").pop();
      try { resolve(JSON.parse(baris)); } catch (_) { reject(new Error(`rfid_lintasan.py: ${err ? err.message : ""} ${stderr}`.slice(0, 400))); }
    });
  });
}

// ── Pemantau sinyal (SSE admin, topik rfid + notifications): urutan & jenis sinyal per langkah ────────────────────
function pantauSinyal(token) {
  const st = { ev: [], ctrl: new AbortController(), siap: false };
  (async () => {
    try {
      const r = await fetch(`${API_LANGSUNG}/live?topics=rfid,notifications`, { headers: { Authorization: `Bearer ${token}` }, signal: st.ctrl.signal });
      st.siap = r.ok;
      const dec = new TextDecoder(); let sisa = ""; let jenis = null;
      for await (const chunk of r.body) {
        sisa += dec.decode(chunk, { stream: true });
        let i;
        while ((i = sisa.indexOf("\n")) >= 0) {
          const baris = sisa.slice(0, i); sisa = sisa.slice(i + 1);
          if (baris.startsWith("event: ")) jenis = baris.slice(7).trim();
          else if (baris.startsWith("data: ") && jenis === "change") {
            try { const d = JSON.parse(baris.slice(6)); st.ev.push({ t: Date.now(), seq: d.seq, kind: d.kind, topics: d.topics, exact: d.exact, entity_ids: d.entity_ids, ids: d.ids }); } catch (_) { /* abaikan */ }
          } else if (!baris) jenis = null;
        }
      }
    } catch (e) { if (e.name !== "AbortError") hasil.catatan.push(`pemantau sinyal: ${e.message}`); }
  })();
  return st;
}
const sinyalRfidTerakhir = (mon) => { const r = mon.ev.filter((e) => (e.topics || []).includes("rfid")); return r.length ? r[r.length - 1].t : 0; };

// ── Sesi & halaman peramban ──────────────────────────────────────────────────────────────────────────────────────
async function pantauHalaman(page, nama) {
  const s = { nama, page, req: [], tertunda: 0, terakhir: Date.now(), nav: 0, galat: [] };
  const api = (r) => r.url().includes("/api/") && !/\/api\/live(\?|$)/.test(r.url());
  page.on("request", (r) => {
    if (!r.url().includes("/api/")) return;
    s.req.push({ t: Date.now(), m: r.method(), u: r.url().replace(/^https?:\/\/[^/]+/, "") });
    if (api(r)) { s.tertunda += 1; s.terakhir = Date.now(); }
  });
  const selesai = (r) => { if (api(r)) { s.tertunda = Math.max(0, s.tertunda - 1); s.terakhir = Date.now(); } };
  page.on("requestfinished", selesai);
  page.on("requestfailed", selesai);
  page.on("framenavigated", (f) => { if (f === page.mainFrame()) s.nav += 1; });
  page.on("pageerror", (e) => s.galat.push(String(e.message || e).slice(0, 200)));
  page.setDefaultTimeout(30000);
  page.setDefaultNavigationTimeout(120000);
  return s;
}

async function masukPeramban(browser, email) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "id-ID", timezoneId: "Asia/Jakarta" });
  const page = await ctx.newPage();
  const s = await pantauHalaman(page, email);
  await page.goto(BASE + "/");
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(PASS);
  await page.getByTestId("login-submit-button").click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 60000 });
  return { ctx, s };
}

async function tungguLangsung(s, ms = 30000) {
  await s.page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="live-status"]');
    return el && el.getAttribute("data-status") === "live";
  }, null, { timeout: ms, polling: 100 });
}
async function tenang(s, diam = 1500, maks = 30000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maks) {
    if (s.tertunda === 0 && Date.now() - s.terakhir >= diam) return;
    await sleep(100);
  }
  hasil.catatan.push(`${s.nama}: tidak tenang dalam ${maks} ms (tertunda ${s.tertunda})`);
}

const idBaris = (awalan) => [...document.querySelectorAll(`tr[data-testid^="${awalan}"]`)]
  .map((e) => e.getAttribute("data-testid").slice(awalan.length));
const cekBaruAda = ([awalan, lama]) => {
  const ada = [...document.querySelectorAll(`tr[data-testid^="${awalan}"]`)].map((e) => e.getAttribute("data-testid").slice(awalan.length));
  return ada.some((id) => !lama.includes(id)) ? Date.now() : false;
};

async function bukaGerbang(s, tab) {
  await s.page.goto(`${BASE}/?view=cs-rfid-gate`);
  await s.page.getByTestId("rfid-gate-view").waitFor();
  await s.page.getByTestId(`gate-tab-${tab}`).click();
  if (tab === "ops") {
    await s.page.locator('[data-testid="u300-passages"], [data-testid="u300-passages-empty"]').first().waitFor({ timeout: 60000 });
  } else {
    await s.page.waitForFunction(() => document.querySelector('[data-testid="gate-review-list"]')
      || /Tidak ada lintasan yang perlu diperiksa/.test((document.querySelector('[data-testid="gate-review-queue"]') || {}).innerText || ""),
    null, { timeout: 60000 });
  }
  await tungguLangsung(s);
  await tenang(s);
}
async function bukaPrinter(s) {
  await s.page.goto(`${BASE}/?view=cs-rfid-tags`);
  await s.page.getByTestId("rfid-tab-printers").click();
  await s.page.getByTestId("printer-queue-panel").waitFor({ timeout: 60000 });
  await s.page.getByTestId("printer-jobs").waitFor({ timeout: 60000 });
  await tungguLangsung(s);
  await tenang(s);
}

// GET polling = GET berpola tanpa sinyal `rfid` (pemantau SSE admin; layar menerima sinyal umum & PT-nya bersamaan) dalam
// JENDELA_SINYAL_MS sebelumnya. Muat sinyal berangkat ±600 ms (jeda gabung klien) sesudah sinyal pertama, susulan sesudah
// muat sebelumnya selesai; polling (U300 10 dtk, antrean periksa 30 dtk, `setTimeout` sesudah muat selesai) tidak terikat sinyal.
const JENDELA_SINYAL_MS = 2500;
let MON = null;
const sinyalSebelum = (t) => (MON ? MON.ev.filter((e) => (e.topics || []).includes("rfid") && t - e.t >= 0 && t - e.t <= JENDELA_SINYAL_MS) : []);
const muatPolling = (r) => sinyalSebelum(r.t).length === 0;

// Sinkron polling: polling berikutnya di tiap halaman (polling terakhir + periode; muat sinyal tidak dihitung) ≥ `jarak`
// ms lagi, dan tidak ada sinyal `rfid` selama SENYAP_RFID_MS (jarak pemuat berat 5 dtk sudah lewat).
async function sinkronPolling(daftar, mon, jarak = 4000, maks = 40000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maks) {
    const now = Date.now();
    const ok = daftar.every(({ s, pola, periode }) => {
      const rs = s.req.filter((r) => r.m === "GET" && pola.test(r.u) && muatPolling(r));
      const akhir = rs.length ? rs[rs.length - 1].t : now;
      return akhir + periode - now >= jarak;
    }) && now - sinyalRfidTerakhir(mon) >= SENYAP_RFID_MS && daftar.every(({ s }) => s.tertunda === 0);
    if (ok) return Date.now() - t0;
    await sleep(100);
  }
  hasil.catatan.push(`sinkron polling tidak tercapai dalam ${maks} ms`);
  return null;
}

// Satu aksi, beberapa layar: penunggu dipasang di semua halaman DULU, lalu aksi; waktu = deteksi − jawaban.
async function ukurBanyak(target, aksi) {
  const nav0 = target.map((x) => x.s.nav);
  const tunggu = target.map((x) => x.s.page.waitForFunction(x.cek, x.arg, { polling: 25, timeout: TUNGGU_MAKS_MS + 10000 })
    .then((h) => h.jsonValue(), (e) => ({ galat: String(e.message || e).split("\n")[0] })));
  await sleep(50);
  const tKirim = Date.now();
  const { jawab, tJawab: tj } = await aksi();
  const tJawab = tj || Date.now();
  const sinyal0 = hasil.sinyal.length;
  const v = await Promise.all(tunggu.map((p) => Promise.race([p, sleep(TUNGGU_MAKS_MS).then(() => ({ galat: `tidak berubah dalam ${TUNGGU_MAKS_MS} ms` }))])));
  await sleep(1500);
  return target.map((x, i) => {
    const out = { layar: x.nama, jawab, simpan_ms: tJawab - tKirim, tJawab, muat_ulang: x.s.nav - nav0[i], sinyal0,
      permintaan_layar: x.s.req.filter((r) => r.t >= tJawab - 200 && !/\/api\/live(\?|$)/.test(r.u))
        .map((r) => `${r.t - tJawab} ${r.m} ${r.u.split("?")[0]}`) };
    if (typeof v[i] === "number") out.ms = v[i] - tJawab; else out.galat = v[i].galat;
    if (x.pola && typeof v[i] === "number") {   // GET pemuat: GET berpola terakhir yang berangkat sebelum layar berubah
      const g = x.s.req.filter((r) => r.m === "GET" && x.pola.test(r.u) && r.t <= v[i]).pop();
      const sb = g ? sinyalSebelum(g.t) : [];
      out.pemuat = g ? { ms: g.t - tJawab, sumber: sb.length ? `sinyal (${g.t - sb[0].t} ms sesudah sinyal rfid pertama)`
        : (x.tanpaPolling ? "sinyal? (layar tanpa polling, tidak ada sinyal rfid terpantau)" : "polling") } : { sumber: "tidak terlihat" };
    }
    return out;
  });
}

function catat(no, nama, ok, ms, info, rinci = {}) {
  log(`[${no}] ${nama}: ${ok ? `OK ${ms}` : `GAGAL ${info}`}${ok && info ? ` (${info})` : ""}`);
  hasil.langkah.push({ no, nama, ok, ms, info, ...rinci });
}
function nilai(no, nama, u, info) {
  if (u.muat_ulang) return catat(no, nama, false, u.ms, `halaman dimuat ulang ${u.muat_ulang}× di tengah langkah`, u);
  if (u.ms === undefined) return catat(no, nama, false, null, u.galat, u);
  if (u.ms > BATAS_MS) return catat(no, nama, false, u.ms, `${u.ms} ms > ${BATAS_MS} ms`, u);
  if (u.pemuat && !String(u.pemuat.sumber).startsWith("sinyal")) {
    return catat(no, nama, false, u.ms, `layar berubah lewat ${u.pemuat.sumber}, bukan sinyal`, u);
  }
  return catat(no, nama, true, u.ms, info, u);
}
const sinyalSejak = (mon, t0, t1) => mon.ev.filter((e) => e.t >= t0 && e.t <= t1)
  .map((e) => ({ ms: e.t - t0, kind: e.kind || "(permintaan)", topics: e.topics.join(","), exact: e.exact, entity_ids: e.entity_ids }));

const angkaLonceng = (s) => s.page.evaluate(() => {
  const el = document.querySelector('[data-testid="notif-badge"]');
  const t = el ? el.textContent.trim() : "0";
  return t === "99+" ? 100 : (parseInt(t, 10) || 0);
});
const cekLonceng = (n0) => {
  const el = document.querySelector('[data-testid="notif-badge"]');
  const t = el ? el.textContent.trim() : "0";
  return (t === "99+" ? 100 : (parseInt(t, 10) || 0)) > n0 ? Date.now() : false;
};

async function telemetri() {
  const r = await py(["telemetri"]);
  if (r.status !== 200) hasil.catatan.push(`telemetri perangkat uji ${r.status}: ${JSON.stringify(r.body).slice(0, 200)}`);
  return r;
}

async function main() {
  fs.mkdirSync(HASIL, { recursive: true });
  const srv = await teruskanPort();
  const A = await masukApi(AKUN.A);
  const C_api = await masukApi(AKUN.C);
  const dev = DATA.device.id;
  const cInfo = mongo(`return db.users.findOne({email:${JSON.stringify(AKUN.C)}},{_id:0,id:1,home_entity_id:1,allowed_entity_ids:1,location_site_ids:1})`);
  hasil.catatan.push(`C: ${JSON.stringify(cInfo)}`);
  const mon = pantauSinyal(A.token);
  MON = mon;
  await telemetri();                       // sebelum layar U300 dibuka: aturan kesehatan tidak aktif (tanpa notifikasi)
  let detak = setInterval(() => { telemetri().catch((e) => hasil.catatan.push(`telemetri: ${e.message}`)); }, 45000);
  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const ctxs = [];
  try {
    const B = await masukPeramban(browser, AKUN.B); ctxs.push(B.ctx);
    const C = await masukPeramban(browser, AKUN.C); ctxs.push(C.ctx);
    const B1 = B.s; B1.nama = "B·U300";
    const B2 = await pantauHalaman(await B.ctx.newPage(), "B·periksa");
    const B3 = await pantauHalaman(await B.ctx.newPage(), "B·printer");
    const C1 = C.s; C1.nama = "C·U300";
    await bukaGerbang(B1, "ops"); await bukaGerbang(B2, "review"); await bukaPrinter(B3); await bukaGerbang(C1, "ops");
    const ptB = await B1.page.evaluate(() => localStorage.getItem("kn_entity"));
    const ptC = await C1.page.evaluate(() => localStorage.getItem("kn_entity"));
    hasil.catatan.push(`PT aktif B=${ptB}, C=${ptC}; visibilityState B1=${await B1.page.evaluate(() => document.visibilityState)}`);
    if (ptC === PT) throw new Error(`PT aktif C ${ptC} sama dengan PT pelaku — uji PT lain tidak bermakna`);
    const opsPola = new RegExp(`^/api/rfid/v2/ops/devices/${dev}(\\?|$)`);
    const u300 = (s) => ({ s, pola: opsPola, periode: 10000 });
    log(`siap: B (PT ${ptB}) U300/periksa/printer, C (PT ${ptC}) U300; pemantau sinyal ${mon.siap ? "tersambung" : "?"}`);

    // R1 — simulasi ERP oleh A
    await sinkronPolling([u300(B1), u300(C1)], mon);
    const lamaB1 = await B1.page.evaluate(idBaris, "u300-passage-"); const lamaC1 = await C1.page.evaluate(idBaris, "u300-passage-");
    const r1 = await ukurBanyak([
      { s: B1, nama: "B U300", cek: cekBaruAda, arg: ["u300-passage-", lamaB1], pola: opsPola },
      { s: C1, nama: "C U300 (PT lain)", cek: cekBaruAda, arg: ["u300-passage-", lamaC1], pola: opsPola },
    ], async () => {
      const r = await panggil(A.token, "POST", `/rfid/v2/ops/devices/${dev}/simulate`, { scenario: "empty" }, PT);
      return { jawab: { local_passage_id: r.passages[0].local_passage_id, verdict: r.passages[0].decision.verdict } };
    });
    const id1 = r1[0].jawab.local_passage_id;
    hasil.sinyal.push({ langkah: "R1", sinyal: sinyalSejak(mon, r1[0].tJawab - 3000, r1[0].tJawab + 3000) });
    for (const [k, u] of [["R1a", r1[0]], ["R1b", r1[1]]]) {
      const baru = await (k === "R1a" ? B1 : C1).page.evaluate(idBaris, "u300-passage-");
      if (u.ms !== undefined && !baru.includes(id1)) catat(k, `simulasi ERP → ${u.layar}`, false, u.ms, `baris baru bukan ${id1}`, u);
      else nilai(k, `simulasi ERP → ${u.layar}`, u, `lintasan ${id1} (${u.jawab.verdict}) muncul`);
    }

    // R2 — lintasan reader KUNING (kasus antrean periksa)
    const RE_KASUS = /^\/api\/rfid\/v2\/ops\/reviews(\?|$)/;
    await sinkronPolling([u300(B1), u300(C1), { s: B2, pola: RE_KASUS, periode: 30000 }], mon);
    const lonceng0B = await angkaLonceng(B1); const lonceng0C = await angkaLonceng(C1);
    const lamaKasus = await B2.page.evaluate(idBaris, "gate-review-row-");
    const lB1 = await B1.page.evaluate(idBaris, "u300-passage-"); const lC1 = await C1.page.evaluate(idBaris, "u300-passage-");
    const r2 = await ukurBanyak([
      { s: B2, nama: "B Antrean periksa", cek: cekBaruAda, arg: ["gate-review-row-", lamaKasus], pola: RE_KASUS },
      { s: B1, nama: "B U300", cek: cekBaruAda, arg: ["u300-passage-", lB1], pola: opsPola },
      { s: C1, nama: "C U300 (PT lain)", cek: cekBaruAda, arg: ["u300-passage-", lC1], pola: opsPola },
    ], async () => {
      const r = await py(["lintasan", "--skenario", "reversed_with_rolls", "--epc-asing"]);
      if (r.galat) throw new Error(r.galat);
      return { jawab: { local_passage_id: r.local_passage_id, verdict: r.verdict, reason_codes: r.reason_codes }, tJawab: r.t_close_ms };
    });
    hasil.sinyal.push({ langkah: "R2", sinyal: sinyalSejak(mon, r2[0].tJawab - 3000, r2[0].tJawab + 3000) });
    nilai("R2a", `lintasan reader ${r2[0].jawab.verdict} → ${r2[0].layar}`, r2[0], `kasus baru muncul (${(r2[0].jawab.reason_codes || []).join(",")})`);
    nilai("R2b", `lintasan reader → ${r2[1].layar}`, r2[1], `lintasan ${r2[1].jawab.local_passage_id} muncul`);
    nilai("R2c", `lintasan reader → ${r2[2].layar}`, r2[2], `lintasan ${r2[2].jawab.local_passage_id} muncul`);
    hasil.catatan.push(`lonceng sesudah R2 (notifikasi kasus gerbang peran warehouse_admin/manager, tanpa PT): `
      + `B ${lonceng0B} → ${await angkaLonceng(B1)}, C ${lonceng0C} → ${await angkaLonceng(C1)}`);

    // R3 — job cetak → antrean printer B
    await tenang(B3, 2000);
    const lamaJob = await B3.page.evaluate(idBaris, "printer-job-");
    const r3 = await ukurBanyak([{ s: B3, nama: "B Antrean Printer", cek: cekBaruAda, arg: ["printer-job-", lamaJob],
      pola: /^\/api\/rfid\/printers\/queue(\?|$)/, tanpaPolling: true }], async () => {
      const j = await panggil(A.token, "POST", "/rfid/print-jobs", { roll_ids: [DATA.roll_cetak], kind: "qr_label", source: DATA.tanda }, PT);
      hasil.data_uji.job_cetak = j.id;
      return { jawab: { job_id: j.id, job_number: j.job_number, owner_entity_id: j.owner_entity_id } };
    });
    hasil.sinyal.push({ langkah: "R3", sinyal: sinyalSejak(mon, r3[0].tJawab - 3000, r3[0].tJawab + 3000) });
    const jobBaru = (await B3.page.evaluate(idBaris, "printer-job-")).filter((x) => !lamaJob.includes(x));
    if (r3[0].ms !== undefined && !jobBaru.includes(r3[0].jawab.job_id)) catat("R3", "job cetak → B Antrean Printer", false, r3[0].ms, `baris baru bukan ${r3[0].jawab.job_id}`, r3[0]);
    else nilai("R3", "job cetak → B Antrean Printer", r3[0], `${r3[0].jawab.job_number} muncul`);

    // R4 — lonceng C (PT aktif bukan ent_ksc)
    await tenang(C1, 2000);
    const n0 = await angkaLonceng(C1);
    if (n0 >= 99) throw new Error(`lonceng C sudah ${n0} (99+)`);
    const buatTodo = async (ent, label) => {
      const t = await panggil(A.token, "POST", "/todo/tasks", { title: `${TANDA} (${label})`, assignee_id: cInfo.id, entity_id: ent }, ent);
      hasil.data_uji.todo.push({ id: t.id, entity_id: ent, assignee_id: cInfo.id });
      return t;
    };
    const k4 = await ukurBanyak([{ s: C1, nama: "C lonceng", cek: cekLonceng, arg: n0 }], async () => ({ jawab: { todo: (await buatTodo(ptC, `lonceng C, PT ${ptC}`)).id } }));
    nilai("R4a", `kontrol: notifikasi PT ${ptC} → lonceng C`, k4[0], `lonceng C ${n0} → ${await angkaLonceng(C1)}`);
    await tenang(C1, 2000);
    const n1 = await angkaLonceng(C1);
    const notifC = (rs) => rs.filter((r) => r.m === "GET" && /^\/api\/notifications/.test(r.u));
    const q0 = Date.now(); await sleep(JENDELA_PT_MS); const kontrolDiam = notifC(C1.req.filter((r) => r.t >= q0)).length;
    const tKirim = Date.now();
    const t2 = await buatTodo(PT, `lonceng C, PT ${PT}`);
    const tJawab = Date.now();
    await sleep(JENDELA_PT_MS);
    const n2 = await angkaLonceng(C1);
    const minta = notifC(C1.req.filter((r) => r.t >= tKirim && r.t <= tJawab + JENDELA_PT_MS));
    const ntf = mongo(`return db.notifications.find({ref:${JSON.stringify(`todo:${t2.id}:${cInfo.id}`)}},{_id:0,id:1,entity_id:1,recipient_user:1}).toArray()`);
    const hitungKsc = (await panggil(C_api.token, "GET", "/notifications/unread-count", undefined, PT)).count;
    const hitungAktif = (await panggil(C_api.token, "GET", "/notifications/unread-count", undefined, ptC)).count;
    hasil.sinyal.push({ langkah: "R4", sinyal: sinyalSejak(mon, tKirim - 1000, tJawab + JENDELA_PT_MS) });
    const rinci = { kontrol_diam: kontrolDiam, permintaan_notifikasi_c: minta, lonceng: [n1, n2], notifikasi: ntf,
      unread_c_api: { [PT]: hitungKsc, [ptC]: hitungAktif }, simpan_ms: tJawab - tKirim };
    const info = `0 GET /api/notifications* dari C dalam ${JENDELA_PT_MS} ms, lonceng tetap ${n1}; notifikasi ${ntf.map((x) => `${x.id} PT ${x.entity_id}`).join(",")} ada (API C dengan PT ${PT}: ${hitungKsc} belum dibaca, PT ${ptC}: ${hitungAktif})`;
    if (!ntf.length) catat("R4b", `notifikasi PT ${PT} → lonceng C (PT ${ptC})`, false, null, "notifikasi To-do tidak terbentuk", rinci);
    else if (kontrolDiam) catat("R4b", `notifikasi PT ${PT} → lonceng C (PT ${ptC})`, false, null, `C meminta notifikasi ${kontrolDiam}× tanpa tulisan (kontrol diam)`, rinci);
    else if (minta.length || n2 !== n1) catat("R4b", `notifikasi PT ${PT} → lonceng C (PT ${ptC})`, false, null, `C meminta ${minta.length}×, lonceng ${n1} → ${n2}`, rinci);
    else catat("R4b", `notifikasi PT ${PT} → lonceng C (PT ${ptC})`, true, 0, info, rinci);

    for (const s of [B1, B2, B3, C1]) hasil.catatan.push(`${s.nama}: ${s.nav} navigasi bingkai utama, galat halaman ${s.galat.length}${s.galat.length ? ": " + s.galat.slice(0, 3).join(" | ") : ""}`);
  } catch (e) {
    hasil.catatan.push(`galat: ${String(e.message || e).split("\n")[0]}`);
    log(`GALAT ${String(e.message || e).split("\n")[0]}`);
    for (const [i, c] of ctxs.entries()) for (const [j, p] of c.pages().entries()) { try { await p.screenshot({ path: path.join(HASIL, `rfid-galat-${i}-${j}.png`) }); } catch (_) { /* abaikan */ } }
  } finally {
    clearInterval(detak); detak = null;
    await bersihkan(A, C_api, ctxs);
    mon.ctrl.abort();
    await browser.close();
    srv.forEach((x) => x.close());
  }
  hasil.selesai = new Date().toISOString();
  hasil.ok = hasil.langkah.length >= 8 && hasil.langkah.every((l) => l.ok);
  fs.writeFileSync(path.join(HASIL, "rfid_dua_sesi.json"), JSON.stringify(hasil, null, 2));
  log(`${hasil.ok ? "LULUS" : "TIDAK LULUS"} — ${hasil.langkah.filter((l) => l.ok).length}/${hasil.langkah.length} langkah OK`);
  process.exitCode = hasil.ok ? 0 : 1;
}

// To-do (batal lewat API) + notifikasinya (hapus per id); sesi dikeluarkan. Data RFID: `rfid_data_uji.py bersihkan`.
async function bersihkan(A, C_api, ctxs) {
  const catatB = (s) => { hasil.bersih.push(s); log(`  bersih: ${s}`); };
  for (const t of hasil.data_uji.todo) {
    try { const r = await panggil(A.token, "POST", `/todo/tasks/${t.id}/batal`, { alasan: TANDA }, t.entity_id); catatB(`To-do ${t.id} → ${r.status}`); } catch (e) { catatB(`GAGAL batal To-do ${t.id}: ${e.message}`); }
    const ids = mongo(`return db.notifications.find({ref:${JSON.stringify(`todo:${t.id}:${t.assignee_id}`)}},{_id:0,id:1}).toArray().map(x=>x.id)`);
    if (ids.length) catatB(`notifikasi To-do dihapus per id: ${ids.join(", ")} (${mongo(`return db.notifications.deleteMany({id:{$in:${JSON.stringify(ids)}}}).deletedCount`)})`);
  }
  for (const c of ctxs) for (const p of c.pages()) {
    try { const tok = await p.evaluate(() => localStorage.getItem("kn_token")); if (tok) await panggil(tok, "POST", "/auth/logout", {}); break; } catch (_) { /* tutup */ }
  }
  for (const x of [A, C_api]) { try { await panggil(x.token, "POST", "/auth/logout", {}); } catch (_) { /* abaikan */ } }
}

main().catch((e) => { console.error(e); process.exitCode = 2; });
