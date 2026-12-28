/**
 * Galat tampil di jendela tempat tombolnya ditekan (PP-12).
 *
 * Kejadiannya: "Pemasok menerima" ditolak karena nilainya berubah, tetapi kalimatnya muncul di halaman BELAKANG, tertutup jendela rincian. Orang
 * menekan lagi dan nilai yang belum pernah dibacanya dibukukan. Uji ini membaca seluruh layar dan merah bila tombol di dalam `DetailPopup` atau
 * `DetailModal` melapor hanya ke bilah galat halamannya.
 *
 * Cara membetulkannya: `<DetailPopup error={galat} onDismissError={() => setGalat("")}>` (juga `DetailModal`), dan bilah halamannya
 * `message={rinci ? "" : galat}`. Tabel yang jendelanya ikut di dalamnya menerima `error` dari halamannya.
 * `BELUM` = pengecualian, beserta sebabnya. Kosong sejak GALAT-JENDELA.
 */
import fs from "fs";
import path from "path";

const parser = require("@babel/parser");
const t = require("@babel/types");

const AKAR = path.resolve(__dirname, "../..");
const JENDELA = new Set(["DetailPopup", "DetailModal"]);
const MEMUAT = /^(load|fetch|refresh|muat|segar)/i;   // gagal memuat ulang daftar bukan jawaban atas tombolnya

const BELUM = [];

const fungsi = (n) => t.isFunctionDeclaration(n) || t.isArrowFunctionExpression(n) || t.isFunctionExpression(n);
const namaEl = (el) => (el.openingElement.name.type === "JSXIdentifier" ? el.openingElement.name.name : "");
const atribut = (el, n) => el.openingElement.attributes.find((a) => a.name?.name === n);

/** Kunjungi semua simpul; `f` mengembalikan false = jangan masuk lebih dalam. */
function telusur(node, f) {
  const antre = [node];
  while (antre.length) {
    const n = antre.pop();
    // `r.aksi` dan `{ aksi: … }` hanya nama kolom, bukan pemakaian fungsi `aksi`.
    if (n && typeof n.type === "string" && f(n) !== false) (t.VISITOR_KEYS[n.type] || []).filter((k) => n.computed || !/^(property|key)$/.test(k)).forEach((k) => antre.push(...[].concat(n[k])));
  }
}
const nama = (node, lewati = () => false) => { const s = new Set(); telusur(node, (n) => { if (lewati(n)) return false; if (t.isIdentifier(n)) s.add(n.name); return true; }); return s; };
/** Keadaan yang TAMPIL sebagai galat: `message={rinci ? "" : galat}` menampilkan `galat`, bukan `rinci`. */
const isiGalat = (node) => {
  const s = new Set();
  telusur(node, (n) => {
    if (t.isConditionalExpression(n)) { [n.consequent, n.alternate].forEach((x) => isiGalat(x).forEach((y) => s.add(y))); return false; }
    if (t.isJSXAttribute(n) && !/^(message|error|galat)$/.test(n.name.name)) return false;
    if (t.isIdentifier(n)) s.add(n.name);
    return true;
  });
  return s;
};
const bilahGalat = (n) => t.isJSXElement(n) && (namaEl(n) === "ErrorNotice" || atribut(n, "role")?.value?.value === "alert");

function komponen(ast) {
  const out = [];
  ast.program.body.forEach((s) => {
    const d = t.isExportNamedDeclaration(s) || t.isExportDefaultDeclaration(s) ? s.declaration : s;
    const utama = t.isExportDefaultDeclaration(s);
    if (t.isFunctionDeclaration(d) && /^[A-Z]/.test(d.id?.name || "")) out.push([d.id.name, d, utama]);
    if (t.isVariableDeclaration(d)) d.declarations.forEach((v) => {
      const x = t.isCallExpression(v.init) ? v.init.arguments[0] : v.init;
      if (t.isIdentifier(v.id) && /^[A-Z]/.test(v.id.name) && fungsi(x)) out.push([v.id.name, x, utama]);
    });
  });
  return out;
}

