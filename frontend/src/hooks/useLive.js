// DS-T7 — hook "data seketika" untuk layar web (spec §5.6-2, §5.6-6; anti-tujuan §2).
//
// `useLive(topics, onChange, {ids, debounceMs, enabled, anyEntity, minIntervalMs})` mendengar `liveClient` dan memanggil
// `onChange({quiet: true, signal})` bila sinyal relevan untuk layar ini:
// * cocok bila irisan `topics` ≠ ∅; bila layar memberi `ids`, `ids` sinyal harus beririsan, KECUALI sinyal tanpa `ids`
//   (sinyal umum / "banyak") → tetap cocok; sinyal `exact` milik PT lain disaring bila tab berada di satu PT (entitas
//   aktif ≠ "all") — KECUALI `anyEntity: true` (layar yang menampilkan baris lintas PT, mis. daftar kerja gudang; datanya
//   tetap disaring API). `resync` (sambung ulang) selalu cocok, `signal` = undefined.
// * `minIntervalMs` (pemuat berat, mis. `LIVE_HEAVY_MIN_MS`): jarak minimum antar-mulai panggilan. Sinyal di dalam jarak
//   dijadwalkan SATU kali di ujung jarak (tidak dibuang).
// * Sinyal digabung dalam jendela `debounceMs` (600 ms) yang dihitung dari sinyal PERTAMA dan tidak diperpanjang
//   sinyal berikutnya (debounce trailing dengan maxWait = debounceMs): ledakan sinyal → satu panggilan, aliran sinyal
//   tanpa henti tetap dimuat paling lambat 600 ms kemudian, bukan ditunda selamanya.
// * Paling banyak satu panggilan berjalan: bila `onChange` mengembalikan promise, sinyal yang datang selama itu
//   menghasilkan tepat satu panggilan susulan (juga digabung 600 ms) sesudah promise selesai. Promise yang menggantung
//   dianggap selesai sesudah `LIVE_CALL_TIMEOUT_MS` (30 dtk) supaya muat ulang berikutnya tidak tertahan selamanya.
// * Tab tersembunyi tidak memanggil; layar ditandai basi lalu dipanggil sekali begitu tab terlihat lagi.
// * `onChange`/`topics`/`ids` terbaru disimpan di ref: berlangganan sekali per pasang, dan ulang hanya bila
//   aktif/nonaktif berubah.
import { BATAS_JAWABAN_MS } from "../utils/batasTunggu";
import { useEffect, useRef, useSyncExternalStore } from "react";

import axios from "../services/apiClient";
import { liveClient } from "../services/live/liveClient";

/** Jeda gabung sinyal di klien (spec: 600 ms). */
export const LIVE_DEBOUNCE_MS = 600;
/** Lama sorot baris baru sesudah muat ulang diam (spec §5.6-3; animasi CSS `kn-live-fresh` di styles/live.css sama). */
export const LIVE_FRESH_MS = 3000;
/** Batas aman satu panggilan `onChange` ber-promise: lewat ini dianggap selesai supaya permintaan yang menggantung tidak
 *  menahan muat ulang berikutnya selamanya (hasil lambatnya tetap diabaikan `reqSeq` di pemanggil). */
export const LIVE_CALL_TIMEOUT_MS = BATAS_JAWABAN_MS;
/** Polling cadangan selama saluran "live" (spec §5.10: 5 menit); saat tidak tersambung layar memakai iramanya sendiri. */
export const LIVE_FALLBACK_MS = 300000;
/** Jarak minimum antar-muat ulang untuk pemuat berat (`minIntervalMs`; ulasan akhir B3: layar stok, saldo ≤ 2000 baris). */
export const LIVE_HEAVY_MIN_MS = 5000;

const daftarTeks = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === "string" && x) : []);

/** Entitas aktif tab ini (header axios dari `setActiveEntity`); "" bila belum ada. */
function entitasAktif() {
  const umum = axios && axios.defaults && axios.defaults.headers ? axios.defaults.headers.common : null;
  const v = umum ? umum["X-Entity-Id"] : "";
  return typeof v === "string" ? v : "";
}

/**
 * Apakah sinyal `change` relevan untuk layar dengan `topics`/`ids` ini di entitas aktif `entitas`.
 * Entitas kosong (header belum dipasang) diperlakukan seperti "all": lebih baik satu muat ulang lewat API yang tetap
 * tersaring daripada layar yang tidak pernah berubah.
 */
export function signalMatches(signal, topics, ids, entitas) {
  if (!signal || typeof signal !== "object") return false;
  const mau = daftarTeks(topics);
  const topik = daftarTeks(signal.topics);
  if (!topik.some((t) => mau.includes(t))) return false;
  const saring = daftarTeks(ids);
  const idSinyal = daftarTeks(signal.ids);
  if (saring.length && idSinyal.length && !idSinyal.some((i) => saring.includes(i))) return false;
  if (signal.exact === true && entitas && entitas !== "all") {
    if (!daftarTeks(signal.entity_ids).includes(entitas)) return false;
  }
  return true;
}

const tersembunyi = () => typeof document !== "undefined" && document.visibilityState === "hidden";

function laporGalat(err) {
  if (typeof console !== "undefined") console.error("[live]", err);
}

/**
 * @param {string[]} topics topik yang membuat layar ini memuat ulang
 * @param {({quiet: true, signal?: object}) => any} onChange boleh mengembalikan promise (dihitung "sedang memuat")
 * @param {{ids?: string[], debounceMs?: number, enabled?: boolean, anyEntity?: boolean, minIntervalMs?: number}} [opsi]
 */
