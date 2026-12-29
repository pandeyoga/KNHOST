import axios from "axios";
import { API } from "../services/apiClient";
import { apiErrorText } from "./apiError";
import { kalimatTercatat, keteranganDari } from "../services/putarUlang";
import { belumPasti, catatPengirim, dariFormBaru, kodeGalat, kunciTerakhir, kunciTertahan, lepasKunci, lupakanPengirim, tahanKunci } from "./intentKeys";
import { buangFoto, fotoDititip, pasangFoto, titipIsi } from "./fotoTitipan";

/**
 * Antrean kirim HP — aksi disimpan lokal saat sinyal hilang, dikirim berurutan saat tersambung lagi.
 * Setiap aksi membawa Idempotency-Key unik → server menolak dobel walau dikirim ulang.
 *
 * G1-F (UANG-04) — antrean TIDAK PERNAH membuang isian sendiri. Butir hanya hilang bila server menyatakan berhasil atau
 * pengguna menekan Hapus:
 *  · server tidak terjangkau / sibuk (jaringan putus, 502/503/504, 429) → tetap antre, dicoba lagi dengan jeda;
 *  · server menolak atau galat → tetap di antrean dengan `galat` ("Perlu diperbaiki"), menunggu Buka / Kirim lagi / Hapus.
 *    Aksi berikutnya untuk TUGAS yang sama ikut menunggu (Selesai tidak boleh mendahului Terima yang gagal).
 * Kunci lama dipakai lagi selama hasilnya belum pasti; ditolak pasti atau isinya diubah → kunci baru (`intentKeys.js`).
 * Kiriman otomatis bertanda `X-Idempotency-Auto`: dokumen lamanya sudah batal → server menolak, pemakainya yang memutuskan.
 * Butir ber-`tanya` (kuncinya dari form lama) yang ternyata sudah tercatat juga tidak ditulis berhasil begitu saja.
 * G3-C — kiriman bertanda `titip`: isi foto (`data.photos[].data`) tidak ditulis di antrean, melainkan dititip di `fotoTitipan` dan
 * dipasang lagi saat dikirim.
 * G3-C — orang lain sudah mengerjakan barang yang sama (`BENTROK`): server menolak, dan pemakainya memilih hasil mana yang
 * dipakai ("Perlu diperiksa ulang"). Mengirim lagi begitu saja tidak ditawarkan karena pasti ditolak lagi.
 * G7-T2 — tiap kiriman menyebut umurnya dalam detik (`X-Antre-Detik`, dihitung dari jam HP sendiri), supaya server tahu hitungan opname
 * mana yang dibuat sebelum barangnya berubah. Yang ditolak karena itu (`HITUNG_LAGI`) digantikan pindaian baru (`usang`).
 */
const Q_KEY = "kn_offline_queue";
const R_KEY = "kn_offline_results";
const JEDA_MS = [5000, 15000, 30000, 60000, 120000];
const TAK_TERJANGKAU = new Set([401, 408, 425, 429, 502, 503, 504]);
const PALING_BANYAK_COBA = 5;   // dokumen yang terus "sedang diproses" → minta pengguna memeriksa
const listeners = new Set();

const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || "[]"); } catch (_) { return []; } };
const write = (k, v) => { localStorage.setItem(k, JSON.stringify(v)); listeners.forEach((fn) => fn()); };
export const newKey = () => (window.crypto?.randomUUID ? window.crypto.randomUUID() : `k-${Date.now()}-${Math.random().toString(16).slice(2)}`);
export const isNetworkError = (e) => !e?.response || e.code === "ERR_NETWORK";
export const pending = () => read(Q_KEY);
export const results = () => read(R_KEY);
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const clearResults = () => write(R_KEY, []);
export const removePending = (key) => {
  const q = read(Q_KEY); const sisa = q.filter((it) => it.key !== key);
  write(Q_KEY, sisa);
  const dipakai = new Set(sisa.flatMap((it) => fotoDititip(it.data)));
  const lepas = q.filter((it) => it.key === key).flatMap((it) => fotoDititip(it.data)).filter((id) => !dipakai.has(id));
  if (lepas.length) buangFoto(lepas);
};
/** Selalu baca-ubah-tulis satu butir: aksi yang masuk antrean selagi sinkron berjalan tidak tertimpa. */
const ubah = (key, fn) => write(Q_KEY, read(Q_KEY).map((it) => (it.key === key ? fn(it) : it)));