/** Hanya membaca (`axios.get`, tanpa kirim apa pun): gagal memuat rincian atau unduhan bukan penolakan atas perubahan. */
const PENULIS = /^(post|put|patch|delete|send|moneyPost)$/;
function hanyaMemuat(node) {
  let baca = false; let tulis = false;
  telusur(node, (n) => {
    if (!t.isCallExpression(n)) return;
    const nm = n.callee.name || n.callee.property?.name || "";
    if (nm === "get") baca = true;
    if (PENULIS.test(nm)) tulis = true;
  });
  return baca && !tulis;
}

/** Prop `on…` yang dipakai di dalam jendela milik komponen ini sendiri (tabel yang jendelanya ikut di dalamnya). */
function propDiJendela(fn) {
  const prop = new Set(t.isObjectPattern(fn.params[0]) ? fn.params[0].properties.map((p) => p.key?.name).filter((x) => /^on[A-Z]/.test(x || "")) : []);
  const lokal = {}; const out = new Set();
  telusur(fn.body, (n) => { if (t.isFunctionDeclaration(n)) lokal[n.id.name] = n.body; if (t.isVariableDeclarator(n) && t.isIdentifier(n.id) && fungsi(n.init)) lokal[n.id.name] = n.init.body; });
  telusur(fn.body, (n) => {
    if (!t.isJSXElement(n) || !JENDELA.has(namaEl(n))) return true;
    const penutup = atribut(n, "onClose") ? nama(atribut(n, "onClose").value) : new Set();   // setBuka(null) sebelum memanggil balik = jendelanya sudah tutup
    const menutup = (f) => { let ya = false; telusur(f, (x) => { if (t.isTryStatement(x)) { if (x.handler && menutup(x.handler.body)) ya = true; return false; } if (t.isCallExpression(x) && penutup.has(x.callee.name) && x.arguments[0] && (t.isNullLiteral(x.arguments[0]) || x.arguments[0].value === "")) ya = true; return true; }); return ya; };
    const lewati = (x) => x !== n && fungsi(x) && menutup(x.body);
    const kumpul = (node, lewat) => nama(node, lewati).forEach((x) => { if (prop.has(x)) out.add(x); else if (lokal[x] && !lewat.has(x) && !menutup(lokal[x])) { lewat.add(x); kumpul(lokal[x], lewat); } });
    n.openingElement.attributes.filter((a) => a.name?.name !== "onClose").forEach((a) => kumpul(a, new Set()));
    n.children.forEach((c) => kumpul(c, new Set()));
    return false;
  });
  return out;
}

/** Komponen yang isinya memang satu jendela: ia mengembalikan DetailPopup, atau fragmen yang memuatnya tanpa syarat. */
function adalahJendela(fn) {
  let ya = false;
  telusur(fn.body, (n) => {
    if (fungsi(n)) return false;
    if (t.isReturnStatement(n)) (t.isJSXFragment(n.argument) ? n.argument.children : [n.argument]).forEach((e) => { if (t.isJSXElement(e) && JENDELA.has(namaEl(e))) ya = true; });
    return true;
  });
  return ya;
}

