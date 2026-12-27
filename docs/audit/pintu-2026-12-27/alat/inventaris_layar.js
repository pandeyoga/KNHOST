#!/usr/bin/env node
/* Daftar induk sisi layar untuk audit pintu ganda (hanya membaca kode).
   Keluaran (folder daftar/):
     layar.jsonl        satu baris per layar/menu/tab komputer dan layar HP: id, komponen, berkas, peran, aksi simpan yang terjangkau
     panggilan.jsonl    satu baris per tempat di layar yang memanggil aksi simpan: berkas:baris, metode, alamat, id aksi server, layar yang memuatnya
     tak_terurai.jsonl  panggilan yang alamatnya dirakit saat berjalan dan tidak bisa dicocokkan (harus dibaca orang)
   Pakai: node inventaris_layar.js   (sesudah inventaris_server.py) */
const fs = require("fs"), path = require("path");
const ROOT = path.resolve(__dirname, "../../../.."), SRC = path.join(ROOT, "frontend/src"), OUT = path.resolve(__dirname, "../daftar");
const { parse } = require(require.resolve("@babel/parser", { paths: [path.join(ROOT, "frontend"), process.env.NODE_MODULES_KN || "."] }));
const semua = []; (function jalan(d) { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const f = path.join(d, e.name); if (e.isDirectory()) { if (!/__tests__|__mocks__/.test(e.name)) jalan(f); } else if (/\.jsx?$/.test(e.name) && !/\.test\./.test(e.name)) semua.push(f); } })(SRC);
const ada = new Set(semua), rel = (f) => path.relative(SRC, f);
const temukan = (dari, s) => { let b = s.startsWith("@/") ? path.join(SRC, s.slice(2)) : s.startsWith(".") ? path.resolve(path.dirname(dari), s) : null; if (!b) return null; for (const k of ["", ".js", ".jsx", "/index.js", "/index.jsx"]) if (ada.has(b + k)) return b + k; return null; };
const aksi = fs.readFileSync(path.join(OUT, "server_aksi.jsonl"), "utf8").trim().split("\n").map(JSON.parse);
const rute = aksi.map((a) => ({ id: a.id, m: a.metode, s: a.alamat.replace(/^\/api/, "").replace(/\/$/, "").split("/").filter(Boolean) }));
const cocok = (metode, url) => { const s = url.replace(/[?#].*$/, "").replace(/\/$/, "").split("/").filter(Boolean); if (s.length && s.every((x) => x === "{}")) return []; const p = [];
  for (const r of rute) { if ((metode && r.m !== metode) || r.s.length !== s.length) continue; let n = 0, ok = true; for (let i = 0; i < s.length; i++) { const a = r.s[i], b = s[i]; if (/^\{.*\}$/.test(a)) { n += b.includes("{}") ? 1 : 0.2; } else if (a === b) n += 2; else if (b.includes("{}")) { const re = new RegExp("^" + b.split("{}").map((q) => q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join(".+") + "$"); if (re.test(a)) n += 0.1; else { ok = false; break; } } else { ok = false; break; } } if (ok) p.push([n, r]); }
  if (!p.length) return []; const mx = Math.max(...p.map((x) => x[0])); return p.filter((x) => x[0] >= mx - 0.001 || (x[0] > 0 && url.includes("{}") && mx < s.length * 1.3)).filter((x) => x[0] >= mx - 1.01).map((x) => x[1].id); };
const METODE = { post: "POST", put: "PUT", patch: "PATCH", delete: "DELETE", moneyPost: "POST", moneyPut: "PUT", moneyPatch: "PATCH", moneyDelete: "DELETE", offlinePost: "POST" };
const graf = {}, panggilan = [], tak = [], sebut = [];
for (const f of semua) {
  let ast; const teks = fs.readFileSync(f, "utf8"); try { ast = parse(teks, { sourceType: "module", plugins: ["jsx"], errorRecovery: true }); } catch (e) { console.log("gagal", rel(f), e.message); continue; }
  const impor = new Set(), nilai = Object.create(null), kunjungi = [];
  const telusur = (n, h) => { if (!n || typeof n !== "object") return; if (Array.isArray(n)) { for (const x of n) telusur(x, h); return; } if (typeof n.type !== "string") return; h(n); for (const k in n) if (k !== "loc" && k !== "leadingComments" && k !== "trailingComments" && k !== "innerComments") { const v = n[k]; if (v && typeof v === "object") telusur(v, h); } };
  telusur(ast.program, (n) => {
    if ((n.type === "ImportDeclaration" || n.type === "ExportNamedDeclaration" || n.type === "ExportAllDeclaration") && n.source) { const t = temukan(f, n.source.value); if (t) impor.add(t); }
    if (n.type === "CallExpression" && n.callee.type === "Import" && n.arguments[0]?.type === "StringLiteral") { const t = temukan(f, n.arguments[0].value); if (t) impor.add(t); }
    if (n.type === "ImportExpression" && n.source?.type === "StringLiteral") { const t = temukan(f, n.source.value); if (t) impor.add(t); }
    if (n.type === "VariableDeclarator" && n.id.type === "Identifier" && n.init) (nilai[n.id.name] = nilai[n.id.name] || []).push(n.init);
    if (n.type === "FunctionDeclaration" && n.id) (nilai[n.id.name] = nilai[n.id.name] || []).push(n);
    kunjungi.push(n);
  });
  graf[f] = impor;
  // urai: ekspresi → daftar alamat yang mungkin ("" = tak bisa diurai)
  const urai = (n, d = 0) => { if (!n || d > 6) return [null];
    switch (n.type) {
      case "StringLiteral": return [n.value];
      case "TemplateLiteral": { let h = [""]; n.quasis.forEach((q, i) => { h = h.map((x) => x + q.value.cooked); if (i < n.expressions.length) { const e = n.expressions[i]; let v; if (e.type === "Identifier" && /^(API|BASE|API_BASE|API_URL|BACKEND_URL|BACKEND)$/.test(e.name) && !nilai[e.name]) v = [""]; else if (/^(Identifier|ConditionalExpression|CallExpression|MemberExpression|LogicalExpression)$/.test(e.type)) v = urai(e, d + 1).map((x) => (x === null ? "{}" : x)); else v = ["{}"]; h = h.flatMap((x) => [...new Set(v)].slice(0, 8).map((y) => x + y)); } }); return h.slice(0, 24); }
      case "ConditionalExpression": return [...urai(n.consequent, d + 1), ...urai(n.alternate, d + 1)];
      case "LogicalExpression": return [...urai(n.left, d + 1), ...urai(n.right, d + 1)].filter((x) => x !== null).concat([]).length ? [...urai(n.left, d + 1), ...urai(n.right, d + 1)].filter((x) => x !== null) : [null];
      case "BinaryExpression": return n.operator === "+" ? urai(n.left, d + 1).flatMap((a) => urai(n.right, d + 1).map((b) => (a ?? "{}") + (b ?? "{}"))) : [null];
      case "Identifier": if (/^(API|BASE|API_BASE|API_URL|BACKEND_URL)$/.test(n.name) && !nilai[n.name]) return [""]; return nilai[n.name] ? [...new Set(nilai[n.name].flatMap((x) => urai(x, d + 1)))].slice(0, 12) : [null];
      case "MemberExpression": { const o = n.object.type === "Identifier" ? nilai[n.object.name]?.find((x) => x.type === "ObjectExpression") : n.object.type === "ObjectExpression" ? n.object : null; if (!o) return [null]; const ps = n.computed ? o.properties : o.properties.filter((q) => (q.key?.name || q.key?.value) === n.property.name); return ps.length ? ps.flatMap((q) => urai(q.value, d + 1)) : [null]; }
      case "CallExpression": if (n.callee.type === "Identifier" && nilai[n.callee.name]) return nilai[n.callee.name].flatMap((x) => urai(x, d + 1)); if (n.callee.type === "Identifier" && /^encodeURIComponent$/.test(n.callee.name)) return ["{}"]; return [null];
      case "ArrowFunctionExpression": case "FunctionExpression": case "FunctionDeclaration": { if (n.body.type !== "BlockStatement") return urai(n.body, d + 1); const r = []; for (const s of n.body.body) if (s.type === "ReturnStatement") r.push(...urai(s.argument, d + 1)); return r.length ? r : [null]; }
      default: return [null]; } };
  const dapat = new Set();
  for (const n of kunjungi) {
    if (n.type !== "CallExpression" && n.type !== "OptionalCallExpression") continue; const c = n.callee; let nama = null;
    if (c.type === "MemberExpression" && !c.computed && ["post", "put", "patch", "delete"].includes(c.property.name) && c.object.type === "Identifier" && /axios|api|http|client/i.test(c.object.name)) nama = c.property.name;
    else if (c.type === "MemberExpression" && c.computed && c.object.type === "Identifier" && /axios|api|http/i.test(c.object.name)) nama = "*";
    else if (c.type === "Identifier" && /^(moneyPost|moneyPut|moneyPatch|moneyDelete|offlinePost)$/.test(c.name)) nama = c.name;
    // pembungkus yang menerima potongan alamat: grnApi.post(id, "start-count", …)
    if (c.type === "MemberExpression" && !c.computed && c.object.type === "Identifier" && c.object.name === "grnApi" && { post: 1, patch: 1, del: 1 }[c.property.name] && n.arguments.length > 1) {
      const met = { post: "POST", patch: "PATCH", del: "DELETE" }[c.property.name]; let ada1 = false; for (const u1 of urai(n.arguments[1])) { if (u1 === null) continue; const ids = cocok(met, "/goods-receipts/{}/" + u1); if (ids.length) { ada1 = true; ids.forEach((i) => dapat.add(i)); panggilan.push({ berkas: rel(f), baris: n.loc.start.line, metode: met, alamat: "/goods-receipts/{}/" + u1, aksi: ids }); } }
      if (!ada1) tak.push({ berkas: rel(f), baris: n.loc.start.line, metode: met, alamat: "grnApi." + c.property.name, sebab: "alamat dirakit saat berjalan" }); continue; }
    if (!nama || /utils\/(moneyRequest|offlineQueue)\.js$/.test(f)) continue;
    const metode = nama === "*" ? null : METODE[nama]; let ketemu = false; const baris = n.loc.start.line;
    for (const u0 of urai(n.arguments[0])) { if (u0 === null) continue; const u = u0.replace(/^\{\}(?=\/)/, "").replace(/^\/api(?=\/)/, "").replace(/\/\//g, "/{}/"); const ids = cocok(metode, u); if (ids.length) { ketemu = true; for (const id of ids) dapat.add(id); panggilan.push({ berkas: rel(f), baris, metode: metode || "?", alamat: u, aksi: ids }); } else if (u.startsWith("/")) { ketemu = true; tak.push({ berkas: rel(f), baris, metode, alamat: u, sebab: "tidak ada rute yang cocok" }); } }
    if (!ketemu) tak.push({ berkas: rel(f), baris, metode, alamat: teks.slice(n.arguments[0]?.start || 0, n.arguments[0]?.end || 0).slice(0, 160), sebab: "alamat dirakit saat berjalan" });
  }
  // alamat yang hanya disebut (dititipkan ke pembantu, kamus aksi, dsb.)
  for (const n of kunjungi) if (n.type === "TemplateLiteral" || n.type === "StringLiteral") { for (const u0 of urai(n)) { if (!u0 || !/^\/?[a-z]/.test(u0) || !u0.includes("/")) continue; const mentah = teks.slice(n.start, n.end); if (n.type === "StringLiteral" && !u0.startsWith("/")) continue; if (n.type === "TemplateLiteral" && !/^`(\$\{(API|BASE|API_BASE)\}|\/)/.test(mentah)) continue; const u = u0.replace(/^\/api(?=\/)/, ""); const ids = cocok(null, u).filter((i) => !dapat.has(i)); if (ids.length) sebut.push({ berkas: rel(f), baris: n.loc.start.line, metode: "?", alamat: u, aksi: ids, hanya_disebut: true }); } }
}
// layar komputer
const R = path.join(SRC, "AppViewRouter.jsx"), teksR = fs.readFileSync(R, "utf8"), teksI = fs.readFileSync(path.join(SRC, "appViewImports.js"), "utf8");
const komp = Object.create(null); for (const m of (teksI + "\n" + teksR).matchAll(/(?:export )?const (\w+) = lazy\(\(\) => import\("([^"]+)"\)/g)) komp[m[1]] = temukan(R, m[2]); for (const m of teksR.matchAll(/import (\w+)[^"]*from "([^"]+)"/g)) komp[m[1]] = komp[m[1]] || temukan(R, m[2]);
const layar = Object.create(null); for (const m of teksR.matchAll(/activeView === "([^"]+)"([\s\S]*?)(?=\n\s*\{\/?\*?|\n\s*\{activeView|\n\s*\{\(|\n\s*<\/)/g)) { const k = [...m[2].matchAll(/<(\w+)([^>]{0,160})/g)].filter((q) => komp[q[1]]); for (const q of k) (layar[m[1]] = layar[m[1]] || []).push({ komponen: q[1], berkas: rel(komp[q[1]]), props: q[2].trim().slice(0, 120) }); if (!k.length) layar[m[1]] = layar[m[1]] || []; }
for (const m of teksR.matchAll(/\[([^\]]+)\]\.includes\(activeView\)([\s\S]{0,400})/g)) for (const v of m[1].matchAll(/"([^"]+)"/g)) { const q = m[2].match(/<(\w+)/); if (q && komp[q[1]]) (layar[v[1]] = layar[v[1]] || []).push({ komponen: q[1], berkas: rel(komp[q[1]]), props: "" }); }
const TEMBUS = /^(AppViewRouter|App|appViewImports|index|config\/|context\/)/; // simpul yang menyambungkan segalanya
const jangkau = (akar) => { const lihat = new Set(akar), t = [...akar]; while (t.length) for (const q of graf[t.pop()] || []) if (!lihat.has(q) && !TEMBUS.test(rel(q))) { lihat.add(q); t.push(q); } return lihat; };
const nav = Object.create(null); for (const b of ["config/hubTabs.js", "config/navStructure.js"]) for (const m of fs.readFileSync(path.join(SRC, b), "utf8").matchAll(/\{[^{}]*?\b(view|id):\s*"([^"]+)"[^{}]*?label:\s*"([^"]+)"[^{}]*?\}/g)) { const r = m[0].match(/roles:\s*\[([^\]]*)\]/); (nav[m[2]] = nav[m[2]] || []).push({ label: m[3], di: b.includes("hub") ? "tab" : "menu", peran: r ? r[1].replace(/["\s]/g, "") : "" }); }
const perBerkas = {}; for (const p of [...panggilan, ...sebut]) (perBerkas[p.berkas] = perBerkas[p.berkas] || new Set()), p.aksi.forEach((a) => perBerkas[p.berkas].add(a));
const pemuat = {}, baris = []; const tambah = (id, jenis, akar, x) => { const j = jangkau(akar.filter(Boolean)); const a = new Set(); for (const f of j) { const r = rel(f); if (perBerkas[r]) { perBerkas[r].forEach((q) => a.add(q)); (pemuat[r] = pemuat[r] || new Set()).add(id); } } baris.push({ id, jenis, ...x, berkas_dimuat: j.size, aksi: [...a].sort() }); };
for (const v of Object.keys(layar).sort()) tambah(v, "komputer", layar[v].map((q) => path.join(SRC, q.berkas)), { komponen: layar[v], menu: nav[v] || [] });
for (const v of Object.keys(nav).sort()) if (!layar[v]) baris.push({ id: v, jenis: "menu tanpa layar sendiri", menu: nav[v], aksi: [] });
for (const d of ["", "gudang/", "mutu/", "sopir/", "bersama/", "antrean/", "pindai/"]) for (const f of semua) { const m = rel(f).match(new RegExp("^features/mobile/" + d + "([A-Z]\\w+)\\.jsx$")); if (m) tambah("hp:" + d + m[1], "hp", [f], { komponen: [{ komponen: m[1], berkas: rel(f) }] }); }
for (const [id, f] of [["bersama:pratinjau-dokumen", "features/documents/preview/DocPreviewModal.jsx"], ["bersama:kerangka", "App.js"]]) if (ada.has(path.join(SRC, f))) tambah(id, "bersama", [path.join(SRC, f)], { komponen: [{ berkas: f }] });
const w = (n, d) => fs.writeFileSync(path.join(OUT, n), d.map((x) => JSON.stringify(x)).join("\n") + "\n");
const pg = [...panggilan, ...sebut].map((p) => ({ ...p, layar: [...(pemuat[p.berkas] || [])].slice(0, 40) }));
w("layar.jsonl", baris); w("panggilan.jsonl", pg); w("tak_terurai.jsonl", tak);
const dipanggil = new Set(panggilan.flatMap((p) => p.aksi)), disebut = new Set(sebut.flatMap((p) => p.aksi));
const yatim = aksi.filter((a) => !dipanggil.has(a.id) && !disebut.has(a.id)); w("aksi_tanpa_layar.jsonl", yatim.map(({ id, metode, alamat, kode, uraian }) => ({ id, metode, alamat, kode, uraian })));
console.log("berkas", semua.length, "| layar komputer", Object.keys(layar).length, "| menu tanpa layar", baris.filter((b) => b.jenis.startsWith("menu")).length, "| layar HP", baris.filter((b) => b.jenis === "hp").length);
console.log("tempat panggil", panggilan.length, "+ disebut", sebut.length, "| tak terurai", tak.length, "| aksi terpanggil", dipanggil.size, "+", [...disebut].filter((x) => !dipanggil.has(x)).length, "disebut | tanpa layar", yatim.length, "dari", aksi.length);
