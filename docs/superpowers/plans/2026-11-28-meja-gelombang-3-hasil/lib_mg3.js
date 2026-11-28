// Pustaka bersama tangkap_mg3.js — API, login, pembantu layar. (Bukan skrip yang dijalankan sendiri.)
const fs = require("fs");
const DIR = __dirname;
const OUT = DIR + "/tangkapan";
fs.mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:3000";
const API = "http://localhost:8001/api";
const LOGF = DIR + "/tangkap_mg3_log.txt";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const satu = (s) => String(s || "").replace(/\s+/g, " ").trim();
const rp = (x) => "Rp " + Number(x || 0).toLocaleString("id-ID", { maximumFractionDigits: 2 });
function log(s) { console.log(s); fs.appendFileSync(LOGF, s + "\n"); }
const em = (u) => `${u}@kainnusantara.id`;
const tid = (p, id) => p.locator(`[data-testid="${id}"]`);
const clean = (p) => p.evaluate(() => document.querySelectorAll("iframe#webpack-dev-server-client-overlay").forEach((e) => e.remove())).catch(() => {});

// ── API ──
const TOK = {};
let nKunci = 0;
async function api(email, method, path, body, ent = "ent_ksc") {
  if (!TOK[email]) {
    TOK[email] = (await fetch(API + "/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password: "demo12345" }) }).then((r) => r.json())).token;
  }
  const h = { Authorization: "Bearer " + TOK[email], "X-Entity-Id": ent, "Content-Type": "application/json" };
  if (method !== "GET") h["Idempotency-Key"] = `mg3-${Date.now()}-${++nKunci}`;
  const r = await fetch(API + path, { method, headers: h, body: body ? JSON.stringify(body) : undefined });
  const t = await r.text(); let b; try { b = JSON.parse(t); } catch { b = t; }
  return { status: r.status, body: b };
}
const det = (r) => (r.body && r.body.detail ? (typeof r.body.detail === "string" ? r.body.detail : JSON.stringify(r.body.detail)) : String(r.body).slice(0, 300));

// ── Layar ──
async function login(page, email) {
  await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
  await page.waitForSelector('[data-testid="login-email-input"]', { timeout: 120000 });
  await page.fill('[data-testid="login-email-input"]', email);
  await page.fill('[data-testid="login-password-input"]', "demo12345");
  await page.click('[data-testid="login-submit-button"]');
  await sleep(4500);
}
async function sesi(browser, email) {
  const c = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await c.newPage();
  const galat = [];
  p.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/api/")) galat.push(`${r.status()} ${r.request().method()} ${r.url().replace(API, "")}`); });
  p.on("pageerror", (e) => galat.push("pageerror " + String(e.message).slice(0, 200)));
  p._galat = galat;
  await login(p, email);
  return { c, p };
}
async function view(page, v, ent = "ent_ksc", wait = 6500) {
  await page.goto(`${BASE}/?view=${v}&entity=${ent}`, { waitUntil: "domcontentloaded" });
  await sleep(wait);
  await clean(page);
}
async function shot(page, name) {
  await clean(page);
  await sleep(500);
  await page.screenshot({ path: `${OUT}/${name}.jpg`, type: "jpeg", quality: 80 });
  log(`  potret ${name}.jpg`);
}
async function teks(loc) { return satu(await loc.innerText({ timeout: 5000 }).catch(() => "")); }
/** Baris antrean `queueId` di meja berawalan `p` yang memuat teks `pola`; mengembalikan locator baris (atau null). */
async function baris(page, p, queueId, pola) {
  const q = tid(page, `${p}-queue-${queueId}`);
  if (!(await q.count())) return null;
  const rows = q.locator(`[data-testid^="${p}-row-"]`).filter({ hasText: pola });
  return (await rows.count()) ? rows.first() : null;
}
/** Buka pop-up rincian sebuah baris (klik tombol nomor). */
async function bukaBaris(page, p, queueId, pola) {
  const r = await baris(page, p, queueId, pola);
  if (!r) return null;
  try { await r.locator(`[data-testid^="${p}-number-"]`).first().click({ timeout: 4000 }); }
  catch (e) {
    log(`  TEMUAN: tombol nomor baris tidak bisa diklik (nomor dokumen kosong; judul menutupinya) — dibuka lewat klik pada baris`);
    await r.locator(`[data-testid^="${p}-title-"]`).first().click();
  }
  await sleep(2500);
  return r;
}
/** Ukuran huruf terkecil (px) di dalam dialog yang terbuka + teks Inggris yang mencolok. */
async function periksaDialog(page, label) {
  const dlg = page.locator('[role="dialog"]').last();
  if (!(await dlg.count())) { log(`  [periksa ${label}] tidak ada dialog terbuka`); return; }
  const r = await dlg.evaluate((el) => {
    const kecil = {};
    el.querySelectorAll("*").forEach((n) => {
      if (!n.childNodes) return;
      const adaTeks = [...n.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim());
      if (!adaTeks) return;
      const fs = parseFloat(getComputedStyle(n).fontSize);
      if (fs < 12) kecil[n.textContent.trim().slice(0, 40)] = fs;
    });
    return { kecil, teks: el.innerText.replace(/\s+/g, " ").slice(0, 700) };
  }).catch(() => null);
  if (!r) return;
  const k = Object.entries(r.kecil);
  log(`  [periksa ${label}] huruf < 12px: ${k.length ? k.slice(0, 6).map(([t, f]) => `"${t}"=${f}px`).join("; ") : "tidak ada"}`);
  log(`  [teks ${label}] ${r.teks}`);
}
async function tutupDialog(page) {
  for (let i = 0; i < 3; i++) {
    if (!(await page.locator('[role="dialog"]').count())) break;
    await page.keyboard.press("Escape"); await sleep(600);
  }
}
async function galatBaru(page, label, dari) {
  const baru = page._galat.slice(dari);
  if (baru.length) log(`  [galat jaringan ${label}] ${baru.join(" | ")}`);
  return page._galat.length;
}
module.exports = { api, det, login, sesi, view, shot, teks, baris, bukaBaris, periksaDialog, tutupDialog, galatBaru, tid, sleep, satu, rp, log, em, clean, OUT, BASE, API, DIR };
