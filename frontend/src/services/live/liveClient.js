// DS-T6 — klien "data seketika" untuk web (spec §5.5, §5.6-1).
//
// * Satu koneksi SSE `GET /api/live` per PERAMBAN, bukan per tab: tab pemimpin dipilih lewat `navigator.locks`
//   (kunci "kn-live" dipegang selama memimpin), sinyal dan status diteruskan ke tab lain lewat `BroadcastChannel`.
//   Tab pengikut hanya mendengar; tab yang baru bergabung menanyakan status pemimpin (`{type: "query"}`). Saat pemimpin
//   berhenti (tab ditutup / `stop()`), kunci lepas dan pengikut berikutnya menyambung sendiri.
// * `fetch` + pembaca aliran (bukan `EventSource`) supaya header `Authorization` dan `X-Live-Client` sama dengan axios.
// * Sambung ulang 1, 2, 5, 10, lalu 30 dtk (±20 %), direset setelah `hello`. 45 dtk tanpa byte → putus & sambung ulang.
//   `bye auth` / HTTP 401/403 → "off" tanpa sambung ulang. `bye disabled` (saklar `KN_LIVE=0`) → "off", dicoba lagi
//   diam-diam tiap 5 menit. `bye restart` / galat jaringan → sambung ulang dengan jeda.
// * Pelanggan menerima `{type: "change", signal}` per sinyal dan `{type: "resync"}` pada setiap `hello` sesudah klien
//   pernah "live" (tersambung ulang / ambil alih) atau `hello` ber-`resync: true` → muat ulang semua langganan.
// * `createLiveClient` murni: semua dependensi lingkungan disuntikkan. Singleton `liveClient` di bawah memasang bawaan
//   peramban; setiap global peramban dijaga `typeof … !== "undefined"` supaya impor di jest/jsdom aman.
import axios from "axios";

import { API } from "../apiClient";
import { createSseParser } from "./liveParse";
import { LIVE_TAB_ID } from "./liveTab";

/** Jeda sambung ulang per percobaan (nilai terakhir berulang), dikali acak 0,8–1,2 (±20 %). */
export const RECONNECT_DELAYS_MS = [1000, 2000, 5000, 10000, 30000];
/** Tanpa byte apa pun selama ini (detak server tiap 20 dtk) → koneksi dianggap putus. */
export const STALL_MS = 45000;
/** `bye disabled`: dicoba lagi tiap 5 menit sambil tetap "off" (layar memakai polling lama). */
export const DISABLED_RETRY_MS = 300000;
/** Nama kunci tab pemimpin (`navigator.locks`) dan nama kanal siaran antar-tab. */
export const LIVE_LOCK_NAME = "kn-live";
export const LIVE_CHANNEL_NAME = "kn-live";

const STATUS_SAH = new Set(["live", "connecting", "off"]);
const DIBATALKAN = Symbol("dibatalkan");
const noop = () => {};

/** Jeda (ms, dibulatkan) sebelum percobaan sambung ulang ke-`attempt` (0 = pertama sesudah putus). */
export function reconnectDelay(attempt, random = Math.random) {
  const n = Number.isFinite(attempt) && attempt > 0 ? Math.floor(attempt) : 0;
  const dasar = RECONNECT_DELAYS_MS[Math.min(n, RECONNECT_DELAYS_MS.length - 1)];
  const r = Number(random());
  const acak = Number.isFinite(r) ? Math.min(1, Math.max(0, r)) : 0.5;
  return Math.round(dasar * (0.8 + 0.4 * acak));
}

function daftar(kumpulan, fn) {
  if (typeof fn !== "function") return noop;
  const butir = { fn };
  kumpulan.add(butir);
  return () => { kumpulan.delete(butir); };
}

/**
 * @param {object} o
 * @param {(url: string, headers: object, signal: AbortSignal) => Promise<AsyncIterable<string>>} o.openStream
 *   membuka aliran; non-2xx → lempar galat ber-`status`.
 * @param {() => object} o.getHeaders header per percobaan (dibaca ulang tiap sambung → token terbaru).
 * @param {string} o.url
 * @param {{setTimeout: Function, clearTimeout: Function}} o.timers
 * @param {() => number} [o.random]
 * @param {{request: Function}|null} [o.locks] bentuk `navigator.locks`; tanpa ini → koneksi mandiri per klien.
 * @param {(() => BroadcastChannel)|null} [o.channelFactory] tanpa ini → koneksi mandiri per klien.
 * @param {(err: any) => void} [o.reportError] galat pelanggan/kanal (tidak pernah menghentikan klien).
 */
