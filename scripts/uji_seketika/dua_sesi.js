// DS-T14 (tahap 1a) — uji dua sesi "data seketika": perubahan orang lain tampil di layar lain ≤ 2 dtk tanpa muat ulang
// (spec docs/superpowers/specs/2026-12-08-data-seketika-design.md §2, §8-5). Dijalankan di image kn-uji-pw:1 lewat
// `bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh` (runner itu juga menjalankan restart backend di host).
//
// Pelaku: A = admin@ (menyimpan lewat API web, seperti layar lain yang menyimpan), B = manager@ (peramban 1),
// C = akun yang HANYA ditugaskan di PT `ent_kanda` (peramban 2; bawaan warehouse.soreang@, akun benih).
// Langkah — masing-masing mencetak `OK <ms>` atau `GAGAL <alasan>`; tidak ada page.reload di dalam langkah terukur.
// Waktu = dari jawaban simpan A diterima sampai layar B berubah (spec §2).
//   1 notifikasi — A menugaskan To-do ke B → angka lonceng B bertambah ≤ 2000 ms.
//   2 transfer   — B di Operasi Gudang › Transfer; A membuat transfer PT ent_ksc (POST /api/transfers) → baris baru di B.
//   3 restart    — `docker compose -f docker-compose.dev.yml restart backend` (runner host, diminta lewat berkas
//                  <KN_HASIL>/minta_restart) → penanda B "Menyambung ulang…" lalu "Langsung" ≤ 38 dtk SEJAK BACKEND
//                  MENJAWAB LAGI (putusan 15: satu jeda sambung ulang 30 dtk ±20 % + resolusi probe; total sejak restart
//                  dicetak sebagai informasi). 3b: langkah 2 diulang SESUDAH muat ulang resync ("Langsung" → GET
//                  /api/transfers) selesai, supaya baris baru di B terbukti datang dari sinyal tulisan A.
//   4 PT lain    — C di layar Transfer; A membatalkan transfer ent_ksc → C tidak meminta GET /api/transfers selama 3 dtk
//                  (kontrol: baris yang sama berubah di B, jadi sinyalnya memang terkirim).
// Data uji dicatat id-nya dan dibersihkan di akhir: transfer & To-do dibatalkan lewat API (roll dilepas), notifikasi
// To-do dihapus per id (tidak ada API hapus) supaya angka lonceng B kembali. Hasil: <KN_HASIL>/dua_sesi.json.
"use strict";
const { chromium } = require("playwright");
const fs = require("fs");
const net = require("net");
const path = require("path");
const { execFileSync } = require("child_process");

const BASE = process.env.KN_BASE || "http://localhost:3000";
const API = process.env.KN_API || "http://localhost:8001/api";
const PASS = process.env.KN_PASS || "demo12345";
const HASIL = process.env.KN_HASIL || path.join(__dirname, "..", "..", ".work", "uji_seketika");
const PT = process.env.KN_PT || "ent_ksc";              // PT tempat A menulis
const PT_C = process.env.KN_PT_C || "ent_kanda";        // satu-satunya PT akun C
const AKUN = {
  A: process.env.KN_AKUN_A || "admin@kainnusantara.id",
  B: process.env.KN_AKUN_B || "manager@kainnusantara.id",
  C: process.env.KN_AKUN_C || "warehouse.soreang@kainnusantara.id",
};
const GUDANG_ASAL = process.env.KN_GUDANG_ASAL || "wh_jakarta";          // roll ent_ksc tersedia
const GUDANG_TUJUAN = process.env.KN_GUDANG_TUJUAN || "wh_0045169e8151"; // Rancamalang · Transit (bersama, tanpa aturan)
const TANDA = "UJI DS-T14 data seketika — abaikan";

const BATAS_MS = 2000;            // spec §2: ≤ 2 dtk
// Putusan 15 (ulasan akhir B4): "Langsung" ≤ 30 dtk × 1,2 (jeda sambung ulang terpanjang ±20 %) + 2 dtk resolusi probe,
// diukur dari backend menjawab lagi (`live.t − tNaik`), bukan dari restart diminta (start backend dev 30–45 dtk).
const BATAS_SAMBUNG_MS = 38000;
const TUNGGU_RESYNC_MS = 10000;   // batas menunggu GET resync sesudah "Langsung" (normalnya ±600 ms)
const JENDELA_PT_MS = 3000;       // putusan 3: C tidak meminta ulang dalam 3 dtk
const TUNGGU_MAKS_MS = 15000;     // lebih dari ini = layar tidak berubah sama sekali

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (s) => console.log(s);
const hasil = { mulai: new Date().toISOString(), base: BASE, api: API, langkah: [], data_uji: {}, bersih: [], catatan: [] };