export function useLive(topics, onChange, {
  ids, debounceMs = LIVE_DEBOUNCE_MS, enabled = true, anyEntity = false, minIntervalMs = 0,
} = {}) {
  const terbaru = useRef({ topics, onChange, ids, debounceMs, anyEntity, minIntervalMs });
  useEffect(() => {
    terbaru.current = { topics, onChange, ids, debounceMs, anyEntity, minIntervalMs };
  });

  const aktif = Boolean(enabled) && daftarTeks(topics).length > 0;

  useEffect(() => {
    if (!aktif) return undefined;
    // Keadaan satu langganan; dibuang saat dilepas sehingga promise yang masih berjalan tidak menjadwalkan apa pun.
    const st = {
      hidup: true, jam: null, sinyal: undefined, resync: false, berjalan: false, susulan: false, basi: false,
      panggilan: null, batas: null, // token panggilan berjalan + jam batas amannya
      mulai: null, // Date.now() saat panggilan terakhir dimulai (jarak minimum `minIntervalMs`)
    };

    // Sisa jarak minimum sejak panggilan terakhir dimulai (0 bila tanpa `minIntervalMs` atau sudah lewat).
    const sisaJarak = () => {
      const jarak = Number(terbaru.current.minIntervalMs);
      if (!(Number.isFinite(jarak) && jarak > 0) || st.mulai === null) return 0;
      return Math.max(0, st.mulai + jarak - Date.now());
    };
    const pasangJam = (ms) => {
      if (st.jam !== null) clearTimeout(st.jam);
      st.jam = setTimeout(jalankan, ms);
    };
    const selesai = () => {
      st.berjalan = false;
      if (!st.hidup || !st.susulan) return;
      st.susulan = false;
      jadwalkan();
    };
    function jalankan() {
      st.jam = null;
      if (!st.hidup) return;
      if (tersembunyi()) { st.basi = true; return; }
      if (st.berjalan) { st.susulan = true; return; }
      // Sinyal cocok terakhir di jendela ini; resync di jendela yang sama = muat ulang penuh → tanpa sinyal.
      const signal = st.resync ? undefined : st.sinyal;
      st.sinyal = undefined;
      st.resync = false;
      st.berjalan = true;
      st.mulai = Date.now();
      // Token per panggilan: yang pertama datang (promise selesai atau batas aman) mengakhiri panggilan ini; promise
      // lama yang baru selesai sesudah batas tidak mengakhiri panggilan berikutnya.
      const token = {};
      st.panggilan = token;
      const akhiri = () => {
        if (st.panggilan !== token) return;
        st.panggilan = null;
        if (st.batas !== null) { clearTimeout(st.batas); st.batas = null; }
        selesai();
      };
      let hasil;
      try {
        const fn = terbaru.current.onChange;
        hasil = typeof fn === "function" ? fn({ quiet: true, signal }) : undefined;
      } catch (err) {
        laporGalat(err);
        hasil = undefined;
      }
      if (hasil && typeof hasil.then === "function") {
        st.batas = setTimeout(akhiri, LIVE_CALL_TIMEOUT_MS);
        Promise.resolve(hasil).catch(laporGalat).then(akhiri);
      } else {
        akhiri();
      }
    }
    // Jendela gabung dimulai oleh sinyal pertama dan tidak diperpanjang (lihat kepala berkas).
    function jadwalkan() {
      if (!st.hidup) return;
      if (tersembunyi()) {
        st.basi = true;
        if (st.jam !== null) { clearTimeout(st.jam); st.jam = null; }
        return;
      }
      if (st.berjalan) { st.susulan = true; return; }
      if (st.jam !== null) return;
      const ms = Number(terbaru.current.debounceMs);
      pasangJam(Math.max(Number.isFinite(ms) && ms >= 0 ? ms : LIVE_DEBOUNCE_MS, sisaJarak()));
    }

    const dengar = (pesan) => {
      if (!st.hidup || !pesan || typeof pesan !== "object") return;
      if (pesan.type === "resync") {
        st.resync = true; // sambung ulang: apa pun bisa berubah, tidak ada satu sinyal yang mewakili
        jadwalkan();
        return;
      }
      if (pesan.type !== "change") return;
      const { topics: t, ids: i, anyEntity: lintasPt } = terbaru.current;
      if (!signalMatches(pesan.signal, t, i, lintasPt ? "" : entitasAktif())) return;
      st.sinyal = pesan.signal;
      jadwalkan();
    };
    const lihat = () => {
      if (!st.hidup || tersembunyi() || !st.basi) return;
      st.basi = false;
      if (st.berjalan) { st.susulan = true; return; }
      pasangJam(sisaJarak()); // satu tik (tidak perlu digabung lagi), atau ujung jarak minimum pemuat berat
    };

    const lepas = liveClient.subscribe(dengar);
    if (typeof document !== "undefined") document.addEventListener("visibilitychange", lihat);
    return () => {
      st.hidup = false;
      if (st.jam !== null) clearTimeout(st.jam);
      if (st.batas !== null) clearTimeout(st.batas);
      st.jam = null;
      st.batas = null;
      st.panggilan = null;
      if (typeof document !== "undefined") document.removeEventListener("visibilitychange", lihat);
      if (typeof lepas === "function") lepas();
    };
  }, [aktif]);
}

const pantauStatus = (fn) => liveClient.onStatus(() => fn());
const bacaStatus = () => liveClient.status;

/** Status saluran seketika: "live" | "connecting" | "off". */
export function useLiveStatus() {
  return useSyncExternalStore(pantauStatus, bacaStatus, bacaStatus);
}

export default useLive;