export function createLiveClient({
  openStream, getHeaders, url, timers, random = Math.random, locks = null, channelFactory = null, reportError = noop,
}) {
  const pelanggan = new Set();
  const pemantau = new Set();
  let status = "off";
  let putaran = null; // satu putaran per start(); null = berhenti
  let pernahLive = false; // sepanjang umur klien: hello berikutnya = tersambung ulang → resync
  let seqTerakhir = null; // seq terakhir yang dilihat → `Last-Event-ID`

  const lapor = (err) => {
    try { reportError(err); } catch (_) { /* pelapor sendiri gagal: abaikan */ }
  };
  const panggilSemua = (kumpulan, nilai) => {
    [...kumpulan].forEach((butir) => {
      try { butir.fn(nilai); } catch (err) { lapor(err); }
    });
  };
  const setStatus = (baru) => {
    if (!STATUS_SAH.has(baru) || baru === status) return;
    status = baru;
    panggilSemua(pemantau, baru);
  };
  const aktif = (p) => p === putaran && !p.berhenti;

  const kirimKanal = (p, pesan) => {
    if (!p.kanal || p.berhenti) return;
    try { p.kanal.postMessage(pesan); } catch (err) { lapor(err); }
  };
  // Pemimpin: berlaku lokal, lalu diteruskan ke tab pengikut.
  const statusPemimpin = (p, baru) => {
    if (!aktif(p)) return;
    setStatus(baru);
    kirimKanal(p, { type: "status", status: baru });
  };
  const sebarPemimpin = (p, pesan) => {
    if (!aktif(p)) return;
    panggilSemua(pelanggan, pesan);
    kirimKanal(p, { type: "event", payload: pesan });
  };

  // Pesan kanal. Pemimpin hanya menjawab pertanyaan status; pengikut menerapkan status & sinyal pemimpin.
  const pesanKanal = (p, ev) => {
    const pesan = ev && ev.data;
    if (!aktif(p) || !pesan || typeof pesan !== "object") return;
    if (p.peran === "pemimpin") {
      if (pesan.type === "query") kirimKanal(p, { type: "status", status });
      return;
    }
    if (pesan.type === "status" && STATUS_SAH.has(pesan.status)) {
      if (pesan.status === "live") pernahLive = true;
      setStatus(pesan.status);
      return;
    }
    const isi = pesan.type === "event" ? pesan.payload : null;
    if (isi && isi.type === "change" && isi.signal && typeof isi.signal === "object") {
      if (typeof isi.signal.seq === "number") seqTerakhir = isi.signal.seq;
      panggilSemua(pelanggan, isi);
    } else if (isi && isi.type === "resync") {
      panggilSemua(pelanggan, { type: "resync" });
    }
  };

  // Satu event server. Hasil: null = lanjut membaca; "auth" | "disabled" | "restart" = server mengakhiri koneksi.
  const eventServer = (p, ev) => {
    const data = ev.data && typeof ev.data === "object" ? ev.data : null;
    if (ev.event === "hello") {
      p.percobaan = 0;
      p.dimatikan = false;
      if (data && typeof data.seq === "number") seqTerakhir = data.seq;
      const resync = pernahLive || Boolean(data && data.resync === true);
      pernahLive = true;
      statusPemimpin(p, "live");
      if (resync) sebarPemimpin(p, { type: "resync" });
      return null;
    }
    if (ev.event === "change") {
      if (!data) return null;
      const seq = typeof data.seq === "number" ? data.seq : parseInt(ev.id, 10);
      if (Number.isFinite(seq)) seqTerakhir = seq;
      sebarPemimpin(p, { type: "change", signal: data });
      return null;
    }
    if (ev.event === "bye") {
      const alasan = data && data.reason;
      return alasan === "auth" || alasan === "disabled" ? alasan : "restart";
    }
    return null; // ping & event lain: cukup memulai ulang hitungan 45 dtk
  };

  // Satu koneksi sampai berakhir. Hasil: "ended" | "stall" | "error" | "auth" | "disabled" | "restart" | "stopped".
  const sambungSekali = async (p) => {
    const ctrl = new AbortController();
    p.ctrl = ctrl;
    let hasil = null;
    const akhiri = (alasan) => {
      if (!hasil) hasil = alasan;
      if (!ctrl.signal.aborted) ctrl.abort();
    };
    const dibatalkan = new Promise((resolve) => {
      ctrl.signal.addEventListener("abort", () => resolve(DIBATALKAN), { once: true });
    });
    let macet = null;
    const hitungMacet = () => {
      timers.clearTimeout(macet);
      macet = timers.setTimeout(() => akhiri("stall"), STALL_MS);
    };
    const umpan = createSseParser((ev) => {
      if (hasil || !aktif(p)) return;
      const alasan = eventServer(p, ev);
      if (alasan) akhiri(alasan);
    });
    let iterator = null;
    try {
      const headers = { ...(getHeaders() || {}) };
      if (seqTerakhir !== null) headers["Last-Event-ID"] = String(seqTerakhir);
      hitungMacet();
      const membuka = Promise.resolve().then(() => openStream(url, headers, ctrl.signal));
      const aliran = await Promise.race([membuka, dibatalkan]);
      if (aliran === DIBATALKAN) return hasil || "stopped";
      iterator = aliran[Symbol.asyncIterator]();
      for (;;) {
        // Berlomba dengan abort: stop()/macet tetap memutus walau aliran tidak menghormati sinyal.
        const langkah = await Promise.race([iterator.next(), dibatalkan]);
        if (langkah === DIBATALKAN || langkah.done) break;
        hitungMacet();
        umpan(typeof langkah.value === "string" ? langkah.value : String(langkah.value ?? ""));
        if (hasil) break;
      }
      return hasil || "ended";
    } catch (err) {
      if (hasil) return hasil;
      return err && (err.status === 401 || err.status === 403) ? "auth" : "error";
    } finally {
      timers.clearTimeout(macet);
      if (!ctrl.signal.aborted) ctrl.abort();
      if (iterator && typeof iterator.return === "function") {
        try { Promise.resolve(iterator.return()).catch(noop); } catch (_) { /* aliran sudah selesai */ }
      }
      if (p.ctrl === ctrl) p.ctrl = null;
    }
  };

  const tidur = (p, ms) => new Promise((resolve) => {
    const id = timers.setTimeout(() => { p.bangunkan = null; resolve(); }, ms);
    p.bangunkan = () => { timers.clearTimeout(id); p.bangunkan = null; resolve(); };
  });

  // Loop pemimpin (di dalam kunci bila ada): sambung → tunggu → sambung ulang, sampai stop() atau sesi tidak sah.
  const pimpin = async (p) => {
    if (!aktif(p)) return;
    p.peran = "pemimpin";
    statusPemimpin(p, "connecting");
    try {
      while (aktif(p)) {
        const hasil = await sambungSekali(p);
        if (!aktif(p)) break;
        if (hasil === "auth") {
          // Sesi tidak sah: tanpa sambung ulang. Kunci dilepas supaya tab lain (mis. sesudah login ulang) boleh mencoba.
          statusPemimpin(p, "off");
          p.terhenti = true;
          break;
        }
        if (hasil === "disabled" || p.dimatikan) {
          p.dimatikan = true;
          statusPemimpin(p, "off");
          await tidur(p, DISABLED_RETRY_MS);
        } else {
          statusPemimpin(p, "connecting");
          const jeda = reconnectDelay(p.percobaan, random);
          p.percobaan += 1;
          await tidur(p, jeda);
        }
      }
    } catch (err) {
      lapor(err);
      statusPemimpin(p, "off");
      p.terhenti = true;
    } finally {
      p.peran = "pengikut";
    }
  };

  const stop = () => {
    const p = putaran;
    putaran = null;
    if (p) {
      p.berhenti = true;
      if (p.ctrl) p.ctrl.abort();
      if (p.bangunkan) p.bangunkan();
      if (p.batalKunci) p.batalKunci.abort();
      if (p.kanal) {
        try {
          p.kanal.removeEventListener("message", p.dengar);
          p.kanal.close();
        } catch (err) {
          lapor(err);
        }
        p.kanal = null;
      }
    }
    setStatus("off");
  };

  const bukaKanal = () => {
    if (!locks || typeof locks.request !== "function" || typeof channelFactory !== "function") return null;
    try {
      return channelFactory() || null;
    } catch (err) {
      lapor(err);
      return null;
    }
  };

  const start = () => {
    if (putaran && !putaran.terhenti) return; // sudah berjalan
    if (putaran) stop(); // terhenti karena sesi tidak sah → mulai bersih (header dibaca ulang)
    const p = {
      berhenti: false, terhenti: false, peran: "pengikut", percobaan: 0, dimatikan: false,
      ctrl: null, bangunkan: null, kanal: null, dengar: null, batalKunci: null,
    };
    putaran = p;
    setStatus("connecting");
    const kanal = bukaKanal();
    if (!kanal) {
      pimpin(p); // tanpa kunci/kanal: koneksi mandiri
      return;
    }
    p.kanal = kanal;
    p.dengar = (ev) => pesanKanal(p, ev);
    kanal.addEventListener("message", p.dengar);
    kirimKanal(p, { type: "query" });
    p.batalKunci = new AbortController();
    Promise.resolve()
      .then(() => locks.request(LIVE_LOCK_NAME, { signal: p.batalKunci.signal }, () => (aktif(p) ? pimpin(p) : undefined)))
      .catch((err) => {
        // AbortError = stop() sebelum kunci diberikan. Galat lain (kunci tak tersedia) → koneksi mandiri.
        if (!aktif(p) || p.batalKunci.signal.aborted || p.terhenti || p.peran === "pemimpin") return;
        lapor(err);
        pimpin(p);
      });
  };

  return {
    start,
    stop,
    /** `fn({type: "change", signal})` / `fn({type: "resync"})`; mengembalikan fungsi berhenti berlangganan. */
    subscribe: (fn) => daftar(pelanggan, fn),
    /** `fn(status)` setiap status berubah; mengembalikan fungsi berhenti memantau. */
    onStatus: (fn) => daftar(pemantau, fn),
    get status() { return status; },
  };
}