// Peramban di kontainer melihat frontend & backend di localhost (dev server menolak Host asing; bundel memanggil
// REACT_APP_BACKEND_URL). KN_TERUSKAN="3000=kn-uji-frontend:3000,8063=kn-dev-backend-1:8001,…".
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

async function panggil(tok, method, p, body, entity) {
  const headers = { "Content-Type": "application/json" };
  if (tok) headers.Authorization = `Bearer ${tok}`;
  if (entity) headers["X-Entity-Id"] = entity;
  const kirim = () => fetch(API + p, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  // Sesudah restart backend, soket keep-alive lama (diputus penerus port) bisa gagal sekali: GET diulang satu kali.
  const r = await kirim().catch((e) => { if (method === "GET") return kirim(); throw e; });
  const txt = await r.text();
  let data; try { data = txt ? JSON.parse(txt) : {}; } catch (_) { data = txt; }
  if (!r.ok) throw new Error(`${method} ${p} → ${r.status}: ${JSON.stringify(data).slice(0, 300)}`);
  return data;
}

async function masukApi(email) {
  const d = await panggil(null, "POST", "/auth/login", { email, password: PASS });
  return { token: d.token, user: d.user };
}

function mongo(js) {
  const url = process.env.KN_MONGO_URL || "mongodb://mongo:27017/test_database";
  const out = execFileSync("mongosh", [url, "--quiet", "--eval", `JSON.stringify((()=>{${js}})())`]).toString().trim();
  return JSON.parse(out || "null");
}

// ── Sesi peramban ──────────────────────────────────────────────────────────────────────────────────────────────────
async function bukaSesi(browser, nama, email) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "id-ID", timezoneId: "Asia/Jakarta" });
  const page = await ctx.newPage();
  page.setDefaultTimeout(30000);
  page.setDefaultNavigationTimeout(120000);   // muatan pertama dev server (bundel ±14 MB) bisa lama
  const s = { nama, email, ctx, page, req: [], tertunda: 0, terakhir: Date.now(), nav: 0, galat: [] };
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
  // Pencatat penanda koneksi: setiap perubahan data-status `live-status` dicatat dengan jamnya (tidak ada yang terlewat).
  await ctx.addInitScript(() => {
    window.__knLive = [];
    let lalu = null;
    const cek = () => {
      const el = document.querySelector('[data-testid="live-status"]');
      const st = el ? el.getAttribute("data-status") : "none";
      if (st !== lalu) { lalu = st; window.__knLive.push({ st, teks: el ? el.textContent : "", t: Date.now() }); }
    };
    new MutationObserver(cek).observe(document, { subtree: true, childList: true, attributes: true,
      attributeFilter: ["data-status"], characterData: true });
  });
  await page.goto(BASE + "/");
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(PASS);
  await page.getByTestId("login-submit-button").click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="login-submit-button"]'), null, { timeout: 60000 });
  return s;
}

const statusPenanda = (s) => s.page.evaluate(() => {
  const el = document.querySelector('[data-testid="live-status"]');
  return el ? { st: el.getAttribute("data-status"), teks: el.textContent } : { st: "none", teks: "" };
});

async function tungguLangsung(s, ms = 30000) {
  await s.page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="live-status"]');
    return el && el.getAttribute("data-status") === "live";
  }, null, { timeout: ms, polling: 100 });
}

// Tenang = tidak ada permintaan /api/ (selain aliran /api/live) yang tertunda dan tidak ada yang baru selama `diam` ms.
async function tenang(s, diam = 1500, maks = 30000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maks) {
    if (s.tertunda === 0 && Date.now() - s.terakhir >= diam) return;
    await sleep(100);
  }
  hasil.catatan.push(`${s.nama}: tidak tenang dalam ${maks} ms (tertunda ${s.tertunda})`);
}

async function bukaTransfer(s) {
  await s.page.goto(`${BASE}/?view=operations`);
  await s.page.getByTestId("wms-tab-transfer").click();
  await s.page.getByTestId("transfer-management-panel").waitFor();
  await s.page.getByTestId("transfer-list").waitFor();
  await s.page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="transfer-management-panel"]');
    return el && !el.innerText.includes("Memuat transfer");
  }, null, { timeout: 60000, polling: 100 });
  await tungguLangsung(s);
  await tenang(s);
}

