// DS-T6 — klien "data seketika" untuk web (spec §5.5, §5.6-1).
//
// * Satu koneksi SSE `GET /api/live` per PERAMBAN per identitas: tab pemimpin memegang kunci `navigator.locks` dan
//   meneruskan sinyal & status lewat `BroadcastChannel`; keduanya bernama `kn-live:<hash Authorization>` (dihitung tiap
//   start(), tanpa teks token), jadi tab dengan sesi berbeda tidak berbagi koneksi. Pengikut hanya mendengar; tab baru
//   menanyakan status (`query`). Pemimpin pamit (`leave`) saat stop()/pagehide; kunci lepas saat tab ditutup.
// * Pengawas pengikut: pemimpin mengumumkan ulang statusnya di setiap detak server (20 dtk). Pengikut "live" yang 45 dtk
//   tidak mendengar apa pun → "connecting" lalu merebut kunci (pemimpin beku, mis. tab latar di HP). Pemimpin yang
//   kuncinya direbut turun menjadi pengikut dan antre lagi.
// * `fetch` + pembaca aliran (bukan `EventSource`) supaya header `Authorization` dan `X-Live-Client` sama dengan axios.
// * Sambung ulang 1, 2, 5, 10, lalu 30 dtk (±20 %). Jeda direset hanya setelah koneksi terbukti stabil (detak pertama
//   atau 30 dtk tersambung), bukan saat `hello`. 45 dtk tanpa byte → putus & sambung ulang. `bye auth` / HTTP 401/403 →
//   "off" tanpa sambung ulang dan kanal ditutup. `bye disabled` (saklar `KN_LIVE=0`) → "off", dicoba lagi tiap 5 menit.
// * Pelanggan menerima `{type: "change", signal}` dan `{type: "resync"}`. Resync dikirim pada setiap `hello` KECUALI
//   jawaban percobaan pertama sebuah putaran start() yang belum didahului gagal, "off", atau pemimpin lain (stop()
//   memulai putaran baru), dan selalu pada `hello` ber-`resync: true`.
// * `createLiveClient` murni: semua dependensi lingkungan disuntikkan. Singleton `liveClient` di bawah memasang bawaan
//   peramban; setiap global peramban dijaga `typeof … !== "undefined"` supaya impor di jest/jsdom aman.
import axios from "axios";

import { API } from "../apiClient";
import { createSseParser } from "./liveParse";
import { LIVE_TAB_ID } from "./liveTab";

/** Jeda sambung ulang per percobaan (nilai terakhir berulang), dikali acak 0,8–1,2 (±20 %). */
export const RECONNECT_DELAYS_MS = [1000, 2000, 5000, 10000, 30000];
/** Tanpa byte (pemimpin) atau tanpa kabar pemimpin (pengikut "live") selama ini → dianggap putus. */
export const STALL_MS = 45000;
/** Tersambung selama ini (atau sampai detak pertama) → koneksi stabil, jeda sambung ulang direset. */
export const STABLE_MS = 30000;
/** `bye disabled`: dicoba lagi tiap 5 menit sambil tetap "off" (layar memakai polling lama). */
export const DISABLED_RETRY_MS = 300000;
/** Awalan nama kunci tab pemimpin & kanal siaran; akhirannya hash identitas (`liveScopeName`). */
export const LIVE_NAME_PREFIX = "kn-live";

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