export function periksa(berkas) {   // {alamat: isi} → ["berkas komponen jendela"]
  const pohon = Object.fromEntries(Object.entries(berkas).map(([f, isi]) => [f, parser.parse(isi, { sourceType: "module", plugins: ["jsx"] })]));
  const jendelaDi = new Set(); const berGalat = new Set(); const propJendela = {}; const impor = {};
  Object.entries(pohon).forEach(([f, ast]) => {
    impor[f] = {};
    ast.program.body.filter((s) => t.isImportDeclaration(s)).forEach((s) => {
      const p = s.source.value;
      if (!/^(@\/|\.)/.test(p)) return;
      const dasar = p.startsWith("@/") ? p.slice(2) : path.posix.join(path.posix.dirname(f), p);
      const nyata = [dasar, `${dasar}.jsx`, `${dasar}.js`, `${dasar}/index.jsx`, `${dasar}/index.js`].find((x) => pohon[x]);
      if (nyata) s.specifiers.forEach((x) => { impor[f][x.local.name] = `${nyata}#${t.isImportDefaultSpecifier(x) ? "default" : x.imported?.name}`; });
    });
    const bawaan = ast.program.body.find((s) => t.isExportDefaultDeclaration(s) && t.isIdentifier(s.declaration))?.declaration.name;
    komponen(ast).forEach(([n, fn, utama]) => {
      const kunci = [`${f}#${n}`, ...(utama || n === bawaan ? [`${f}#default`] : [])];
      if (adalahJendela(fn)) kunci.forEach((k) => jendelaDi.add(k));
      else { const p = propDiJendela(fn); if (p.size) kunci.forEach((k) => { propJendela[k] = p; }); }
      telusur(fn.body, (x) => { if (bilahGalat(x) || (t.isJSXElement(x) && /^(DetailPopup|DetailModal|FormModal)$/.test(namaEl(x)) && atribut(x, "error"))) kunci.forEach((k) => berGalat.add(k)); });
    });
  });
  const buruk = new Set();
  Object.entries(pohon).forEach(([f, ast]) => komponen(ast).forEach(([K, fn]) => {
    const alamat = (n) => impor[f][n] || `${f}#${n}`;
    const jendela = [];
    telusur(fn.body, (n) => {
      if (!t.isJSXElement(n) || !(JENDELA.has(namaEl(n)) || jendelaDi.has(alamat(namaEl(n))) || propJendela[alamat(namaEl(n))])) return true;
      jendela.push(n); return false;
    });
    if (!jendela.length) return;
    const setter = {}; const lokal = {}; const bilah = {};   // setX → x; nama fungsi di dalam komponen → simpulnya
    telusur(fn.body, (n) => {
      if (t.isVariableDeclarator(n) && t.isArrayPattern(n.id) && t.isCallExpression(n.init) && n.id.elements[1] && n.id.elements[0]) setter[n.id.elements[1].name] = n.id.elements[0].name;
      if (t.isFunctionDeclaration(n)) lokal[n.id.name] = n;
      if (t.isVariableDeclarator(n) && n.init && !fungsi(n.init)) telusur(n.init, (x) => { if (bilahGalat(x)) bilah[n.id.name] = n.init; });   // bilah galat yang disimpan di satu nama, lalu dipasang di jendela dan di halaman
      if (t.isVariableDeclarator(n) && t.isIdentifier(n.id)) { const x = t.isCallExpression(n.init) ? n.init.arguments[0] : n.init; if (fungsi(x)) lokal[n.id.name] = x; }
    });
    const halaman = new Set();   // keadaan yang tampil di bilah galat luar jendela, dan galat yang dititipkan ke pemanggilnya
    telusur(fn.body, (n) => { if (jendela.includes(n) || (t.isJSXElement(n) && /^(Form|Confirm)Modal$/.test(namaEl(n)))) return false; if (bilahGalat(n)) isiGalat(n).forEach((x) => { if (Object.values(setter).includes(x)) halaman.add(x); }); return true; });
    const kiriman = new Set(); const titipan = [];   // prop komponen ini; `onError` = galatnya dititipkan ke pemanggilnya
    if (t.isObjectPattern(fn.params[0])) fn.params[0].properties.forEach((p) => {
      if (p.value) nama(p.value).forEach((x) => kiriman.add(x));
      if (/^on(Error|Galat|Gagal)$/.test(p.key?.name || "")) { setter[p.key.name] = p.key.name; halaman.add(p.key.name); titipan.push(p.key.name); }
    });
    if (!halaman.size) return;
    jendela.forEach((j) => {
      // Yang membuka jendelanya: isi atributnya, dan yang dikosongkan `onClose`-nya.
      const terbuka = new Set(j.openingElement.attributes.flatMap((a) => (a.value ? [...nama(a.value)].map((x) => (a.name.name === "onClose" && setter[x]) || x) : [])).filter((x) => !halaman.has(x)));
      const terlihat = new Set();
      telusur(j, (n) => { if (t.isIdentifier(n) && bilah[n.name]) isiGalat(bilah[n.name]).forEach((x) => terlihat.add(x)); if (bilahGalat(n) || (t.isJSXAttribute(n) && /^(error|galat)$/.test(n.name.name) && n.value)) isiGalat(n).forEach((x) => terlihat.add(x)); });
      if ([...terlihat].some((x) => kiriman.has(x))) titipan.forEach((x) => terlihat.add(x));   // pemanggilnya mengembalikannya lewat `error`
      /** Menutup jendelanya dulu, atau di `catch`-nya: galatnya memang terbaca di halaman. Yang ditutup di dalam `try` hanya bila berhasil. */
      const menutup = (node) => {
        let ya = false;
        telusur(node, (n) => {
          if (t.isTryStatement(n)) { if (n.handler && menutup(n.handler.body)) ya = true; return false; }
          if (t.isCallExpression(n) && terbuka.has(setter[n.callee.name]) && n.arguments[0] && (t.isNullLiteral(n.arguments[0]) || [false, ""].includes(n.arguments[0].value))) ya = true;
          return true;
        });
        return ya;
      };
      /** `tutupLalu(() => kirim())`: pembungkusnya menutup jendela dulu. */
      const tertutup = (n) => t.isCallExpression(n) && Boolean(lokal[n.callee.name]) && menutup(lokal[n.callee.name].body);
      /** Keadaan yang diubah kode ini, juga lewat fungsi lain di komponen yang sama; fungsi yang menutup jendelanya dulu tidak dihitung. */
      const diubah = (node, lewat = new Set(), out = new Set()) => {
        nama(node, tertutup).forEach((x) => {
          if (setter[x]) out.add(setter[x]);
          else if (lokal[x] && !lewat.has(x) && !MEMUAT.test(x) && !hanyaMemuat(lokal[x].body) && !menutup(lokal[x].body)) { lewat.add(x); diubah(lokal[x].body, lewat, out); }
        });
        return out;
      };
      const salah = (node) => { const d = diubah(node); return [...d].some((x) => halaman.has(x)) && ![...d].some((x) => terlihat.has(x)); };
      let bocor = false;
      const hanya = propJendela[alamat(namaEl(j))];   // jendelanya ada di dalam komponen itu: hanya prop yang dipakai di sana
      telusur(j, (n) => {
        if ((hanya && t.isJSXAttribute(n) && !hanya.has(n.name.name)) || tertutup(n)) return false;
        if (t.isJSXElement(n) && n !== j && [...n.openingElement.attributes].some((a) => /^on(Error|Galat|Gagal)$/.test(a.name?.name || "")) && berGalat.has(alamat(namaEl(n)))) return false;
        if (t.isJSXAttribute(n) && /^on(Error|Galat|Gagal)$/.test(n.name.name) && berGalat.has(alamat(namaEl(j)))) return false;
        if (fungsi(n)) { if (!menutup(n.body) && salah(n.body)) bocor = true; return false; }
        if (t.isIdentifier(n) && ((halaman.has(setter[n.name]) && !terlihat.has(setter[n.name])) || (lokal[n.name] && !MEMUAT.test(n.name) && !hanyaMemuat(lokal[n.name].body) && !menutup(lokal[n.name].body) && salah(lokal[n.name].body)))) bocor = true;
        return true;
      });
      if (bocor) buruk.add(`${f} ${K} ${namaEl(j)}`);
    });
  }));
  return [...buruk].sort();
}