// Satu langkah terukur: penunggu dipasang di halaman DULU, lalu A menyimpan; waktu = deteksi − jawaban simpan.
// `cek` berjalan di halaman (tiap 25 ms) dan mengembalikan Date.now() saat layar sudah berubah.
async function ukur(s, cek, arg, aksi) {
  const nav0 = s.nav;
  const tunggu = s.page.waitForFunction(cek, arg, { polling: 25, timeout: TUNGGU_MAKS_MS + 10000 })
    .then((h) => h.jsonValue(), (e) => ({ galat: String(e.message || e).split("\n")[0] }));
  await sleep(50);
  const tKirim = Date.now();
  const jawab = await aksi();
  const tJawab = Date.now();
  const v = await Promise.race([tunggu, sleep(TUNGGU_MAKS_MS).then(() => ({ galat: `tidak berubah dalam ${TUNGGU_MAKS_MS} ms` }))]);
  await sleep(1500);   // permintaan susulan di layar ini (anti-tujuan "badai permintaan"): dicatat, bukan dinilai
  const out = { jawab, simpan_ms: tJawab - tKirim, tJawab, muat_ulang: s.nav - nav0,
    permintaan_layar: s.req.filter((r) => r.t >= tJawab && !/\/api\/live(\?|$)/.test(r.u)).map((r) => `${r.m} ${r.u.split("?")[0]}`) };
  if (typeof v === "number") out.ms = v - tJawab;
  else out.galat = v.galat;
  return out;
}

function catat(no, nama, ok, ms, info, rinci = {}) {
  const baris = ok ? `OK ${ms}` : `GAGAL ${info}`;
  log(`[${no}] ${nama}: ${baris}${ok && info ? ` (${info})` : ""}`);
  hasil.langkah.push({ no, nama, ok, ms, info, ...rinci });
}

function nilaiWaktu(no, nama, u, info) {
  if (u.muat_ulang) return catat(no, nama, false, u.ms, `halaman dimuat ulang ${u.muat_ulang}× di tengah langkah`, u);
  if (u.ms === undefined) return catat(no, nama, false, null, u.galat, u);
  if (u.ms > BATAS_MS) return catat(no, nama, false, u.ms, `${u.ms} ms > ${BATAS_MS} ms`, u);
  return catat(no, nama, true, u.ms, info, u);
}

// ── Langkah ──────────────────────────────────────────────────────────────────────────────────────────────────────────
const cekLonceng = (n0) => {
  const el = document.querySelector('[data-testid="notif-badge"]');
  const t = el ? el.textContent.trim() : "0";
  const n = t === "99+" ? 100 : (parseInt(t, 10) || 0);
  return n > n0 ? Date.now() : false;
};
const angkaLonceng = (s) => s.page.evaluate(() => {
  const el = document.querySelector('[data-testid="notif-badge"]');
  const t = el ? el.textContent.trim() : "0";
  return t === "99+" ? 100 : (parseInt(t, 10) || 0);
});
const cekTransferBaru = (lama) => {
  const ada = [...document.querySelectorAll('[data-testid^="transfer-code-"]')]
    .map((e) => e.getAttribute("data-testid").slice("transfer-code-".length));
  return ada.some((id) => !lama.includes(id)) ? Date.now() : false;
};
const idTransferDiLayar = (s) => s.page.evaluate(() => [...document.querySelectorAll('[data-testid^="transfer-code-"]')]
  .map((e) => e.getAttribute("data-testid").slice("transfer-code-".length)));

async function langkahNotifikasi(A, B, Bsesi) {
  const n0 = await angkaLonceng(Bsesi);
  if (n0 >= 99) return catat(1, "notifikasi", false, null, `lonceng B sudah ${n0} (99+), kenaikan tidak terlihat`);
  const u = await ukur(Bsesi, cekLonceng, n0, async () => {
    const t = await panggil(A.token, "POST", "/todo/tasks",
      { title: `${TANDA} (notifikasi)`, assignee_id: B.user.id, entity_id: PT }, PT);
    hasil.data_uji.todo = { id: t.id, assignee_id: B.user.id };
    return { todo_id: t.id };
  });
  const n1 = await angkaLonceng(Bsesi);
  nilaiWaktu(1, "notifikasi", u, `lonceng B ${n0} → ${n1}`);
}

