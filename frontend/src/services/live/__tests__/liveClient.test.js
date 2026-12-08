// DS-T6 — klien seketika, satu klien (spec §5.5): sambung ulang dengan jeda ±20 % yang direset hanya setelah koneksi
// terbukti stabil, putus bila 45 dtk tanpa byte, resync setiap kali hello bukan jawaban percobaan pertama putaran ini.
// Perilaku antar-tab ada di liveTabs.test.js; jalur fetch asli di liveFetch.test.js. Tiruan di ../testing/liveFakes.
import axios from "axios";

import "../../apiClient";
import {
  liveClient, liveScopeName, reconnectDelay, RECONNECT_DELAYS_MS, STABLE_MS, STALL_MS, DISABLED_RETRY_MS,
} from "../liveClient";
import { LIVE_TAB_ID } from "../liveTab";
import {
  advance, BYE, CHANGE, flush, HELLO, makeClient, PING, sinyal, stopAll,
} from "../testing/liveFakes";

beforeEach(() => { jest.useFakeTimers(); });
afterEach(async () => {
  await stopAll();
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
  expect(got).toEqual([]); // percobaan pertama langsung hello: bukan resync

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

test("hello pertama sesudah percobaan gagal → resync; percobaan pertama langsung hello → tanpa resync", async () => {
  const { client, net, got } = makeClient();
  net.fail(503);
  client.start();
  await flush();
  await advance(1000);
  net.last.push(HELLO(1));
  await flush();
  expect(client.status).toBe("live");
  expect(got).toEqual([{ type: "resync" }]); // layar dimuat sebelum percobaan gagal: bisa basi

  const kedua = makeClient();
  kedua.client.start();
  await flush();
  kedua.net.last.push(HELLO(1));
  await flush();
  expect(kedua.got).toEqual([]);
});

test("stop → start → hello pertama: tanpa resync (status 'pernah live' direset); sesudah percobaan gagal: resync", async () => {
  const { client, net, got } = makeClient();
  client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();
  client.stop();
  client.start(); // mis. keluar lalu masuk lagi: layar baru dimuat
  await flush();
  net.last.push(HELLO(1));
  await flush();
  expect(client.status).toBe("live");
  expect(got).toEqual([]);

  client.stop();
  net.fail(503);
  client.start();
  await flush();
  await advance(1000);
  net.last.push(HELLO(2));
  await flush();
  expect(got).toEqual([{ type: "resync" }]);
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

test("gagal beruntun: jeda 1 → 2 → 5 dtk; bye restart menyambung ulang; jeda kembali 1 dtk setelah detak pertama", async () => {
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
  await advance(1); // percobaan 4 → hello + detak: koneksi stabil, jeda direset
  expect(net.openStream).toHaveBeenCalledTimes(4);
  net.last.push(HELLO(1) + PING);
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

test("hello lalu putus tanpa detak: jeda tetap naik 1 → 2 → 5 dtk; detak pertama atau 30 dtk tersambung mereset", async () => {
  const { client, net } = makeClient();
  client.start();
  await flush();
  // Server menjawab hello lalu menutup, berulang: jeda tidak boleh kembali ke 1 dtk.
  for (const [jeda, ke] of [[1000, 2], [2000, 3], [5000, 4]]) {
    net.last.push(HELLO(1));
    net.last.end();
    await flush();
    await advance(jeda - 1);
    expect(net.openStream).toHaveBeenCalledTimes(ke - 1);
    await advance(1);
    expect(net.openStream).toHaveBeenCalledTimes(ke);
  }
  // Detak pertama = stabil → jeda berikutnya 1 dtk.
  net.last.push(HELLO(1) + PING);
  net.last.end();
  await flush();
  await advance(1000);
  expect(net.openStream).toHaveBeenCalledTimes(5);
  // Percobaan 5 (jeda berikutnya mestinya 2 dtk) tersambung 30 dtk tanpa detak → stabil juga → 1 dtk.
  net.last.push(HELLO(1));
  await flush();
  await advance(30000);
  net.last.end();
  await flush();
  await advance(999);
  expect(net.openStream).toHaveBeenCalledTimes(5);
  await advance(1);
  expect(net.openStream).toHaveBeenCalledTimes(6);
  expect(STABLE_MS).toBe(30000);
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

test("bye disabled → off; dicoba lagi tiap 5 menit tanpa 'connecting'; hello → live + resync", async () => {
  expect(DISABLED_RETRY_MS).toBe(300000);
  const { client, net, got, statuses } = makeClient();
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
  expect(got).toEqual([{ type: "resync" }]); // dinyalakan lagi: perubahan selama "off" dimuat ulang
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
  // Nama kunci/kanal per identitas: stabil, berbeda per token, tanpa teks token.
  const nama = liveScopeName("Bearer token-rahasia-123");
  expect(nama).toMatch(/^kn-live:[a-z0-9]+$/);
  expect(nama).not.toContain("rahasia");
  expect(liveScopeName("Bearer token-rahasia-123")).toBe(nama);
  expect(liveScopeName("Bearer token-rahasia-124")).not.toBe(nama);
});