/** Nama kunci/kanal per identitas: `kn-live:` + FNV-1a 32-bit header Authorization (base36; token tidak terbaca). */
export function liveScopeName(authorization) {
  const teks = String(authorization || "");
  let h = 0x811c9dc5;
  for (let i = 0; i < teks.length; i += 1) {
    h ^= teks.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return `${LIVE_NAME_PREFIX}:${(h >>> 0).toString(36)}`;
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
 * @param {((name: string) => BroadcastChannel)|null} [o.channelFactory] tanpa ini → koneksi mandiri per klien.
 * @param {{addEventListener: Function, removeEventListener: Function}|null} [o.pageEvents] sumber `pagehide` (window).
 * @param {(err: any) => void} [o.reportError] galat pelanggan/kanal (tidak pernah menghentikan klien).
 */
export function createLiveClient({
  openStream, getHeaders, url, timers, random = Math.random, locks = null, channelFactory = null, pageEvents = null,
  reportError = noop,
}) {
  const pelanggan = new Set();
  const pemantau = new Set();
  let status = "off";
  let putaran = null; // satu putaran per start(); null = berhenti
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
  const memimpin = (p) => aktif(p) && Boolean(p.tiketPimpin) && !p.tiketPimpin.lepas;

  const kirimKanal = (p, pesan) => {
    if (!p.kanal || p.berhenti) return;
    try { p.kanal.postMessage(pesan); } catch (err) { lapor(err); }
  };
  // Pemimpin: berlaku lokal, lalu diteruskan ke tab pengikut.
  const statusPemimpin = (p, baru) => {
    if (!memimpin(p)) return;
    setStatus(baru);
    kirimKanal(p, { type: "status", status: baru });
  };
  const sebarPemimpin = (p, pesan) => {
    if (!memimpin(p)) return;
    panggilSemua(pelanggan, pesan);
    kirimKanal(p, { type: "event", payload: pesan });
  };

  // Pengawas pengikut, hanya selama "live": pemimpin live mengumumkan ulang statusnya di setiap detak server.
  const awasi = (p) => {
    timers.clearTimeout(p.pengawas);
    p.pengawas = null;
    if (!aktif(p) || p.terhenti || p.peran !== "pengikut" || status !== "live") return;
    p.pengawas = timers.setTimeout(() => {
      p.pengawas = null;
      if (!aktif(p) || p.terhenti || p.peran !== "pengikut") return;
      setStatus("connecting");
      p.perluResync = true;
      mintaKunci(p, true); // pemimpin diam (mis. tab latar dibekukan): rebut kunci
    }, STALL_MS);
  };

  // Pesan kanal. Pemimpin hanya menjawab pertanyaan status; pengikut menerapkan status & sinyal pemimpin.
  const pesanKanal = (p, ev) => {
    const pesan = ev && ev.data;
    if (!aktif(p) || p.terhenti || !pesan || typeof pesan !== "object") return;
    if (p.peran === "pemimpin") {
      if (pesan.type === "query") kirimKanal(p, { type: "status", status });
      return;
    }
    const isi = pesan.type === "event" && pesan.payload && typeof pesan.payload === "object" ? pesan.payload : null;
    if (pesan.type === "leave") setStatus("connecting");
    else if (pesan.type === "status" && STATUS_SAH.has(pesan.status)) setStatus(pesan.status);
    else if (isi && isi.type === "change" && isi.signal && typeof isi.signal === "object") {
      if (typeof isi.signal.seq === "number") seqTerakhir = isi.signal.seq;
      panggilSemua(pelanggan, isi);
    } else if (isi && isi.type === "resync") panggilSemua(pelanggan, { type: "resync" });
    else return; // `query` tab lain / pesan asing
    p.perluResync = true; // ada pemimpin lain: bila nanti mengambil alih, hello pertamanya = sambung ulang
    awasi(p);
  };

  // Satu event server. Hasil: null = lanjut membaca; "auth" | "disabled" | "restart" = server mengakhiri koneksi.
  const eventServer = (p, ev) => {
    const data = ev.data && typeof ev.data === "object" ? ev.data : null;
    if (ev.event === "hello") {
      p.dimatikan = false;
      // Menimpa seq dengan seq hello (bisa mundur sesudah server restart) aman HANYA karena setiap sambung ulang
      // memicu resync: celah antara seq lama dan hello ini tertutup oleh muat ulang penuh.
      if (data && typeof data.seq === "number") seqTerakhir = data.seq;
      const resync = p.perluResync || Boolean(data && data.resync === true);
      statusPemimpin(p, "live");
      if (resync) sebarPemimpin(p, { type: "resync" });
      return null;
    }
    if (ev.event === "ping") {
      p.percobaan = 0; // detak pertama: koneksi terbukti stabil
      statusPemimpin(p, status); // umumkan ulang untuk pengawas pengikut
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
    return null;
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
    let stabil = null;
    const hitungMacet = () => {
      timers.clearTimeout(macet);
      macet = timers.setTimeout(() => akhiri("stall"), STALL_MS);
    };
    const umpan = createSseParser((ev) => {
      if (hasil || !memimpin(p)) return;
      if (ev.event === "hello" && stabil === null) stabil = timers.setTimeout(() => { p.percobaan = 0; }, STABLE_MS);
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
      timers.clearTimeout(stabil);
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

  // Lepas semua milik putaran: koneksi, jeda, permintaan kunci antre, pengawas, pendengar halaman, kanal.
  const bersihkan = (p) => {
    if (p.ctrl) p.ctrl.abort();
    if (p.bangunkan) p.bangunkan();
    if (p.batalKunci) p.batalKunci.abort();
    timers.clearTimeout(p.pengawas);
    p.pengawas = null;
    if (p.lepasHalaman) p.lepasHalaman();
    p.lepasHalaman = null;
    if (p.kanal) {
      try {
        p.kanal.removeEventListener("message", p.dengar);
        p.kanal.close();
      } catch (err) {
        lapor(err);
      }
      p.kanal = null;
    }
  };

  // Loop pemimpin (di dalam kunci bila ada): sambung → tunggu → sambung ulang, sampai stop(), sesi tidak sah, atau
  // kunci direbut tab lain.
  const pimpin = async (p, tiket) => {
    if (!aktif(p) || p.terhenti || tiket.lepas) return;
    p.peran = "pemimpin";
    p.tiketPimpin = tiket;
    awasi(p); // pemimpin tidak diawasi
    statusPemimpin(p, "connecting");
    try {
      while (memimpin(p)) {
        const hasil = await sambungSekali(p);
        if (!memimpin(p)) break;
        p.perluResync = true; // percobaan berakhir: hello berikutnya = sambung ulang
        if (hasil === "auth") {
          // Sesi tidak sah: tanpa sambung ulang; kunci dilepas (tab lain sesudah login ulang boleh mencoba) dan kanal
          // ditutup supaya klien ini tetap "off", tidak ikut status pemimpin lain.
          statusPemimpin(p, "off");
          p.terhenti = true;
          bersihkan(p);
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
      bersihkan(p);
    } finally {
      if (p.tiketPimpin === tiket) p.tiketPimpin = null;
      p.peran = "pengikut";
      if (aktif(p) && !p.terhenti && tiket.lepas) {
        // Kunci direbut tab lain: turun menjadi pengikut dan antre lagi.
        p.perluResync = true;
        setStatus("connecting");
        mintaKunci(p);
      }
    }
  };

  // Minta kunci pemimpin. `rebut` = steal (tanpa `signal`: peramban menolak gabungan keduanya).
  function mintaKunci(p, rebut = false) {
    if (p.batalKunci) p.batalKunci.abort(); // batalkan permintaan antre sebelumnya
    const batal = rebut ? null : new AbortController();
    const tiket = { lepas: false };
    p.batalKunci = batal;
    p.tiketKunci = tiket;
    Promise.resolve()
      .then(() => locks.request(p.nama, rebut ? { steal: true } : { signal: batal.signal },
        () => (aktif(p) && p.tiketKunci === tiket ? pimpin(p, tiket) : undefined)))
      .catch((err) => {
        if (!aktif(p) || p.terhenti || (batal && batal.signal.aborted)) return; // berhenti / dibatalkan sendiri
        if (p.tiketPimpin === tiket) {
          // Kunci direbut saat memimpin: putuskan koneksi; `pimpin` selesai lalu antre lagi sebagai pengikut.
          tiket.lepas = true;
          if (p.ctrl) p.ctrl.abort();
          if (p.bangunkan) p.bangunkan();
          return;
        }
        if (p.tiketKunci !== tiket || p.peran === "pemimpin") return;
        lapor(err); // kunci tidak tersedia → koneksi mandiri
        pimpin(p, tiket);
      });
  }

  const stop = () => {
    const p = putaran;
    putaran = null;
    if (p) {
      if (p.peran === "pemimpin") kirimKanal(p, { type: "leave" }); // pengikut segera meninggalkan "live"
      p.berhenti = true;
      bersihkan(p);
    }
    setStatus("off");
  };

  const bukaKanal = (p) => {
    if (!locks || typeof locks.request !== "function" || typeof channelFactory !== "function") return null;
    let auth = "";
    try {
      auth = (getHeaders() || {}).Authorization || "";
    } catch (_) { /* header dibaca ulang saat menyambung */ }
    p.nama = liveScopeName(auth);
    try {
      return channelFactory(p.nama) || null;
    } catch (err) {
      lapor(err);
      return null;
    }
  };

  const start = () => {
    if (putaran && !putaran.terhenti) return; // sudah berjalan
    if (putaran) stop(); // terhenti karena sesi tidak sah → mulai bersih (header & nama dihitung ulang)
    const p = {
      berhenti: false, terhenti: false, peran: "pengikut", percobaan: 0, dimatikan: false, perluResync: false,
      nama: "", ctrl: null, bangunkan: null, kanal: null, dengar: null, batalKunci: null, tiketKunci: null,
      tiketPimpin: null, pengawas: null, lepasHalaman: null,
    };
    putaran = p;
    setStatus("connecting");
    const kanal = bukaKanal(p);
    if (!kanal) {
      pimpin(p, { lepas: false }); // tanpa kunci/kanal: koneksi mandiri
      return;
    }
    p.kanal = kanal;
    p.dengar = (ev) => pesanKanal(p, ev);
    kanal.addEventListener("message", p.dengar);
    if (pageEvents && typeof pageEvents.addEventListener === "function") {
      const pamit = () => { if (memimpin(p)) kirimKanal(p, { type: "leave" }); };
      pageEvents.addEventListener("pagehide", pamit);
      p.lepasHalaman = () => pageEvents.removeEventListener("pagehide", pamit);
    }
    kirimKanal(p, { type: "query" });
    mintaKunci(p);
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
  channelFactory: typeof BroadcastChannel !== "undefined" ? (name) => new BroadcastChannel(name) : null,
  pageEvents: typeof window !== "undefined" && typeof window.addEventListener === "function" ? window : null,
  reportError: (err) => {
    if (typeof console !== "undefined") console.error("[live]", err);
  },
});