async function langkahTransfer(no, nama, A, Bsesi, roll) {
  const lama = await idTransferDiLayar(Bsesi);
  const u = await ukur(Bsesi, cekTransferBaru, lama, async () => {
    const t = await panggil(A.token, "POST", "/transfers", {
      source_warehouse_id: GUDANG_ASAL, dest_warehouse_id: GUDANG_TUJUAN, notes: TANDA, requested_by: "Uji DS-T14",
      items: [{ product_id: roll.product_id, qty: 0, roll_ids: [roll.id] }],
    }, PT);
    (hasil.data_uji.transfer = hasil.data_uji.transfer || []).push({ id: t.id, code: t.code, entity_id: t.entity_id, roll: roll.id, status: t.status });
    return { transfer_id: t.id, code: t.code, entity_id: t.entity_id };
  });
  const baru = (await idTransferDiLayar(Bsesi)).filter((id) => !lama.includes(id));
  const id = u.jawab && u.jawab.transfer_id;
  if (u.ms !== undefined && !baru.includes(id)) {
    return catat(no, nama, false, u.ms, `baris baru di B bukan transfer yang dibuat (${baru.join(",")} ≠ ${id})`, u);
  }
  const sorot = id ? await Bsesi.page.evaluate((x) => {
    const el = document.querySelector(`[data-testid="transfer-card-${x}"]`);
    return Boolean(el && el.className && String(el.className).includes("kn-live-fresh"));
  }, id) : false;
  nilaiWaktu(no, nama, u, `${u.jawab ? u.jawab.code : "?"} muncul di B${sorot ? ", baris disorot" : ""}`);
  return id;
}

// Runner host memantau berkas minta_restart → `docker compose … restart backend` → menulis restart_selesai.
async function langkahRestart(Bsesi) {
  const idx0 = await Bsesi.page.evaluate(() => window.__knLive.length);
  const selesai = path.join(HASIL, "restart_selesai");
  for (const f of [selesai, path.join(HASIL, "restart_waktu")]) { try { fs.unlinkSync(f); } catch (_) { /* belum ada */ } }
  const t0 = Date.now();
  fs.writeFileSync(path.join(HASIL, "minta_restart"), String(t0));
  // pantau backend dari kontainer yang sama: kapan turun, kapan menjawab lagi
  let tTurun = null; let tNaik = null; let tRunner = null; let kodeRunner = null;
  const batas = t0 + 120000;
  let log2 = [];
  while (Date.now() < batas) {
    let ok = false;
    try { ok = (await fetch(API + "/", { signal: AbortSignal.timeout(1000) })).ok; } catch (_) { ok = false; }
    const now = Date.now();
    if (!ok && tTurun === null) tTurun = now;
    if (ok && tTurun !== null && tNaik === null) tNaik = now;
    if (tRunner === null && fs.existsSync(selesai)) { tRunner = now; kodeRunner = fs.readFileSync(selesai, "utf8").trim(); }
    log2 = await Bsesi.page.evaluate((i) => window.__knLive.slice(i), idx0);
    const ia = log2.findIndex((x) => x.st === "connecting");
    if (ia >= 0 && log2.slice(ia + 1).some((x) => x.st === "live") && tNaik !== null) break;
    await sleep(250);
  }
  const iConn = log2.findIndex((x) => x.st === "connecting");
  const conn = iConn >= 0 ? log2[iConn] : null;
  const live = conn ? log2.slice(iConn + 1).find((x) => x.st === "live") : null;
  const rinci = { t0_iso: new Date(t0).toISOString(), transisi: log2.map((x) => ({ st: x.st, teks: x.teks, ms: x.t - t0 })),
    runner_ms: tRunner && tRunner - t0, runner_kode: kodeRunner, backend_turun_ms: tTurun && tTurun - t0,
    backend_naik_ms: tNaik && tNaik - t0 };
  // Jam kontainer backend dari runner (`docker inspect`: proses lama berhenti, proses baru mulai) — jam VM Docker yang sama.
  try {
    const [henti, mulai] = fs.readFileSync(path.join(HASIL, "restart_waktu"), "utf8").trim().split(/\s+/);
    rinci.kontainer_berhenti_ms = Date.parse(henti) - t0;
    rinci.kontainer_mulai_ms = Date.parse(mulai) - t0;
  } catch (_) { /* runner lama tanpa restart_waktu */ }
  if (kodeRunner !== null && kodeRunner !== "0") return catat(3, "restart", false, null, `restart runner keluar ${kodeRunner}`, rinci);
  if (!conn) return catat(3, "restart", false, null, "penanda B tidak pernah \"Menyambung ulang…\"", rinci);
  if (!live) return catat(3, "restart", false, null, "penanda B tidak kembali \"Langsung\" dalam 120 dtk", rinci);
  const total = live.t - t0;   // informasi (putusan 15): bergantung pada lama start backend
  rinci.total_ms = total;
  const info = `"${conn.teks}" pada ${conn.t - t0} ms, "${live.teks}" pada ${total} ms; backend turun ${rinci.backend_turun_ms} ms, `
    + `kontainer berhenti ${rinci.kontainer_berhenti_ms} ms & mulai ${rinci.kontainer_mulai_ms} ms, `
    + `menjawab lagi ${rinci.backend_naik_ms} ms`;
  if (tNaik === null) {
    catat(3, "restart", false, null, `backend tidak terdeteksi menjawab lagi (${info})`, rinci);
    return live.t;
  }
  const ms = live.t - tNaik;   // dinilai: sejak backend siap
  if (ms > BATAS_SAMBUNG_MS) {
    catat(3, "restart", false, ms, `"Langsung" ${ms} ms sesudah backend menjawab > ${BATAS_SAMBUNG_MS} ms (${info})`, rinci);
  } else {
    catat(3, "restart", true, ms, `"Langsung" ${ms} ms sesudah backend menjawab (≤ ${BATAS_SAMBUNG_MS}); ${info}`, rinci);
  }
  return live.t;
}

