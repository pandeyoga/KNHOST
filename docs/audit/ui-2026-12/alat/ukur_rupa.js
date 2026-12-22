// Ukur RUPA YANG TAMPIL (computed style) tiap komponen di semua view × tab. Hanya klik tab; tidak mengubah data.
// node ukur_rupa.js <shard> <jumlah_shard> <lebar> <akun> <keluaran.json> [foto:0|1]
const fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const [, , SH, NS, LEBAR, AKUN, OUT, FOTO] = process.argv;
const BASE = "http://localhost:3000";
const views = JSON.parse(fs.readFileSync(path.join(__dirname, "views.json"))).filter((_, i) => i % +NS === +SH);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const PROFIL = () => {
  const root = document.querySelector("main") || document.body;
  const vis = (e) => { const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return false; const s = getComputedStyle(e); return s.visibility !== "hidden" && s.display !== "none" && +s.opacity > 0.05; };
  const px = (v) => Math.round(parseFloat(v) * 2) / 2;
  const txt = (e) => (e.innerText || "").trim().replace(/\s+/g, " ");
  const hex = (c) => { const m = c.match(/[\d.]+/g); if (!m) return c; if (m[3] === "0") return "-"; return "#" + m.slice(0, 3).map((x) => (+x | 0).toString(16).padStart(2, "0")).join(""); };
  const bg = (e) => hex(getComputedStyle(e).backgroundColor);
  const kasus = (e, s) => (s.textTransform === "uppercase" || (txt(e).length > 3 && txt(e) === txt(e).toUpperCase() && /[A-Z]{3}/.test(txt(e))) ? "BESAR" : "biasa");
  const at = (e) => (e.closest("[data-testid]") || {}).dataset?.testid || "";
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top + scrollY, r.width, r.height].map(Math.round); };
  const bord = (s) => (px(s.borderTopWidth) > 0 && s.borderTopStyle !== "none" ? hex(s.borderTopColor) : "-");
  const out = { th: [], tabel: [], lencana: [], kartu: [], tab: [], tombol: [], isian: [], judul: [], kosong: [] };
  // TABEL
  root.querySelectorAll("table").forEach((t) => {
    if (!vis(t)) return;
    const ths = [...t.querySelectorAll("thead th")].filter((h) => vis(h) && txt(h));
    const row = [...t.querySelectorAll("tbody tr")].find((r) => vis(r) && r.children.length > 1);
    const td = row && [...row.children].find((c) => txt(c));
    if (ths[0]) { const h = ths[0], s = getComputedStyle(h); let b = h; while (b && b !== t.parentElement && bg(b) === "-") b = b.parentElement;
      out.th.push({ f: `${px(s.fontSize)}px/${s.fontWeight}/${kasus(h, s)}/${hex(s.color)}`, pad: `${px(s.paddingTop)}x${px(s.paddingLeft)}`, bg: b ? bg(b) : "-", n: ths.length, c: t.className.slice(0, 60), at: at(t), box: box(t) }); }
    const s2 = td ? getComputedStyle(td) : null;
    out.tabel.push({ kepala: ths.length > 0, f: s2 ? `${px(s2.fontSize)}px` : "", pad: s2 ? `${px(s2.paddingTop)}x${px(s2.paddingLeft)}` : "", tinggi: row ? Math.round(row.getBoundingClientRect().height) : 0, baris: t.querySelectorAll("tbody tr").length, at: at(t), box: box(t) });
  });
  // TAB
  root.querySelectorAll(".tab-button, [role=tab]").forEach((e) => {
    if (!vis(e)) return; const s = getComputedStyle(e); const aktif = e.classList.contains("active") || e.getAttribute("aria-selected") === "true" || e.dataset.state === "active";
    const garis = px(s.borderBottomWidth) >= 1.5; const hub = !!e.closest(".hub-tabs");
    out.tab.push({ f: `${px(s.fontSize)}px/${s.fontWeight}/${garis ? "garis" : px(s.borderRadius) >= 12 ? "pil" : "kotak"}`, warna: hex(s.color), aktif, hub, ikon: !!e.querySelector("svg"), t: txt(e).slice(0, 40), y: Math.round(e.getBoundingClientRect().top), at: at(e), box: box(e) });
  });
  // LENCANA: kelas baku atau pil kecil berlatar
  const sudah = new Set();
  root.querySelectorAll("span, div, p, small, b, em").forEach((e) => {
    const c = typeof e.className === "string" ? e.className : ""; const t = txt(e); if (!t || t.length > 34) return;
    const s = getComputedStyle(e); const r = e.getBoundingClientRect(); const kls = /(^|\s)(kn-badge|status-pill)(\s|$)/.test(c);
    if (!kls) { if (r.height > 30 || r.height < 12 || r.width > 260 || px(s.borderRadius) < 3 || px(s.paddingLeft) < 3 || (bg(e) === "-" && bord(s) === "-")) return; if (e.closest("button, a, .tab-badge, label, th") && !kls) return; if (/^[\d.,+]+$/.test(t)) return; if (e.querySelector("input,select,button")) return; }
    if (!vis(e)) return; if ([...sudah].some((x) => x.contains(e))) return; sudah.add(e);
    out.lencana.push({ f: `${px(s.fontSize)}px/${s.fontWeight}/${kasus(e, s)}/${px(s.borderRadius) >= r.height / 2 - 1 ? "bulat" : "kotak" + px(s.borderRadius)}/${e.querySelector("svg") ? "ikon" : "tanpa"}`, tinggi: Math.round(r.height), warna: `${hex(s.color)}|${bg(e)}`, jenis: /kn-badge/.test(c) ? "kn-badge" : /status-pill/.test(c) ? "status-pill" : "lain", t: t.slice(0, 34), at: at(e), box: box(e) });
  });
  // KARTU ANGKA: kotak bersudut dengan satu angka besar + label
  const daunBesar = [...root.querySelectorAll("*")].filter((e) => e.childElementCount <= 2 && /^(Rp\s*)?-?[\d.,]+(\s*(%|kg|yard|roll|jt|rb|M|hari|\/\s*\d+).*)?$|^—$/.test(txt(e)) && txt(e).length < 26 && parseFloat(getComputedStyle(e).fontSize) >= 15 && +getComputedStyle(e).fontWeight >= 600 && vis(e) && !e.closest("table,button.tab-button,[role=tab],input"));
  const kset = new Set();
  daunBesar.forEach((v) => { let c = v; for (let i = 0; i < 6 && c && c !== root; i++) { c = c.parentElement; if (!c) return; const s = getComputedStyle(c), r = c.getBoundingClientRect(); if (px(s.borderRadius) >= 6 && (bord(s) !== "-" || bg(c) !== "-" || s.boxShadow !== "none")) { if (r.height > 190 || r.height < 36 || r.width < 90 || kset.has(c) || c.querySelector("table,input")) return; if (daunBesar.filter((d) => c.contains(d)).length > 3) return; kset.add(c);
      const lab = [...c.querySelectorAll("*")].find((e) => e.childElementCount === 0 && !v.contains(e) && !e.contains(v) && txt(e).length > 2 && vis(e)); if (!lab) return; const sl = getComputedStyle(lab), sv = getComputedStyle(v);
      const ik = c.querySelector("svg"); let ikon = "tanpa"; if (ik) { let w = ik.parentElement; ikon = "polos"; for (let k = 0; k < 2 && w && w !== c; k++, w = w.parentElement) if (bg(w) !== "-" && w.getBoundingClientRect().width < 56) { ikon = "berlatar"; break; } }
      const rl = lab.getBoundingClientRect(), rv = v.getBoundingClientRect();
      out.kartu.push({ f: `label ${px(sl.fontSize)}/${sl.fontWeight}/${kasus(lab, sl)} · angka ${px(sv.fontSize)}/${sv.fontWeight} · ikon ${ikon} · ${rl.top <= rv.top - 4 ? "label atas" : rl.top >= rv.bottom - 4 ? "label bawah" : "sebaris"}`, lebar: Math.round(r.width), tinggi: Math.round(r.height), klik: c.tagName === "BUTTON" || !!c.closest("button,a") , nol: /^(Rp\s*)?0([.,]0+)?(\s|$)/.test(txt(v)), sudut: px(s.borderRadius), t: txt(lab).slice(0, 30), metric: /metric-card/.test(c.className), at: at(c), box: box(c) }); return; } } });
  // TOMBOL
  root.querySelectorAll("button, a[class*=button]").forEach((e) => { if (!vis(e) || e.closest("table") || e.matches(".tab-button,[role=tab],[role=combobox]") || kset.has(e)) return; const s = getComputedStyle(e), r = e.getBoundingClientRect(); const t = txt(e); if (!t || r.height > 60 || (bg(e) === "-" && bord(s) === "-")) return; const latar = bg(e);
    out.tombol.push({ f: `t${Math.round(r.height)}/${px(s.fontSize)}px/${s.fontWeight}/r${Math.min(99, px(s.borderRadius))}`, warna: latar, utama: latar !== "-" && latar !== "#ffffff" && hex(s.color) === "#ffffff", t: t.slice(0, 30), at: at(e), box: box(e) }); });
  // ISIAN
  root.querySelectorAll("input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=hidden]), select, textarea, [role=combobox]").forEach((e) => { if (!vis(e) || e.closest("table")) return; let w = e; for (let i = 0; i < 2; i++) { const s = getComputedStyle(w); if (bord(s) !== "-" || bg(w) !== "-") break; w = w.parentElement; } const s = getComputedStyle(w), r = w.getBoundingClientRect(); if (e.tagName === "TEXTAREA") return;
    out.isian.push({ f: `t${Math.round(r.height)}/${px(getComputedStyle(e).fontSize)}px/r${Math.min(99, px(s.borderRadius))}/latar ${bg(w)}/bingkai ${bord(s)}`, jenis: e.getAttribute("role") === "combobox" ? "pilih" : e.tagName === "SELECT" ? "select" : /cari|search/i.test(e.placeholder || "") ? "cari" : "isi", at: at(e), box: box(w) }); });
  // JUDUL
  const tb = document.querySelector(".topbar h1.page-title"); const hubY = root.querySelector(".hub-tabs")?.getBoundingClientRect().top;
  const vt = [...root.querySelectorAll("h1, h2, .view-title")].filter((e) => vis(e) && parseFloat(getComputedStyle(e).fontSize) >= 14).slice(0, 4).map((e) => { const s = getComputedStyle(e); return { t: txt(e).slice(0, 60), tag: e.tagName, f: `${px(s.fontSize)}/${s.fontWeight}`, y: Math.round(e.getBoundingClientRect().top), kelas: (e.className || "").slice(0, 40) }; });
  const tabYs = [...new Set(out.tab.filter((x) => !x.hub).map((x) => x.y))]; const hubYs = [...new Set(out.tab.filter((x) => x.hub).map((x) => x.y))];
  // KOSONG
  root.querySelectorAll("p, div, td, span, h3").forEach((e) => { if (e.childElementCount > 1 || !vis(e)) return; const t = txt(e); if (!/^(Belum ada|Tidak ada|Tidak ditemukan|Kosong)/i.test(t) || t.length > 150) return; if (e.parentElement && txt(e.parentElement) === t && e.tagName === "SPAN") return; const w = e.closest(".empty-state, [class*=empty]"); const s = getComputedStyle(e); out.kosong.push({ baku: !!w, f: `${px(s.fontSize)}/${s.fontWeight}/${s.textAlign}/${e.closest("td") ? "dalam tabel" : w ? "EmptyState" : "teks polos"}`, t: t.slice(0, 70), at: at(e), box: box(e) }); });
  // CACAT TATA LETAK
  const potong = []; const dilihat = new Set();
  document.querySelectorAll(".topbar *, main *").forEach((e) => { if (e.childElementCount > 0 || !vis(e)) return; const t = txt(e); if (!t) return; let w = e; for (let i = 0; i < 3 && w; i++, w = w.parentElement) { const s = getComputedStyle(w); if (s.overflowX === "hidden" || s.overflowX === "clip") { const r = e.getBoundingClientRect(), q = w.getBoundingClientRect(); const lewat = Math.max(e.scrollWidth - e.clientWidth, Math.round(r.right - q.right)); if (lewat > 2 && s.display !== "inline" && !dilihat.has(t)) { dilihat.add(t); potong.push({ t: t.slice(0, 50), lewat, elipsis: s.textOverflow === "ellipsis", petunjuk: !!(e.title || w.title || e.closest("[title]")), at: at(e), atas: !!e.closest(".topbar") }); } break; } } });
  const teks = txt(root); const idMentah = [...new Set((teks.match(/\b[a-z]{2,5}_[0-9a-f]{8,}\b|\bPICK-[0-9A-F]{6}\b/g) || []))].slice(0, 5);
  const daun = [...root.querySelectorAll("*")].filter((e) => e.childElementCount === 0 && txt(e) && vis(e)).map((e) => e.getBoundingClientRect()); const bawah = daun.length ? Math.max(...daun.map((r) => r.bottom)) : 0;
  const ukuran = {}; daun.length && [...root.querySelectorAll("*")].forEach((e) => { if (e.childElementCount === 0 && txt(e) && vis(e)) { const k = px(getComputedStyle(e).fontSize); ukuran[k] = (ukuran[k] || 0) + 1; } });
  return { ...out, topbar: tb ? { t: txt(tb), potong: tb.scrollWidth > tb.clientWidth + 1 } : null, h: vt, hubY: hubY == null ? null : Math.round(hubY), barisTab: tabYs.length, barisHub: hubYs.length, pitaPT: [...root.querySelectorAll("*")].some((e) => e.childElementCount <= 1 && /^Angka untuk /.test(txt(e))), adaRp: /Rp\s?[\d-]/.test(teks), potong: potong.slice(0, 25), idMentah, isiSampai: Math.round((bawah / innerHeight) * 100), geserSamping: document.documentElement.scrollWidth - innerWidth, ukuran, nTeks: teks.length, galat: /Terjadi kesalahan|Something went wrong/.test(teks) };
};