/** `openStream` bawaan peramban: `fetch` + pembaca aliran + `TextDecoder` → iterator async potongan teks. */
export async function fetchSseStream(url, headers, signal) {
  if (typeof fetch === "undefined" || typeof TextDecoder === "undefined") {
    throw new Error("Peramban tidak mendukung fetch/TextDecoder");
  }
  const res = await fetch(url, {
    method: "GET",
    headers: { Accept: "text/event-stream", ...headers },
    credentials: "include",
    cache: "no-store",
    signal,
  });
  if (!res.ok) {
    if (res.body && typeof res.body.cancel === "function") res.body.cancel().catch(noop);
    const err = new Error(`Saluran seketika menjawab HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  if (!res.body || typeof res.body.getReader !== "function") throw new Error("Peramban tidak mendukung pembaca aliran");
  return bacaTeks(res.body.getReader(), new TextDecoder());
}

async function* bacaTeks(reader, decoder) {
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      yield decoder.decode(value, { stream: true }); // potongan kosong pun tetap "byte masuk" untuk hitungan 45 dtk
    }
    const ekor = decoder.decode();
    if (ekor) yield ekor;
  } finally {
    try { reader.cancel().catch(noop); } catch (_) { /* pembaca sudah dilepas */ }
  }
}

function headerBawaan() {
  const umum = axios && axios.defaults && axios.defaults.headers ? axios.defaults.headers.common || {} : {};
  const h = { "X-Live-Client": LIVE_TAB_ID };
  if (umum.Authorization) h.Authorization = umum.Authorization;
  return h;
}

/** Klien tunggal aplikasi. Belum menyambung sampai `liveClient.start()` dipanggil. */
export const liveClient = createLiveClient({
  openStream: fetchSseStream,
  getHeaders: headerBawaan,
  url: `${API}/live`,
  timers: { setTimeout: (fn, ms) => setTimeout(fn, ms), clearTimeout: (id) => clearTimeout(id) },
  random: () => Math.random(),
  locks: typeof navigator !== "undefined" && navigator.locks && typeof navigator.locks.request === "function"
    ? navigator.locks : null,
  channelFactory: typeof BroadcastChannel !== "undefined" ? () => new BroadcastChannel(LIVE_CHANNEL_NAME) : null,
  reportError: (err) => {
    if (typeof console !== "undefined") console.error("[live]", err);
  },
});