// Sesudah "Langsung" klien memuat ulang layar (resync, digabung 600 ms). Langkah 3b baru menulis sesudah GET
// /api/transfers resync itu terlihat dan B tenang; tanpa ini baris baru bisa datang dari jawaban resync yang kebetulan
// membaca tulisan A (putaran lama 288–474 ms), bukan dari sinyal (ulasan akhir B4).
async function tungguResync(s, tLive) {
  const t0 = Date.now();
  while (Date.now() - t0 < TUNGGU_RESYNC_MS) {
    const r = s.req.find((x) => x.t >= tLive && x.m === "GET" && /^\/api\/transfers(\?|$)/.test(x.u));
    if (r) {
      await tenang(s);
      hasil.catatan.push(`${s.nama}: GET /api/transfers resync ${r.t - tLive} ms sesudah "Langsung"; 3b menulis sesudah B tenang`);
      return true;
    }
    await sleep(100);
  }
  hasil.catatan.push(`${s.nama}: GET /api/transfers resync tidak terlihat ${TUNGGU_RESYNC_MS} ms sesudah "Langsung"`);
  await sleep(1500);
  await tenang(s);
  return false;
}

async function langkahPtLain(A, Bsesi, Csesi, trf) {
  const ent = mongo(`return (db.users.findOne({email:${JSON.stringify(AKUN.C)}},{_id:0,allowed_entity_ids:1})||{}).allowed_entity_ids||[]`);
  if (ent.length !== 1 || ent[0] !== PT_C) return catat(4, "PT lain", false, null, `akun C ditugaskan di ${JSON.stringify(ent)}, bukan hanya ${PT_C}`);
  const st = await statusPenanda(Csesi);
  if (st.st !== "live") return catat(4, "PT lain", false, null, `penanda C "${st.teks}" (${st.st}), bukan "Langsung" — uji tidak bermakna`);
  const daftarC = (dari, sampai) => Csesi.req.filter((r) => r.t >= dari && r.t <= sampai);
  const transferC = (rs) => rs.filter((r) => r.m === "GET" && /^\/api\/transfers(\?|$)/.test(r.u));
  // kontrol diam: tanpa tulisan, C juga tidak meminta (tidak ada polling yang mengaburkan hitungan)
  const k0 = Date.now(); await sleep(JENDELA_PT_MS); const kontrolDiam = transferC(daftarC(k0, Date.now())).length;
  const teksBaris = (id) => { const el = document.querySelector(`[data-testid="transfer-card-${id}"]`); return el ? el.innerText : ""; };
  const sebelum = await Bsesi.page.evaluate(teksBaris, trf);
  const cekBerubah = ([id, t0]) => {
    const el = document.querySelector(`[data-testid="transfer-card-${id}"]`);
    return el && el.innerText !== t0 ? Date.now() : false;
  };
  const tMulai = Date.now();
  const u = await ukur(Bsesi, cekBerubah, [trf, sebelum], async () => {
    const t = await panggil(A.token, "DELETE", `/transfers/${trf}?reason=${encodeURIComponent(TANDA)}`, undefined, PT);
    const x = (hasil.data_uji.transfer || []).find((r) => r.id === trf); if (x) x.status = t.status;
    return { transfer_id: trf, status: t.status, entity_id: t.entity_id };
  });
  const sisa = u.tJawab + JENDELA_PT_MS - Date.now();
  if (sisa > 0) await sleep(sisa);
  const semua = daftarC(tMulai, u.tJawab + JENDELA_PT_MS);
  const n = transferC(semua).length;
  const rinci = { kontrol_diam_c: kontrolDiam, permintaan_c: semua, kontrol_b_ms: u.ms, kontrol_b_galat: u.galat, muat_ulang_c: 0 };
  const kontrolB = u.ms !== undefined ? `kontrol B berubah ${u.ms} ms` : `kontrol B: ${u.galat}`;
  if (kontrolDiam) return catat(4, "PT lain", false, null, `C meminta /api/transfers ${kontrolDiam}× tanpa tulisan apa pun (kontrol diam)`, rinci);
  if (n) return catat(4, "PT lain", false, null, `C meminta GET /api/transfers ${n}× dalam ${JENDELA_PT_MS} ms (${kontrolB})`, rinci);
  if (u.ms === undefined) return catat(4, "PT lain", false, 0, `C diam, tetapi ${kontrolB} — sinyal tidak terbukti terkirim`, rinci);
  return catat(4, "PT lain", true, 0, `0 permintaan GET /api/transfers dari C dalam ${JENDELA_PT_MS} ms, ${semua.length} permintaan /api/ lain; ${kontrolB}`, rinci);
}

