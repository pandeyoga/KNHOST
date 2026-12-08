// DS-T6 — jalur I/O asli klien seketika: `fetchSseStream` (fetch + pembaca aliran + TextDecoder) dengan `fetch` dan
// pembaca tiruan. jsdom (Jest 27) tidak punya fetch/TextDecoder/TextEncoder → dipinjam dari `util` Node selama uji.
import { TextDecoder as UtilTextDecoder, TextEncoder as UtilTextEncoder } from "util";

import { fetchSseStream } from "../liveClient";
import { createSseParser } from "../liveParse";

const asli = {};
beforeEach(() => {
  asli.fetch = global.fetch;
  asli.TextDecoder = global.TextDecoder;
  if (typeof global.TextDecoder === "undefined") global.TextDecoder = UtilTextDecoder;
});
afterEach(() => {
  if (asli.fetch === undefined) delete global.fetch;
  else global.fetch = asli.fetch;
  if (asli.TextDecoder === undefined) delete global.TextDecoder;
  else global.TextDecoder = asli.TextDecoder;
});

test("fetchSseStream: HTTP 401 → galat ber-status 401 dan badan dibatalkan; header & kredensial ikut", async () => {
  const cancel = jest.fn(() => Promise.resolve());
  global.fetch = jest.fn(async () => ({ ok: false, status: 401, body: { cancel } }));
  const ctrl = new AbortController();
  const headers = { Authorization: "Bearer t1", "X-Live-Client": "tab_uji", "Last-Event-ID": "7" };

  await expect(fetchSseStream("/api/live", headers, ctrl.signal)).rejects.toMatchObject({ status: 401 });
  expect(cancel).toHaveBeenCalledTimes(1);
  expect(global.fetch).toHaveBeenCalledWith("/api/live", {
    method: "GET",
    headers: { Accept: "text/event-stream", ...headers },
    credentials: "include",
    cache: "no-store",
    signal: ctrl.signal,
  });
});

test("fetchSseStream: karakter UTF-8 multi-byte terbelah di antara bacaan tetap utuh; pembaca dibatalkan di akhir", async () => {
  const kata = `Caf${String.fromCharCode(0xe9)} ${String.fromCharCode(0x2713)}`; // "Café ✓": 2 byte + 3 byte
  const teksAsli = `event: change\ndata: {"n":"${kata}"}\n\n`;
  const bytes = new UtilTextEncoder().encode(teksAsli);
  const e = bytes.indexOf(0xc3) + 1; // di tengah é (C3 A9)
  const c = bytes.indexOf(0xe2) + 2; // di tengah ✓ (E2 9C 93)
  const potongan = [bytes.slice(0, e), bytes.slice(e, c), bytes.slice(c)];
  const cancel = jest.fn(() => Promise.resolve());
  const reader = {
    read: jest.fn(async () => (potongan.length ? { done: false, value: potongan.shift() } : { done: true })),
    cancel,
  };
  global.fetch = jest.fn(async () => ({ ok: true, status: 200, body: { getReader: () => reader } }));

  const aliran = await fetchSseStream("/api/live", {}, new AbortController().signal);
  const teks = [];
  for await (const t of aliran) teks.push(t);

  expect(teks.join("")).toBe(teksAsli);
  expect(teks.join("")).not.toContain(String.fromCharCode(0xfffd)); // tanpa karakter pengganti
  const got = [];
  const umpan = createSseParser((ev) => got.push(ev));
  teks.forEach(umpan);
  expect(got).toEqual([{ event: "change", id: null, data: { n: kata } }]);
  expect(cancel).toHaveBeenCalled();
});
