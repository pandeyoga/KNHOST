// DS-T6 — klien seketika (spec §5.5, §5.6-1): satu koneksi per peramban lewat tab pemimpin, sambung ulang dengan
// jeda ±20 %, putus bila 45 dtk tanpa byte, resync setelah tersambung ulang. Semua tiruan: `openStream` generator
// async yang dikendalikan uji, jam palsu Jest, pengelola kunci & kanal siaran di memori.
import axios from "axios";

import "../../apiClient";
import {
  createLiveClient, liveClient, reconnectDelay, RECONNECT_DELAYS_MS, STALL_MS, DISABLED_RETRY_MS,
} from "../liveClient";
import { LIVE_TAB_ID } from "../liveTab";

const realSetImmediate = jest.requireActual("timers").setImmediate;
/** Kuras semua microtask (rantai promise klien, kunci, kanal) lewat setImmediate asli — tidak terpengaruh jam palsu. */
const flush = async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => realSetImmediate(r)); };
const advance = async (ms) => { jest.advanceTimersByTime(ms); await flush(); };
const abortError = () => Object.assign(new Error("dibatalkan"), { name: "AbortError" });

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
function fakeNet() {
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

/** Pengelola kunci di memori (bentuk `navigator.locks.request(name, {signal}, cb)`): satu pemegang per nama. */
function fakeLocks() {
  const antre = new Map();
  const dipegang = new Set();
  const berikan = (name) => {
    const q = antre.get(name) || [];
    if (dipegang.has(name) || q.length === 0) return;
    const req = q.shift();
    dipegang.add(name);
    Promise.resolve()
      .then(() => req.cb({ name }))
      .then(req.resolve, req.reject)
      .finally(() => { dipegang.delete(name); berikan(name); });
  };
  return {
    request(name, opsiAtauCb, cb) {
      const fn = typeof opsiAtauCb === "function" ? opsiAtauCb : cb;
      const opsi = typeof opsiAtauCb === "function" ? {} : (opsiAtauCb || {});
      return new Promise((resolve, reject) => {
        const req = { cb: fn, resolve, reject };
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

/** Kanal siaran di memori: pesan dikirim (asinkron, salinan) ke semua anggota lain; kanal tertutup melempar. */
function fakeChannelHub() {
  const anggota = new Set();
  const factory = () => {
    const pendengar = new Set();
    const ch = {
      closed: false,
      postMessage(msg) {
        if (ch.closed) throw new Error("InvalidStateError: kanal sudah ditutup");
        const salinan = JSON.parse(JSON.stringify(msg));
        anggota.forEach((lain) => {
          if (lain !== ch) Promise.resolve().then(() => lain.terima(salinan));
        });
      },
      addEventListener(type, fn) { if (type === "message") pendengar.add(fn); },
      removeEventListener(type, fn) { if (type === "message") pendengar.delete(fn); },
      close() { ch.closed = true; anggota.delete(ch); },
      terima(data) { if (!ch.closed) pendengar.forEach((fn) => fn({ data })); },
    };
    anggota.add(ch);
    return ch;
  };
  return { factory, anggota };
}

const dibuat = [];
function makeClient({
  net = fakeNet(), token = () => "t1", random = () => 0.5, locks = null, channelFactory = null, reportError,
} = {}) {
  const client = createLiveClient({
    openStream: net.openStream,
    getHeaders: () => ({ Authorization: `Bearer ${token()}`, "X-Live-Client": "tab_uji" }),
    url: "/api/live",
    timers: { setTimeout: (fn, ms) => setTimeout(fn, ms), clearTimeout: (id) => clearTimeout(id) },
    random, locks, channelFactory, reportError,
  });
  const got = [];
  const statuses = [];
  client.subscribe((m) => got.push(m));
  client.onStatus((s) => statuses.push(s));
  dibuat.push(client);
  return { client, net, got, statuses };
}

const HELLO = (seq, resync = false) => `event: hello\ndata: {"seq":${seq},"resync":${resync},"heartbeat_s":20}\n\n`;
const sinyal = (seq) => ({
  seq, topics: ["sales-orders"], entity_ids: ["ent_ksc"], exact: true, ids: ["so_1"],
  actor: { id: "usr_1", name: "Hendra" }, origin: "tab_lain", kind: "", at: "2026-12-08T10:15:02+07:00",
});
const CHANGE = (seq) => `event: change\nid: ${seq}\ndata: ${JSON.stringify(sinyal(seq))}\n\n`;
const BYE = (reason) => `event: bye\ndata: {"reason":"${reason}"}\n\n`;
const PING = ": ping\n\n";

beforeEach(() => { jest.useFakeTimers(); });
afterEach(async () => {
  dibuat.splice(0).forEach((c) => c.stop());
  await flush();
  jest.useRealTimers();
});

test("hello → live; change diteruskan ke pelanggan", async () => {
  const { client, net, got, statuses } = makeClient();
  expect(client.status).toBe("off");

  client.start();
  await flush();
  expect(client.status).toBe("connecting");
  expect(net.openStream).toHaveBeenCalledTimes(1);
  expect(net.last.url).toBe("/api/live");
  expect(net.last.headers).toEqual({ Authorization: "Bearer t1", "X-Live-Client": "tab_uji" });

  net.last.push(HELLO(5));
  await flush();
  expect(client.status).toBe("live");
  expect(statuses).toEqual(["connecting", "live"]);
  expect(got).toEqual([]); // hello pertama bukan resync

  net.last.push(CHANGE(6));
  await flush();
  expect(got).toEqual([{ type: "change", signal: sinyal(6) }]);

  const lain = [];
  const lepas = client.subscribe((m) => lain.push(m));
  net.last.push(CHANGE(7));
  await flush();
  lepas();
  net.last.push(CHANGE(8));
  await flush();
  expect(lain).toEqual([{ type: "change", signal: sinyal(7) }]);
  expect(got).toHaveLength(3);
});

test("stream berakhir → connecting; sambung ulang 1 dtk; hello kedua → {type:'resync'}", async () => {
  const { client, net, got, statuses } = makeClient();
  client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();
  net.last.end();
  await flush();
  expect(client.status).toBe("connecting");

  await advance(999);
  expect(net.openStream).toHaveBeenCalledTimes(1);
  await advance(1);
  expect(net.openStream).toHaveBeenCalledTimes(2);

  net.last.push(HELLO(1));
  await flush();
  expect(client.status).toBe("live");
  expect(got).toEqual([{ type: "resync" }]);
  expect(statuses).toEqual(["connecting", "live", "connecting", "live"]);
});

test("jitter sambung ulang dalam 800–1200 ms untuk random 0..1", async () => {
  expect(RECONNECT_DELAYS_MS).toEqual([1000, 2000, 5000, 10000, 30000]);
  const jeda = [0, 0.25, 0.5, 0.75, 1].map((r) => reconnectDelay(0, () => r));
  expect(jeda).toEqual([800, 900, 1000, 1100, 1200]);
  for (let i = 0; i < 50; i += 1) {
    const ms = reconnectDelay(0, Math.random);
    expect(ms).toBeGreaterThanOrEqual(800);
    expect(ms).toBeLessThanOrEqual(1200);
  }
  // Nilai terakhir berulang: 1, 2, 5, 10, 30, 30, … dtk.
  expect([0, 1, 2, 3, 4, 5, 9].map((n) => reconnectDelay(n, () => 0.5)))
    .toEqual([1000, 2000, 5000, 10000, 30000, 30000, 30000]);

  // Lewat klien: random 0 → tepat 800 ms, random 1 → tepat 1200 ms.
  for (const [r, ms] of [[0, 800], [1, 1200]]) {
    const { client, net } = makeClient({ random: () => r });
    client.start();
    await flush();
    net.last.push(HELLO(1));
    await flush();
    net.last.end();
    await flush();
    await advance(ms - 1);
    expect(net.openStream).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(net.openStream).toHaveBeenCalledTimes(2);
    client.stop();
  }
});

test("gagal beruntun: jeda 1 → 2 → 5 dtk; bye restart menyambung ulang; jeda kembali 1 dtk setelah hello", async () => {
  const { client, net } = makeClient();
  net.fail(503);
  net.fail(503);
  client.start();
  await flush(); // percobaan 1 → 503
  expect(client.status).toBe("connecting");
  await advance(1000); // percobaan 2 → 503
  expect(net.openStream).toHaveBeenCalledTimes(2);
  await advance(1999);
  expect(net.openStream).toHaveBeenCalledTimes(2);
  await advance(1); // percobaan 3 → tersambung, tapi berakhir sebelum hello
  expect(net.openStream).toHaveBeenCalledTimes(3);
  net.last.end();
  await flush();
  await advance(4999);
  expect(net.openStream).toHaveBeenCalledTimes(3);
  await advance(1); // percobaan 4 → hello mereset jeda
  expect(net.openStream).toHaveBeenCalledTimes(4);
  net.last.push(HELLO(1));
  await flush();
  expect(client.status).toBe("live");

  const keempat = net.last;
  keempat.push(BYE("restart"));
  await flush();
  expect(keempat.aborted).toBe(true);
  expect(client.status).toBe("connecting");
  await advance(999);
  expect(net.openStream).toHaveBeenCalledTimes(4);
  await advance(1);
  expect(net.openStream).toHaveBeenCalledTimes(5);
});

test("sambung ulang mengirim Last-Event-ID = seq terakhir", async () => {
  const { client, net } = makeClient();
  client.start();
  await flush();
  expect(net.last.headers["Last-Event-ID"]).toBeUndefined();

  net.last.push(HELLO(5) + CHANGE(6));
  net.last.push(CHANGE(7));
  await flush();
  net.last.end();
  await flush();
  await advance(1000);

  expect(net.openStream).toHaveBeenCalledTimes(2);
  expect(net.last.headers).toEqual({ Authorization: "Bearer t1", "X-Live-Client": "tab_uji", "Last-Event-ID": "7" });
});

test("bye auth → off dan tidak menyambung lagi dalam 60 dtk", async () => {
  const { client, net, statuses } = makeClient();
  client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();
  net.last.push(BYE("auth"));
  await flush();
  expect(client.status).toBe("off");
  expect(net.conns[0].aborted).toBe(true);
  await advance(60000);
  expect(net.openStream).toHaveBeenCalledTimes(1);
  expect(statuses).toEqual(["connecting", "live", "off"]);

  // HTTP 401/403 (token hilang/tak sah) diperlakukan sama: off, tanpa sambung ulang.
  for (const code of [401, 403]) {
    const k = makeClient();
    k.net.fail(code);
    k.client.start();
    await flush();
    expect(k.client.status).toBe("off");
    await advance(60000);
    expect(k.net.openStream).toHaveBeenCalledTimes(1);
  }
});

test("bye disabled → off; dicoba lagi tiap 5 menit tanpa 'connecting'; hello → live", async () => {
  expect(DISABLED_RETRY_MS).toBe(300000);
  const { client, net, statuses } = makeClient();
  client.start();
  await flush();
  net.last.push(BYE("disabled"));
  await flush();
  expect(client.status).toBe("off");
  expect(net.conns[0].aborted).toBe(true);

  await advance(299999);
  expect(net.openStream).toHaveBeenCalledTimes(1);
  await advance(1);
  expect(net.openStream).toHaveBeenCalledTimes(2);
  expect(client.status).toBe("off");
  net.last.push(BYE("disabled"));
  await flush();
  await advance(300000);
  expect(net.openStream).toHaveBeenCalledTimes(3);

  net.last.push(HELLO(9));
  await flush();
  expect(client.status).toBe("live");
  expect(statuses).toEqual(["connecting", "off", "live"]);
});

test("45 dtk tanpa byte → abort lalu sambung ulang", async () => {
  expect(STALL_MS).toBe(45000);
  const { client, net } = makeClient();
  client.start();
  await flush();
  const pertama = net.last;
  pertama.push(HELLO(1));
  await flush();

  await advance(44999);
  expect(pertama.aborted).toBe(false);
  pertama.push(PING); // byte apa pun (detak) memulai ulang hitungan
  await flush();
  await advance(44999);
  expect(pertama.aborted).toBe(false);
  await advance(1);
  expect(pertama.aborted).toBe(true);
  expect(client.status).toBe("connecting");

  await advance(1000);
  expect(net.openStream).toHaveBeenCalledTimes(2);
});

test("dua klien berbagi locks+channel: satu openStream; pengikut menerima sinyal; pemimpin stop → pengikut mengambil alih", async () => {
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const net = fakeNet();
  const A = makeClient({ net, locks, channelFactory: hub.factory });
  const B = makeClient({ net, locks, channelFactory: hub.factory });

  A.client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();
  expect(A.client.status).toBe("live");

  B.client.start();
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(1); // satu koneksi per peramban
  expect(B.client.status).toBe("live"); // status pemimpin ditanyakan lewat kanal

  net.last.push(CHANGE(2));
  await flush();
  expect(A.got).toEqual([{ type: "change", signal: sinyal(2) }]);
  expect(B.got).toEqual([{ type: "change", signal: sinyal(2) }]);

  // Status pemimpin dibagikan: aliran putus → kedua tab "connecting"; tersambung lagi → keduanya live + resync.
  net.last.end();
  await flush();
  expect(A.client.status).toBe("connecting");
  expect(B.client.status).toBe("connecting");
  await advance(1000);
  expect(net.openStream).toHaveBeenCalledTimes(2);
  net.last.push(HELLO(2));
  await flush();
  expect(B.client.status).toBe("live");
  expect(A.got).toEqual([{ type: "change", signal: sinyal(2) }, { type: "resync" }]);
  expect(B.got).toEqual([{ type: "change", signal: sinyal(2) }, { type: "resync" }]);

  net.last.push(CHANGE(3));
  await flush();
  const koneksiA = net.last;
  A.client.stop();
  await flush();
  expect(koneksiA.aborted).toBe(true);
  expect(A.client.status).toBe("off");
  expect(net.openStream).toHaveBeenCalledTimes(3); // pengikut mengambil alih kunci & menyambung
  expect(net.last.headers["Last-Event-ID"]).toBe("3");
  expect(B.client.status).toBe("connecting");

  net.last.push(HELLO(3));
  await flush();
  expect(B.client.status).toBe("live");
  expect(B.got.slice(-2)).toEqual([{ type: "change", signal: sinyal(3) }, { type: "resync" }]);
  net.last.push(CHANGE(4));
  await flush();
  expect(B.got[B.got.length - 1]).toEqual({ type: "change", signal: sinyal(4) });
  expect(A.got).toHaveLength(3); // A sudah berhenti: tidak menerima apa pun lagi
  expect(A.client.status).toBe("off");
});

test("stop lalu start dengan token baru: stream lama ditutup, header Authorization baru", async () => {
  let token = "t1";
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const { client, net, got } = makeClient({ token: () => token, locks, channelFactory: hub.factory });
  client.start();
  await flush();
  net.last.push(HELLO(3));
  await flush();

  client.stop();
  expect(net.conns[0].aborted).toBe(true);
  expect(client.status).toBe("off");

  token = "t2";
  client.start();
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(2);
  expect(net.last.headers.Authorization).toBe("Bearer t2");
  expect(net.last.aborted).toBe(false);
  await advance(5000);
  expect(net.openStream).toHaveBeenCalledTimes(2); // tidak ada sambung ulang hantu dari putaran lama
  net.last.push(HELLO(3));
  await flush();
  expect(client.status).toBe("live");
  expect(got).toEqual([{ type: "resync" }]);

  // stop/start beruntun sebelum kunci diberikan → tetap tepat satu koneksi baru.
  client.stop();
  client.start();
  client.stop();
  client.start();
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(3);
  expect(net.conns.filter((c) => !c.aborted)).toHaveLength(1);
});

test("tanpa navigator.locks/BroadcastChannel: tiap klien menyambung sendiri", async () => {
  const net = fakeNet();
  const A = makeClient({ net });
  const B = makeClient({ net });
  const C = makeClient({ net, locks: fakeLocks() }); // kunci tanpa kanal → mandiri
  const D = makeClient({ net, channelFactory: fakeChannelHub().factory }); // kanal tanpa kunci → mandiri
  [A, B, C, D].forEach((k) => k.client.start());
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(4);
  net.conns.forEach((c) => c.push(HELLO(1)));
  await flush();
  expect([A, B, C, D].map((k) => k.client.status)).toEqual(["live", "live", "live", "live"]);
});

test("pelanggan yang melempar galat tidak menghentikan pelanggan lain", async () => {
  const reportError = jest.fn();
  const { client, net, got } = makeClient({ reportError });
  client.subscribe(() => { throw new Error("rusak"); });
  const lain = [];
  client.subscribe((m) => lain.push(m));
  client.start();
  await flush();
  net.last.push(HELLO(1) + CHANGE(2));
  await flush();
  expect(got).toEqual([{ type: "change", signal: sinyal(2) }]);
  expect(lain).toEqual([{ type: "change", signal: sinyal(2) }]);
  expect(reportError).toHaveBeenCalledTimes(1);
  expect(client.status).toBe("live");
});

test("LIVE_TAB_ID 'tab_' + 8 huruf; axios mengirim X-Live-Client; singleton aman diimpor di jsdom", () => {
  expect(LIVE_TAB_ID).toMatch(/^tab_[a-z]{8}$/);
  expect(axios.defaults.headers.common["X-Live-Client"]).toBe(LIVE_TAB_ID);
  expect(liveClient.status).toBe("off");
  expect(typeof liveClient.start).toBe("function");
  expect(typeof liveClient.subscribe).toBe("function");
});