// ── Bersih-bersih: hanya data yang dibuat uji ini, per id ──────────────────────────────────────────────────────────────
async function bersihkan(A, B, sesi) {
  const catatB = (s) => { hasil.bersih.push(s); log(`  bersih: ${s}`); };
  for (const t of hasil.data_uji.transfer || []) {
    if (t.status === "cancelled") { catatB(`transfer ${t.code} (${t.id}) sudah dibatalkan di langkah 4`); continue; }
    try {
      const r = await panggil(A.token, "DELETE", `/transfers/${t.id}?reason=${encodeURIComponent(TANDA)}`, undefined, PT);
      t.status = r.status; catatB(`transfer ${t.code} (${t.id}) dibatalkan → ${r.status}`);
    } catch (e) { catatB(`GAGAL membatalkan transfer ${t.id}: ${e.message}`); }
  }
  const rolls = (hasil.data_uji.transfer || []).map((t) => t.roll);
  if (rolls.length) {
    const st = mongo(`return db.inventory_rolls.find({id:{$in:${JSON.stringify(rolls)}}},{_id:0,id:1,status:1,reserved_ref:1}).toArray()`);
    catatB(`status roll sesudah batal: ${st.map((r) => `${r.id}=${r.status}${r.reserved_ref ? " (ref " + r.reserved_ref.id + ")" : ""}`).join(", ")}`);
  }
  const td = hasil.data_uji.todo;
  if (td) {
    try {
      const r = await panggil(A.token, "POST", `/todo/tasks/${td.id}/batal`, { alasan: TANDA }, PT);
      catatB(`To-do ${td.id} dibatalkan → ${r.status}`);
    } catch (e) { catatB(`GAGAL membatalkan To-do ${td.id}: ${e.message}`); }
    const notif = mongo(`return db.notifications.find({ref:${JSON.stringify(`todo:${td.id}:${td.assignee_id}`)}},{_id:0,id:1}).toArray().map(x=>x.id)`);
    hasil.data_uji.notifikasi = notif;
    if (notif.length) {
      const n = mongo(`return db.notifications.deleteMany({id:{$in:${JSON.stringify(notif)}}}).deletedCount`);
      catatB(`notifikasi To-do dihapus per id: ${notif.join(", ")} (${n} dokumen)`);
    }
  }
  try {
    const c = await panggil(B.token, "GET", "/notifications/unread-count", undefined, PT);
    catatB(`lonceng B (API, PT ${PT}) sesudah bersih: ${c.count} (awal ${hasil.data_uji.lonceng_b_awal})`);
  } catch (e) { catatB(`cek lonceng B gagal: ${e.message}`); }
  // keluarkan sesi yang dibuat uji ini (token API & token peramban)
  for (const s of sesi) {
    try {
      const tok = await s.page.evaluate(() => localStorage.getItem("kn_token"));
      if (tok) await panggil(tok, "POST", "/auth/logout", {});
    } catch (_) { /* sesi peramban sudah tutup */ }
  }
  for (const x of [A, B]) { try { await panggil(x.token, "POST", "/auth/logout", {}); } catch (_) { /* abaikan */ } }
}