function semuaLayar() {
  const out = {};
  (function jalan(d) {
    fs.readdirSync(path.join(AKAR, d), { withFileTypes: true }).forEach((x) => {
      const p = path.posix.join(d, x.name);
      if (x.isDirectory()) { if (!/^__/.test(x.name)) jalan(p); } else if (/\.jsx?$/.test(x.name)) out[p] = fs.readFileSync(path.join(AKAR, p), "utf8");
    });
  }("features"));
  return out;
}

const LAYAR = (jendela, bilah = "galat") => ({ "features/x/Layar.jsx": `
import DetailPopup from "@/components/DetailPopup";
export default function Layar() {
  const [galat, setGalat] = useState(""); const [rinci, setRinci] = useState(null);
  const load = async () => { try { await baca(); } catch (e) { setGalat("x"); } };
  async function hapus(r) { try { await buang(r); setRinci(null); await load(); } catch (e) { setGalat("x"); } }
  async function batal(r) { setRinci(null); try { await buang(r); } catch (e) { setGalat("x"); } }
  return <div><ErrorNotice message={${bilah}} />{rinci && ${jendela}}</div>;
}` });

test("pemeriksanya melihat galat yang jatuh ke halaman belakang, dan tidak menuduh yang benar", () => {
  const popup = (atr, tombol = "hapus(rinci)") => `<DetailPopup open={!!rinci} ${atr} footer={<Button onClick={() => ${tombol}} />}><p /></DetailPopup>`;
  expect(periksa(LAYAR(popup("")))).toEqual(["features/x/Layar.jsx Layar DetailPopup"]);
  expect(periksa(LAYAR(popup("", "setGalat('x')")))).toHaveLength(1);
  expect(periksa(LAYAR(popup("error={galat}"), 'rinci ? "" : galat'))).toEqual([]);
  expect(periksa(LAYAR(popup("", "batal(rinci)")))).toEqual([]);   // jendelanya ditutup dulu
  expect(periksa(LAYAR(popup("", "load()")))).toEqual([]);
  // Jendelanya di berkas lain, tombolnya memanggil balik halamannya.
  const panel = { "features/x/Panel.jsx": "export default function Panel({ onHapus, error }) { return <><DetailPopup open error={error} footer={<Button onClick={onHapus} />} /><p /></>; }" };
  const pakai = (atr) => ({ ...panel, "features/x/Layar.jsx": LAYAR(`<Panel r={rinci} onHapus={() => hapus(rinci)} ${atr} />`)["features/x/Layar.jsx"].replace("import DetailPopup", 'import Panel from "./Panel";\nimport DetailPopup') });
  expect(periksa(pakai(""))).toEqual(["features/x/Layar.jsx Layar Panel"]);
  expect(periksa(pakai("error={galat}"))).toEqual([]);
  // Tabel yang jendelanya ada di dalamnya: hanya tombol yang dipakai di jendela itu, dan bukan yang menutup jendelanya dulu.
  const tabel = (tombol) => ({ ...pakai(""), "features/x/Panel.jsx": `export default function Panel({ onHapus }) { const [buka, setBuka] = useState(null);
    return <section><Button onClick={onHapus} />{buka && <DetailPopup open onClose={() => setBuka(null)} footer={<Button onClick={${tombol}} />} />}</section>; }` });
  expect(periksa(tabel("() => onHapus(buka)"))).toEqual(["features/x/Layar.jsx Layar Panel"]);
  expect(periksa(tabel("() => { setBuka(null); onHapus(buka); }"))).toEqual([]);
  expect(periksa(tabel("() => cetak(buka)"))).toEqual([]);
});

test("tombol di dalam jendela rincian melaporkan galatnya di jendela itu", () => {
  expect(periksa(semuaLayar())).toEqual([...BELUM].sort());
});