/** KN-D26 — konteks badan usaha SAAT DIREKAM ikut disimpan & dipakai saat sinkron (bukan yang aktif nanti). */
const entityNow = () => axios.defaults.headers.common["X-Entity-Id"] || "";
/** FIX-1 (audit B1 UI-39) — antrean milik PENGGUNA perekamnya: di HP bersama, pengguna berikutnya tidak boleh
 *  mengirim pindaian orang sebelumnya atas namanya (token dia). Butir pengguna lain menunggu pemiliknya login lagi. */
const userNow = () => { try { return JSON.parse(localStorage.getItem("kn_user") || "null")?.id || ""; } catch (_) { return ""; } };
export const milikSaya = (it) => !(it.user_id && it.user_id !== userNow());

export function enqueue(item) {
  const q = read(Q_KEY);
  q.push({ dibuat_at: new Date().toISOString(), ...item, entity_id: item.entity_id ?? entityNow(), user_id: item.user_id ?? userNow(), queued_at: new Date().toISOString() });
  write(Q_KEY, q);
  return item.key;
}

function pushResult(r) {
  const rs = read(R_KEY);
  rs.unshift({ ...r, at: new Date().toISOString() });
  write(R_KEY, rs.slice(0, 20));
}

/** Aksi pada tugas gudang yang sama saling bergantung: "/api/inbound/tasks/T1/complete" → "/tasks/T1". */
const tugasOf = (it) => (String(it.url || "").match(/\/tasks\/[^/?]+/) || [""])[0];

/** Butir yang menunggu karena aksi sebelumnya untuk tugas yang sama perlu diperbaiki. */
export function tertahan(q = pending()) {
  const macet = new Set(); const out = new Set();
  q.forEach((it) => {
    const t = tugasOf(it);
    if (it.galat) { if (t) macet.add(t); } else if (t && macet.has(t)) out.add(it.key);
  });
  return out;
}

/** Kode penolakan → tulisan pilihannya, dan isi kiriman bila tetap mau dipakai (`d` = isi lama, `g` = galatnya). Hasil roll yang tidak
 *  difoto menyebutnya terang-terangan (`photos: []`), supaya foto petugas lain tidak menempel ke hasil ini. */
const setujuiBaru = (d, g) => ({ ...d, items: (d.items || []).map((i) => {
  const baru = (g.harga || []).find((h) => h.product_id === i.product_id && h.unit === i.unit);
  return baru ? { ...i, harga_dilihat: baru.baru } : i;
}), ...(g.syarat ? { syarat_dilihat: { payment_term_code: g.syarat.payment_term_code, tanpa_ppn: g.syarat.tanpa_ppn } } : {}) });
const BENTROK = {
  BARIS_BERUBAH: { ya: "Pakai hasil saya", tidak: "Pakai yang tercatat", isi: (d, g) => ({ photos: [], ...d, seen: [...(d.seen || []), g.tercatat?.at].filter(Boolean) }) },
  // PP-08 (PG-770), PP-10 — harga, termin, atau PPN berubah selagi pesanannya antre: pemesannya menyetujui yang baru atau membuang pesanannya
  HARGA_BERUBAH: { ya: "Setuju harga baru", tidak: "Hapus pesanan ini", isi: setujuiBaru },
  SYARAT_BERUBAH: { ya: "Setuju syarat baru", tidak: "Hapus pesanan ini", isi: setujuiBaru },
  RAK_BERUBAH: { ya: "Tetap taruh di sini", tidak: "Biarkan di rak itu", isi: ({ seen_bin_id: _lama, ...d }) => d },
};
/** Hitungannya sudah kedaluwarsa menurut server: mengirimnya lagi pasti ditolak, yang diperlukan pindaian baru. */
export const usang = (it) => it?.galat?.kode === "HITUNG_LAGI";
const umurDetik = (it) => Math.max(0, Math.ceil((Date.now() - Date.parse(it.dibuat_at || it.queued_at)) / 1000)) || 0;
export const bentrok = (it) => (it?.galat && BENTROK[it.galat.kode]) || null;

