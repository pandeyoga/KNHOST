// DS-T6 — klien seketika antar-tab (spec §5.6-1): satu koneksi per peramban per identitas lewat tab pemimpin
// (`navigator.locks` + `BroadcastChannel` bernama "kn-live:<hash Authorization>"), pengawas pengikut, pamit pemimpin.
// Tiruan di ../testing/liveFakes.
import { liveScopeName } from "../liveClient";
import {
  advance, BYE, CHANGE, fakeChannelHub, fakeLocks, fakeNet, fakePage, flush, HELLO, makeClient, PING, sinyal, stopAll,
} from "../testing/liveFakes";

beforeEach(() => { jest.useFakeTimers(); });
afterEach(async () => {
  await stopAll();
  jest.useRealTimers();
});

/** A memimpin dan sudah "live", B pengikut "live" (token sama, kunci & kanal sama). */
async function duaTab(opsiA = {}) {
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const net = fakeNet();
  const A = makeClient({ net, locks, channelFactory: hub.factory, ...opsiA });
  const B = makeClient({ net, locks, channelFactory: hub.factory });
  A.client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();
  B.client.start();
  await flush();
  return { locks, hub, net, A, B };
}

test("dua klien berbagi locks+channel: satu openStream; pengikut menerima sinyal; pemimpin stop → pengikut mengambil alih", async () => {
  const { net, A, B } = await duaTab();
  expect(A.client.status).toBe("live");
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

test("detak pemimpin menjaga pengikut 'live'; pemimpin pamit (pagehide/stop) → pengikut meninggalkan 'live'", async () => {
  const page = fakePage();
  const { net, A, B } = await duaTab({ pageEvents: page });
  // Pemimpin mengumumkan ulang statusnya di setiap detak server: pengikut tetap "live" jauh melewati 45 dtk.
  for (let i = 0; i < 4; i += 1) {
    await advance(20000);
    net.last.push(PING);
    await flush();
  }
  expect(B.client.status).toBe("live");
  expect(net.openStream).toHaveBeenCalledTimes(1);

  page.hide(); // tab pemimpin ditutup/berpindah halaman
  await flush();
  expect(B.client.status).toBe("connecting");
  expect(A.client.status).toBe("live"); // halaman belum tentu dibongkar: A tetap memimpin…
  net.last.push(PING);
  await flush();
  expect(B.client.status).toBe("live"); // …dan detak berikutnya memulihkan pengikut

  const dilihatB = [];
  B.client.onStatus((s) => dilihatB.push(s));
  A.client.stop();
  expect(page.count("pagehide")).toBe(0); // pendengar halaman dilepas
  await flush();
  expect(dilihatB[0]).toBe("connecting");
  expect(net.openStream).toHaveBeenCalledTimes(2);
});

test("pemimpin diam 45 dtk → pengikut 'connecting' lalu mengambil alih (merebut kunci)", async () => {
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const net = fakeNet();
  const nama = liveScopeName("Bearer t1");
  // Tab pemimpin lain yang membeku (mis. tab latar di HP): memegang kunci, sekali mengumumkan "live", lalu diam.
  const beku = locks.request(nama, () => new Promise(() => {}));
  beku.catch(() => {});
  const kanalBeku = hub.factory(nama);
  await flush();

  const B = makeClient({ net, locks, channelFactory: hub.factory });
  B.client.start();
  await flush();
  kanalBeku.postMessage({ type: "status", status: "live" });
  await flush();
  expect(B.client.status).toBe("live");
  expect(net.openStream).toHaveBeenCalledTimes(0);

  await advance(44999);
  expect(B.client.status).toBe("live");
  await advance(1);
  expect(B.statuses).toEqual(["connecting", "live", "connecting"]);
  expect(net.openStream).toHaveBeenCalledTimes(1);
  await expect(beku).rejects.toMatchObject({ name: "AbortError" });

  net.last.push(HELLO(1));
  await flush();
  expect(B.client.status).toBe("live");
  expect(B.got).toEqual([{ type: "resync" }]); // celah selama pemimpin diam dimuat ulang
});

test("kunci pemimpin direbut tab lain → pemimpin turun: koneksi diputus, antre lagi, lalu memimpin kembali", async () => {
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const net = fakeNet();
  const A = makeClient({ net, locks, channelFactory: hub.factory });
  A.client.start();
  await flush();
  net.last.push(HELLO(1));
  await flush();

  let lepas = null;
  const rebut = locks.request(liveScopeName("Bearer t1"), { steal: true }, () => new Promise((r) => { lepas = r; }));
  await flush();
  expect(net.conns[0].aborted).toBe(true);
  expect(A.client.status).toBe("connecting");
  await advance(5000);
  expect(net.openStream).toHaveBeenCalledTimes(1); // tidak menyambung selagi kunci dipegang perebut

  lepas();
  await rebut;
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(2);
  net.last.push(HELLO(2));
  await flush();
  expect(A.client.status).toBe("live");
  expect(A.got).toEqual([{ type: "resync" }]);
});

test("pemimpin terhenti karena sesi tidak sah → pengikut tidak 'live'; klien terhenti tidak ikut 'live' pemimpin baru", async () => {
  const { hub, net, A, B } = await duaTab();
  net.last.push(BYE("auth"));
  await flush();
  expect(A.client.status).toBe("off");
  expect(B.client.status).toBe("connecting"); // menerima "off", lalu mendapat kunci dan mencoba sendiri
  expect(net.openStream).toHaveBeenCalledTimes(2);
  expect(hub.open(liveScopeName("Bearer t1"))).toBe(1); // kanal A ditutup; tinggal kanal B

  net.last.push(HELLO(2)); // mis. sesi B masih sah
  await flush();
  expect(B.client.status).toBe("live");
  expect(A.client.status).toBe("off");
  await advance(60000);
  expect(A.client.status).toBe("off");
});

test("token berbeda → kunci & kanal terpisah: tidak berbagi kepemimpinan atau sinyal", async () => {
  const locks = fakeLocks();
  const hub = fakeChannelHub();
  const net = fakeNet();
  const A = makeClient({ net, locks, channelFactory: hub.factory, token: () => "tok-rahasia-satu" });
  const B = makeClient({ net, locks, channelFactory: hub.factory, token: () => "tok-rahasia-dua" });
  A.client.start();
  B.client.start();
  await flush();
  expect(net.openStream).toHaveBeenCalledTimes(2);
  const nama = hub.names();
  expect(nama).toHaveLength(2);
  nama.forEach((n) => {
    expect(n).toMatch(/^kn-live:[a-z0-9]+$/);
    expect(n).not.toContain("rahasia");
  });

  const koneksiA = net.conns.find((c) => c.headers.Authorization === "Bearer tok-rahasia-satu");
  koneksiA.push(HELLO(1) + CHANGE(2));
  await flush();
  expect(A.client.status).toBe("live");
  expect(A.got).toEqual([{ type: "change", signal: sinyal(2) }]);
  expect(B.client.status).toBe("connecting");
  expect(B.got).toEqual([]);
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
  expect(hub.names()).toEqual([liveScopeName("Bearer t1"), liveScopeName("Bearer t2")]); // nama dihitung ulang
  await advance(5000);
  expect(net.openStream).toHaveBeenCalledTimes(2); // tidak ada sambung ulang hantu dari putaran lama
  net.last.push(HELLO(3));
  await flush();
  expect(client.status).toBe("live");
  expect(got).toEqual([]); // putaran baru, percobaan pertama: layar baru dimuat, tanpa resync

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
