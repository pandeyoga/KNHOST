// DS-T6 — pengurai SSE klien seketika (spec §5.1): potongan jaringan bisa terbelah di mana saja.
import { createSseParser } from "../liveParse";

function pengurai() {
  const got = [];
  return { got, feed: createSseParser((ev) => got.push(ev)) };
}

test("pengurai: potongan terbelah, data multi-baris, komentar = ping", () => {
  const { got, feed } = pengurai();

  // Satu event terbelah di tengah nama field, di tengah JSON, dan sebelum baris kosong penutup.
  feed("event: hel");
  feed('lo\ndata: {"seq":1,');
  feed('"resync":false,"heartbeat_s":20}\n');
  expect(got).toEqual([]);
  feed("\n");
  expect(got).toEqual([{ event: "hello", id: null, data: { seq: 1, resync: false, heartbeat_s: 20 } }]);

  // Data multi-baris digabung dengan "\n" lalu di-JSON.parse; `id` dibawa apa adanya.
  got.length = 0;
  feed('event: change\nid: 7\ndata: {"seq":7,\ndata: "topics":["sales-orders"]}\n\n');
  expect(got).toEqual([{ event: "change", id: "7", data: { seq: 7, topics: ["sales-orders"] } }]);

  // Detak = baris komentar → {event: "ping"}; baris kosong sesudahnya tidak memicu event lain.
  got.length = 0;
  feed(": ping\n\n");
  expect(got).toEqual([{ event: "ping" }]);

  // CRLF terbelah di antara potongan (\r di ujung potongan, \n di awal potongan berikut) tetap satu akhir baris.
  got.length = 0;
  feed("event: bye\r");
  feed('\ndata: {"reason":"auth"}\r\n\r\n');
  expect(got).toEqual([{ event: "bye", id: null, data: { reason: "auth" } }]);

  // Data bukan JSON → null; tanpa field `event` → "message". Dua event dalam satu potongan → dua panggilan.
  got.length = 0;
  feed('data: bukan json\n\nevent: change\ndata: {"seq":8}\n\n');
  expect(got).toEqual([
    { event: "message", id: null, data: null },
    { event: "change", id: null, data: { seq: 8 } },
  ]);

  // Blok tanpa baris data tidak dikirim (aturan SSE).
  got.length = 0;
  feed("event: hello\n\n");
  expect(got).toEqual([]);

  // BOM (U+FEFF) di awal aliran dibuang, termasuk bila potongan pertama hanya berisi BOM.
  const baru = pengurai();
  baru.feed(String.fromCharCode(0xfeff));
  baru.feed("event: hello\ndata: 1\n\n");
  expect(baru.got).toEqual([{ event: "hello", id: null, data: 1 }]);
});