let syncing = false;
let mintaLagi = false;
let pengingat = null;
function cobaNanti(percobaan) {
  clearTimeout(pengingat);
  pengingat = setTimeout(() => { syncQueue(); }, JEDA_MS[Math.min(Math.max(percobaan, 1), JEDA_MS.length) - 1]);
}

/** Kirim antrean berurutan. Berhenti bila server tidak terjangkau; butir yang ditolak ditandai dan dilewati. */
export async function syncQueue() {
  if (syncing) { mintaLagi = true; return { sent: 0 }; }
  if (!navigator.onLine) return { sent: 0 };
  syncing = true; mintaLagi = false;
  let sent = 0;
  const lewat = new Set();   // sudah dicoba pada putaran ini
  const tandai = (it, galat) => ubah(it.key, (x) => ({ ...x, catatan: "", galat: { ...galat, at: new Date().toISOString() } }));
  try {
    for (;;) {
      const q = read(Q_KEY).filter(milikSaya);
      const tunggu = tertahan(q);
      const dicoba = new Set(q.filter((x) => lewat.has(x.key)).map(tugasOf).filter(Boolean));
      const it = q.find((x) => !x.galat && !lewat.has(x.key) && !tunggu.has(x.key) && !dicoba.has(tugasOf(x)));
      if (!it) break;
      // KN-D26 — X-Entity-Id dari saat perekaman; antrean lama tanpa jejak entitas tidak dikirim ke PT yang kebetulan
      // aktif supaya pindaian tidak masuk buku PT lain.
      if (!it.entity_id) {
        tandai(it, { status: 0, pasti: true, detail: "Aksi ini direkam tanpa badan usaha, jadi belum dikirim. Pilih badan usaha yang benar, lalu tekan Kirim lagi." });
        continue;
      }
      let isi = it.data;
      try { isi = await pasangFoto(it.data); } catch (e) { tandai(it, { status: 0, pasti: true, detail: e.message }); continue; }
      try {
        const res = await axios({ method: it.method || "post", url: it.url, data: isi, params: it.params,
                                  headers: { "Idempotency-Key": it.key, "X-Entity-Id": it.entity_id, "X-Idempotency-Auto": "true", "X-Antre-Detik": String(umurDetik(it)) } });
        const replay = res.headers?.["x-idempotent-replay"] === "true";
        if (replay && it.tanya) {
          tandai(it, { status: 409, pasti: true, detail: `${kalimatTercatat(it.url, keteranganDari(res))}. Tekan Hapus bila memang yang itu, atau Kirim lagi bila ini yang lain.` });
          continue;
        }
        removePending(it.key);
        pushResult({ ok: true, label: it.label, key: it.key, status: res.status, replay, detail: res.data?.message || "" });
        sent += 1;
      } catch (e) {
        const status = e.response?.status || 0;
        const ke = (it.percobaan || 0) + 1;
        const detail = e.response?.data?.detail?.tanya || apiErrorText(e, "Server menolak aksi ini.");   // BM-1 — pertanyaan yang tombolnya ada di kartunya
        if (isNetworkError(e) || TAK_TERJANGKAU.has(status)) {
          ubah(it.key, (x) => ({ ...x, percobaan: ke, catatan: status === 401 ? "Sesi berakhir. Masuk lagi supaya aksi ini terkirim."
            : "Server belum menjawab. Dicoba lagi otomatis." }));
          if (status !== 401) cobaNanti(ke);
          break;
        }
        const sebentar = status === 409 && belumPasti(e) && e.response?.data?.detail?.code !== "IDEMPOTENT_STALE";
        if (sebentar && ke < PALING_BANYAK_COBA) {   // dokumennya sedang diproses: aksi lain jalan terus
          ubah(it.key, (x) => ({ ...x, percobaan: ke, catatan: "Masih diproses server. Dicoba lagi otomatis." }));
          lewat.add(it.key); cobaNanti(ke);
        } else tandai(it, { status, pasti: !belumPasti(e), detail, kode: kodeGalat(e), ...(e.response?.data?.detail?.options?.length ? { opsi: e.response.data.detail.options } : {}),   // VP-3 — pilihan servernya bisa dijawab dari antrean
          ...(["HARGA_BERUBAH", "SYARAT_BERUBAH"].includes(kodeGalat(e)) ? { harga: e.response.data.detail.items || [], syarat: e.response.data.detail.syarat || null } : {}),
          ...(e.response?.data?.detail?.tercatat ? { tercatat: e.response.data.detail.tercatat } : {}) });
      }
    }
  } finally { syncing = false; }
  if (mintaLagi) { mintaLagi = false; const r = await syncQueue(); return { sent: sent + r.sent }; }
  return { sent };
}

