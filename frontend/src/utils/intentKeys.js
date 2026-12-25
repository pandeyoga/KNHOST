import axios from "axios";

/**
 * G1-F (UANG-02) — aturan tunggal kunci kirim ulang (`Idempotency-Key`), dipakai `useIntentKey`, bayar banyak, dan antrean HP.
 *
 * Satu niat = satu kunci, sampai server memberi jawaban PASTI: berhasil, atau ditolak karena isinya (4xx). Selama hasilnya
 * belum pasti (jaringan putus, server sibuk/galat, "masih diproses", harus masuk lagi) kuncinya ditahan — juga kalau
 * form ditutup lalu dibuka lagi dengan isi yang sama — supaya percobaan berikutnya tidak membuat dokumen kedua.
 */
const KODE_SEMENTARA = new Set(["IDEMPOTENT_IN_PROGRESS", "IDEMPOTENT_STALE", "SAGA_IN_PROGRESS", "PROSES_DITERUSKAN", "SUDAH_TERCATAT"]);
const STATUS_SEMENTARA = new Set([401, 408, 425, 429]);
const SIMPANAN = "kn_niat_kirim";
const UMUR_MS = 24 * 60 * 60 * 1000;
const PALING_BANYAK = 60;

export const kodeGalat = (e) => { const d = e?.response?.data?.detail; return (d && typeof d === "object" && d.code) || ""; };
export const headerOf = (h, nama) => (typeof h?.get === "function" ? h.get(nama) : h?.[nama]);

/** true = belum pasti tercatat atau tidak → pakai kunci yang SAMA untuk mencoba lagi. */
export function belumPasti(e) {
  const r = e?.response;
  if (!r) return true;
  if (r.status >= 500 || STATUS_SEMENTARA.has(r.status)) return true;
  if (String(headerOf(r.headers, "x-idempotency-retry") || "").toLowerCase() === "true") return true;
  return r.status === 409 && KODE_SEMENTARA.has(kodeGalat(e));
}

export const kunciBaru = (prefix = "ik") => `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

/** Sidik isi (53 bit) — yang disimpan di peramban hanya sidiknya, bukan nominal atau nama. */
function sidik(teks) {
  let a = 0xdeadbeef; let b = 0x41c6ce57;
  for (let i = 0; i < teks.length; i += 1) {
    const c = teks.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}

const KOSONG = new Set(["", "{}", "[]", "null", '""']);
/** Alamat niat; "" bila isinya tidak bisa dikenali (mis. berkas), sehingga tidak diingat lintas form. */
function alamat(prefix, body) {
  if (typeof body !== "string" || KOSONG.has(body)) return "";   // termasuk niat yang belum pernah dikirim
  const pt = axios?.defaults?.headers?.common?.["X-Entity-Id"] || "";
  return `${prefix}|${pt}|${sidik(body)}`;
}
function baca() {
  try {
    const kini = Date.now();
    return Object.fromEntries(Object.entries(JSON.parse(sessionStorage.getItem(SIMPANAN) || "{}"))
      .filter(([, v]) => v && kini - v.t < UMUR_MS));
  } catch (_) { return {}; }
}
function tulis(m) {
  try {
    const baris = Object.entries(m).sort((x, y) => y[1].t - x[1].t).slice(0, PALING_BANYAK);
    sessionStorage.setItem(SIMPANAN, JSON.stringify(Object.fromEntries(baris)));
  } catch (_) { /* penyimpanan peramban penuh/ditutup: kunci tetap ditahan selama form terbuka */ }
}

export const kunciTertahan = (prefix, body) => { const a = alamat(prefix, body); return (a && baca()[a]?.k) || ""; };
export const tahanKunci = (prefix, body, key) => {
  const a = alamat(prefix, body); if (a) tulis({ ...baca(), [a]: { k: kunciTerakhir(key), t: Date.now() } });
};
export const lepasKunci = (prefix, body) => {
  const a = alamat(prefix, body); if (!a) return;
  const m = baca(); if (m[a]) { delete m[a]; tulis(m); }
};

/* ── Form yang sama atau form baru? (tinjauan P1) ─────────────────────────────────────────────────────────────────
 * Kunci yang ditahan membuat server memutar ulang jawaban lama. Di form yang SAMA itulah yang dimau: orang menekan ulang
 * karena jaringannya putus. Di form yang DIBUKA BARU, isian yang sama bisa berarti uang lain (toko membayar dua kali
 * jumlah yang sama), jadi jawabannya tidak boleh diterima begitu saja: `services/putarUlang.js` bertanya dulu.
 * Yang diingat: siapa pemakai pertama kunci itu (hook + wadah formnya di layar). Wadahnya sudah hilang dari layar, atau
 * hook-nya lain = form baru; ini juga mengenali modal yang kuncinya dipegang layar induk. */
const asal = new Map();       // kunci → { pemilik, wadah } pemakai pertamanya
const peminta = new Map();    // kunci → pemakai terakhirnya
const formBaru = new Set();   // kunci yang terakhir dipakai dari form yang dibuka baru
const pengganti = new Map();  // kunci lama → kunci sesudah "Ini pembayaran lain"
const POPUP = '[role="dialog"], .modal-overlay';
let klikan = null;            // tombol terakhir yang ditekan; Safari tidak memindahkan fokus ke tombol
if (typeof document !== "undefined") {
  document.addEventListener("click", (e) => {
    const t = e.target;
    if (t?.closest && !t.closest("[data-konfirmasi]")) klikan = t.closest("button, a, [role='button']") || t;
  }, true);
}
function wadahKirim() {
  if (typeof document === "undefined") return null;
  const titik = [klikan, document.activeElement].find((x) => x?.isConnected && x !== document.body);
  const popup = [...document.querySelectorAll(POPUP)].filter((x) => !x.closest("[data-konfirmasi]"));
  return titik?.closest?.(`${POPUP}, form`) || popup[popup.length - 1] || titik || null;
}

export const kunciTerakhir = (key) => { let k = key; while (pengganti.has(k)) k = pengganti.get(k); return k; };
/** Dipanggil tiap kali kunci dipakai mengirim. `baru` = kuncinya baru dibuat. */
export function catatPengirim(key, pemilik, baru) {
  const ini = { pemilik, wadah: wadahKirim() };
  peminta.set(key, ini);
  if (baru) asal.set(key, ini);
  const a = asal.get(key);
  if (a && a.pemilik === pemilik && a.wadah?.isConnected !== false) formBaru.delete(key); else formBaru.add(key);
}
export const dariFormBaru = (key) => formBaru.has(key);
/** Pengguna menyatakan "ini lain" → kunci baru milik form yang sedang bertanya; ingatan niatnya ikut pindah. */
export function gantiKunci(key) {
  const baru = kunciBaru(String(key).split("-")[0]);
  pengganti.set(key, baru);
  asal.set(baru, peminta.get(key) || {}); peminta.set(baru, asal.get(baru));
  tulis(Object.fromEntries(Object.entries(baca()).map(([a, v]) => [a, v.k === key ? { ...v, k: baru } : v])));
  return baru;
}
/** Niatnya selesai (berhasil / ditolak pasti): catatan pemakainya tidak diperlukan lagi. */
export function lupakanPengirim(key) {
  for (let k = key; k;) { const lanjut = pengganti.get(k); [asal, peminta, formBaru, pengganti].forEach((x) => x.delete(k)); k = lanjut; }   // eslint-disable-line no-loop-func
}