let jalan = new Set(), terakhir = Date.now();
const api = (r) => /\/api\//.test(r.url()) && !/stream|\/live|sse|events/.test(r.url());
async function tenang(p, max = 25000) { const t0 = Date.now(); let ok = 0; while (Date.now() - t0 < max) { const sibuk = await p.evaluate(() => { const m = document.querySelector("main") || document.body; const v = (e) => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; }; return [...m.querySelectorAll(".animate-pulse, .animate-spin, .skeleton")].some(v) || /Memuat/.test(m.innerText); }).catch(() => true); if (!sibuk && jalan.size === 0 && Date.now() - terakhir > 350) { if (++ok >= 2) return true; } else ok = 0; await sleep(120); } return false; }

(async () => {
  const b = await chromium.launch({ args: ["--no-proxy-server"] });
  const ctx = await b.newContext({ viewport: { width: +LEBAR, height: 850 }, locale: "id-ID", timezoneId: "Asia/Jakarta", storageState: path.join(__dirname, `masuk-${AKUN}.json`) });
  await ctx.route((u) => !/^(localhost|127\.0\.0\.1)$/.test(u.hostname), (r) => r.abort());
  const p = await ctx.newPage(); const hasil = [];
  p.on("request", (r) => { if (api(r)) { jalan.add(r); terakhir = Date.now(); } }); const usai = (r) => { if (jalan.delete(r)) terakhir = Date.now(); }; p.on("requestfinished", usai); p.on("requestfailed", usai);
  const catat = async (view, tab, label) => { const d = await p.evaluate(PROFIL).catch((e) => ({ gagal: String(e).slice(0, 150) })); const nama = `${view}${tab == null ? "" : "__" + tab}`; if (FOTO === "1") await p.screenshot({ path: path.join(__dirname, "foto", `${nama}.jpg`), type: "jpeg", quality: 72 }).catch(() => {}); hasil.push({ view, tab, label, nama, urlView: new URL(p.url()).searchParams.get("view"), ...d }); return d; };
  for (const v of views) {
    try {
      jalan = new Set(); terakhir = Date.now(); await p.goto(`${BASE}/?view=${v}&entity=ent_ksc`, { waitUntil: "domcontentloaded", timeout: 30000 }); await p.waitForSelector("main", { timeout: 15000 }); await sleep(300); let siap = await tenang(p);
      (await catat(v, null, null)); hasil[hasil.length - 1].siap = siap;
      const n = await p.evaluate(() => [...document.querySelectorAll("main .tab-button, main [role=tab]")].filter((e) => !e.closest(".hub-tabs") && e.getBoundingClientRect().width > 2 && !e.closest("[role=dialog]")).length);
      for (let i = 0; i < Math.min(n, 14); i++) {
        const l = await p.evaluate((i) => { const e = [...document.querySelectorAll("main .tab-button, main [role=tab]")].filter((e) => !e.closest(".hub-tabs") && e.getBoundingClientRect().width > 2 && !e.closest("[role=dialog]"))[i]; if (!e || e.disabled || e.classList.contains("active") || e.getAttribute("aria-selected") === "true") return null; e.click(); return (e.innerText || "").trim().replace(/\s+/g, " ").slice(0, 40); }, i).catch(() => null);
        if (l == null) continue; await sleep(120); siap = await tenang(p, 15000); await catat(v, i, l); hasil[hasil.length - 1].siap = siap;
      }
    } catch (e) { hasil.push({ view: v, gagal: String(e).slice(0, 160) }); }
  }
  fs.writeFileSync(OUT, JSON.stringify(hasil)); await b.close(); console.log(`shard ${SH}: ${hasil.length} keadaan, gagal ${hasil.filter((h) => h.gagal).length}`);
})();