/** Tombol "Kirim lagi". Ditolak pasti → kunci baru (server memutar ulang penolakan lama untuk kunci yang sama). */
export async function kirimLagi(key) {
  ubah(key, (it) => ({ ...it, key: it.galat?.pasti ? newKey() : it.key, entity_id: it.entity_id || (entityNow() === "all" ? "" : entityNow()),
    galat: null, catatan: "", percobaan: 0 }));
  return syncQueue();
}

/** Isian diperbaiki dari "Buka" → niat baru (kunci baru), lalu dikirim. */
export async function perbaikiIsi(key, { data, params, baris }) {
  const baru = newKey();
  ubah(key, (it) => ({ ...it, data, params, ...(baris ? { baris } : {}), key: baru, galat: it.galat ? { ...it.galat, pasti: false } : null }));
  return kirimLagi(baru);
}

/** Kiriman yang bentrok tetap dipakai, sesudah pemakainya melihat hasil yang sudah tercatat. */
export async function tetapKirim(key) {
  const it = pending().find((x) => x.key === key);
  const b = bentrok(it);
  return b ? perbaikiIsi(key, { data: b.isi(it.data, it.galat), params: it.params, baris: it.baris }) : null;
}

/** POST dengan Idempotency-Key; bila jaringan putus → masuk antrean, kembalikan {queued:true}.
 *  Tanpa `idempotencyKey`, kuncinya mengikuti isi: ditekan lagi sesudah server galat = kunci yang sama. `baris` = nama
 *  baris barang untuk ditampilkan bila isiannya perlu diperbaiki. `titip` = fotonya dititip terpisah (banyak roll, banyak foto);
 *  `pt` = badan usaha dokumennya bila berbeda dari yang sedang dipilih. */
export async function offlinePost(url, data, { params, label, idempotencyKey, baris, titip = false, pt = "" } = {}) {
  const niat = idempotencyKey ? null : [`hp:${url}`, JSON.stringify({ data, params })];
  const lama = niat ? kunciTertahan(...niat) : "";
  const key = idempotencyKey || lama || newKey();  // KN-E49 — kunci per niat, bukan per ketukan
  if (niat) { catatPengirim(key, niat[0], !lama); tahanKunci(...niat, key); }
  const lepas = () => { if (niat) { lepasKunci(...niat); lupakanPengirim(key); } };
  const dibuat_at = new Date().toISOString();   // sinyal lemah bisa menunggu lama sebelum dinyatakan putus
  try {
    const res = await axios.post(url, data, { params, headers: { "Idempotency-Key": key, ...(pt ? { "X-Entity-Id": pt } : {}) } });
    lepas();
    return { queued: false, data: res.data, status: res.status };
  } catch (e) {
    if (!isNetworkError(e)) {
      if (!belumPasti(e)) lepas();
      throw e;
    }
    enqueue({ key: kunciTerakhir(key), method: "post", url, data: titip ? await titipIsi(data) : data, params, label, dibuat_at, ...(pt ? { entity_id: pt } : {}), ...(baris ? { baris } : {}), ...(dariFormBaru(key) ? { tanya: true } : {}) });
    lepas();   // kuncinya kini milik antrean; isian sama berikutnya = aksi baru
    cobaNanti(1);   // sinyal lemah sering tidak ditandai "terputus" oleh HP: jangan menunggu tanda tersambung
    return { queued: true, key };
  }
}

/** Jejak pindai saat offline: dicatat ke server begitu online (POST /rfid/roll-scans). */
export const queueScan = (code, extra = {}) => enqueue({ key: newKey(), method: "post", url: `${API}/rfid/roll-scans`, data: { code, ...extra, scanned_at: new Date().toISOString() }, label: `Pindai ${code}` });

if (typeof window !== "undefined") {
  window.addEventListener("online", () => { syncQueue(); });
}
