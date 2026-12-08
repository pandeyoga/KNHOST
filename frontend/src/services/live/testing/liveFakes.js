// DS-T6 — tiruan bersama uji klien seketika. Hanya diimpor oleh `../__tests__/*` (tidak ikut bundel aplikasi; berada di
// luar `__tests__` karena Jest menganggap setiap berkas di sana sebagai suite uji).
// `openStream` generator async yang dikendalikan uji, pengelola kunci (`navigator.locks`, termasuk `steal`) dan kanal
// siaran per nama di memori, serta teks SSE baku.
import { createLiveClient } from "../liveClient";

const realSetImmediate = jest.requireActual("timers").setImmediate;
/** Kuras semua microtask (rantai promise klien, kunci, kanal) lewat setImmediate asli — tidak terpengaruh jam palsu. */
export const flush = async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => realSetImmediate(r)); };
export const advance = async (ms) => { jest.advanceTimersByTime(ms); await flush(); };
export const abortError = () => Object.assign(new Error("dibatalkan"), { name: "AbortError" });

/** Satu koneksi tiruan: uji mendorong potongan teks, mengakhiri aliran, atau membaca apakah sinyal abort menyala. */
function fakeConn(url, headers, signal) {
  const antre = [];
  let bangun = null;
  let selesai = false;
  let galat = null;
  const colek = () => { if (bangun) { const b = bangun; bangun = null; b(); } };
  signal.addEventListener("abort", () => { galat = abortError(); colek(); });
  async function* aliran() {
    for (;;) {
      if (galat) throw galat;
      if (antre.length) { yield antre.shift(); continue; }
      if (selesai) return;
      await new Promise((r) => { bangun = r; });
    }
  }
  return {
    url, headers: { ...headers }, signal, stream: aliran(),
    push(teks) { if (!selesai && !galat) { antre.push(teks); colek(); } },
    end() { selesai = true; colek(); },
    get aborted() { return signal.aborted; },
  };
}

/** `openStream` tiruan: tiap panggilan = satu koneksi baru; `fail(status)` membuat pembukaan berikutnya ditolak HTTP. */
export function fakeNet() {
  const conns = [];
  const rencanaGagal = [];
  const openStream = jest.fn(async (url, headers, signal) => {
    const status = rencanaGagal.shift();
    if (status) throw Object.assign(new Error(`HTTP ${status}`), { status });
    const conn = fakeConn(url, headers, signal);
    conns.push(conn);
    return conn.stream;
  });
  return { openStream, conns, fail: (status) => rencanaGagal.push(status), get last() { return conns[conns.length - 1]; } };
}

/**
 * Pengelola kunci di memori, bentuk `navigator.locks.request(name, {signal} | {steal}, cb)`: satu pemegang per nama.
 * `steal` melepas pemegang lama (promise-nya ditolak AbortError, callback-nya tetap berjalan) dan mendahului antrean.
 * `steal` bersama `signal` ditolak NotSupportedError seperti di peramban.
 */
export function fakeLocks() {
  const antre = new Map();
  const pemegang = new Map();
  const selesai = (name, req, akhiri) => {
    if (pemegang.get(name) !== req) return; // sudah direbut: promise-nya sudah ditolak
    pemegang.delete(name);
    akhiri();
    berikan(name);
  };
  const jalankan = (name, req) => {
    pemegang.set(name, req);
    Promise.resolve()
      .then(() => req.cb({ name }))
      .then((v) => selesai(name, req, () => req.resolve(v)), (e) => selesai(name, req, () => req.reject(e)));
  };
  function berikan(name) {
    const q = antre.get(name) || [];
    if (pemegang.has(name) || q.length === 0) return;
    jalankan(name, q.shift());
  }
  return {
    held: (name) => pemegang.has(name),
    request(name, opsiAtauCb, cb) {
      const fn = typeof opsiAtauCb === "function" ? opsiAtauCb : cb;
      const opsi = typeof opsiAtauCb === "function" ? {} : (opsiAtauCb || {});
      return new Promise((resolve, reject) => {
        const req = { cb: fn, resolve, reject };
        if (opsi.steal) {
          if (opsi.signal) { reject(Object.assign(new Error("steal + signal"), { name: "NotSupportedError" })); return; }
          const lama = pemegang.get(name);
          if (lama) { pemegang.delete(name); lama.reject(abortError()); }
          jalankan(name, req);
          return;
        }
        if (opsi.signal) {
          if (opsi.signal.aborted) { reject(abortError()); return; }
          opsi.signal.addEventListener("abort", () => {
            const q = antre.get(name) || [];
            const i = q.indexOf(req);
            if (i >= 0) { q.splice(i, 1); reject(abortError()); }
          });
        }
        if (!antre.has(name)) antre.set(name, []);
        antre.get(name).push(req);
        berikan(name);
      });
    },
  };
}