async function main() {
  fs.mkdirSync(HASIL, { recursive: true });
  const srv = await teruskanPort();
  const A = await masukApi(AKUN.A);
  const B = await masukApi(AKUN.B);
  hasil.data_uji.lonceng_b_awal = (await panggil(B.token, "GET", "/notifications/unread-count", undefined, PT)).count;
  const rolls = mongo(`return db.inventory_rolls.find({owner_entity_id:${JSON.stringify(PT)},warehouse_id:${JSON.stringify(GUDANG_ASAL)},
    status:"available",length_reserved:{$not:{$gt:0}},active_movement:null,length_remaining:{$gt:0}},
    {_id:0,id:1,roll_no:1,product_id:1}).sort({roll_no:-1}).limit(2).toArray()`);
  if (rolls.length < 2) throw new Error(`roll ${PT} tersedia di ${GUDANG_ASAL} kurang dari 2`);
  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const sesi = [];
  try {
    const Bsesi = await bukaSesi(browser, "B", AKUN.B); sesi.push(Bsesi);
    await bukaTransfer(Bsesi);
    const vis = await Bsesi.page.evaluate(() => document.visibilityState);
    hasil.catatan.push(`B: penanda "${(await statusPenanda(Bsesi)).teks}", visibilityState=${vis}`);
    log(`B siap di Operasi Gudang › Transfer (penanda Langsung, ${vis})`);

    await langkahNotifikasi(A, B, Bsesi);
    await tenang(Bsesi);
    const trf1 = await langkahTransfer(2, "transfer", A, Bsesi, rolls[0]);
    await tenang(Bsesi);
    let tLive = null;
    if (process.env.KN_TANPA_RESTART === "1") catat(3, "restart", false, null, "dilewati (KN_TANPA_RESTART=1)");
    else tLive = await langkahRestart(Bsesi);
    if (tLive) await tungguResync(Bsesi, tLive);
    await tenang(Bsesi, 2000);
    await langkahTransfer("3b", "transfer sesudah restart", A, Bsesi, rolls[1]);
    await tenang(Bsesi);

    const Csesi = await bukaSesi(browser, "C", AKUN.C); sesi.push(Csesi);
    await bukaTransfer(Csesi);
    await tenang(Bsesi);
    if (trf1) await langkahPtLain(A, Bsesi, Csesi, trf1);
    else catat(4, "PT lain", false, null, "transfer langkah 2 tidak ada");
    for (const s of sesi) hasil.catatan.push(`${s.nama}: ${s.nav} navigasi bingkai utama total, galat halaman ${s.galat.length}`);
  } catch (e) {
    hasil.catatan.push(`galat: ${String(e.message || e).split("\n")[0]}`);
    log(`GALAT ${String(e.message || e).split("\n")[0]}`);
    for (const s of sesi) { try { await s.page.screenshot({ path: path.join(HASIL, `galat-${s.nama}.png`) }); } catch (_) { /* abaikan */ } }
  } finally {
    await bersihkan(A, B, sesi);
    await browser.close();
    srv.forEach((x) => x.close());
  }
  hasil.selesai = new Date().toISOString();
  hasil.ok = hasil.langkah.length >= 5 && hasil.langkah.every((l) => l.ok);
  fs.writeFileSync(path.join(HASIL, "dua_sesi.json"), JSON.stringify(hasil, null, 2));
  log(`${hasil.ok ? "LULUS" : "TIDAK LULUS"} — ${hasil.langkah.filter((l) => l.ok).length}/${hasil.langkah.length} langkah OK; `
    + `rincian ${path.join(HASIL, "dua_sesi.json")}`);
  process.exitCode = hasil.ok ? 0 : 1;
}

main().catch((e) => { console.error(e); process.exitCode = 2; });