/** Kanal siaran di memori per nama: pesan dikirim (asinkron, salinan) ke anggota lain bernama sama; tertutup melempar. */
export function fakeChannelHub() {
  const ruang = new Map();
  const factory = (name = "") => {
    if (!ruang.has(name)) ruang.set(name, new Set());
    const anggota = ruang.get(name);
    const pendengar = new Set();
    const ch = {
      name,
      closed: false,
      postMessage(msg) {
        if (ch.closed) throw new Error("InvalidStateError: kanal sudah ditutup");
        const salinan = JSON.parse(JSON.stringify(msg));
        anggota.forEach((lain) => { if (lain !== ch) Promise.resolve().then(() => lain.terima(salinan)); });
      },
      addEventListener(type, fn) { if (type === "message") pendengar.add(fn); },
      removeEventListener(type, fn) { if (type === "message") pendengar.delete(fn); },
      close() { ch.closed = true; anggota.delete(ch); },
      terima(data) { if (!ch.closed) pendengar.forEach((fn) => fn({ data })); },
    };
    anggota.add(ch);
    return ch;
  };
  return { factory, names: () => [...ruang.keys()], open: (name) => (ruang.get(name) || new Set()).size };
}

/** Sasaran peristiwa halaman tiruan (`pagehide`). */
export function fakePage() {
  const pendengar = new Map();
  return {
    addEventListener(type, fn) { if (!pendengar.has(type)) pendengar.set(type, new Set()); pendengar.get(type).add(fn); },
    removeEventListener(type, fn) { if (pendengar.has(type)) pendengar.get(type).delete(fn); },
    hide() { (pendengar.get("pagehide") || new Set()).forEach((fn) => fn({ type: "pagehide" })); },
    count: (type) => (pendengar.get(type) || new Set()).size,
  };
}

const dibuat = [];
export function makeClient({
  net = fakeNet(), token = () => "t1", random = () => 0.5, locks = null, channelFactory = null, pageEvents = null,
  reportError,
} = {}) {
  const client = createLiveClient({
    openStream: net.openStream,
    getHeaders: () => ({ Authorization: `Bearer ${token()}`, "X-Live-Client": "tab_uji" }),
    url: "/api/live",
    timers: { setTimeout: (fn, ms) => setTimeout(fn, ms), clearTimeout: (id) => clearTimeout(id) },
    random, locks, channelFactory, pageEvents, reportError,
  });
  const got = [];
  const statuses = [];
  client.subscribe((m) => got.push(m));
  client.onStatus((s) => statuses.push(s));
  dibuat.push(client);
  return { client, net, got, statuses };
}
/** Hentikan semua klien uji yang dibuat `makeClient` (dipanggil di afterEach). */
export async function stopAll() {
  dibuat.splice(0).forEach((c) => c.stop());
  await flush();
}

export const HELLO = (seq, resync = false) => `event: hello\ndata: {"seq":${seq},"resync":${resync},"heartbeat_s":20}\n\n`;
export const sinyal = (seq) => ({
  seq, topics: ["sales-orders"], entity_ids: ["ent_ksc"], exact: true, ids: ["so_1"],
  actor: { id: "usr_1", name: "Hendra" }, origin: "tab_lain", kind: "", at: "2026-12-08T10:15:02+07:00",
});
export const CHANGE = (seq) => `event: change\nid: ${seq}\ndata: ${JSON.stringify(sinyal(seq))}\n\n`;
export const BYE = (reason) => `event: bye\ndata: {"reason":"${reason}"}\n\n`;
export const PING = ": ping\n\n";
