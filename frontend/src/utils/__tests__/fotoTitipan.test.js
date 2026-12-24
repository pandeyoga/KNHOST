// G3-C — foto pemeriksaan yang belum terkirim: isinya dititip di HP, antreannya ringan, dan kirimannya kembali utuh.
import http from "axios";

/** IndexedDB seperlunya: satu gudang, satu rak. `isi` bertahan walau modulnya dimuat ulang (aplikasi dibuka lagi). */
function pasangGudang(isi) {
  const minta = (kerja) => { const r = {}; setTimeout(() => { r.result = kerja(); r.onsuccess?.(); }, 0); return r; };
  const db = { createObjectStore: () => {}, transaction: () => {
    const tx = { objectStore: () => ({ put: (v, k) => { isi.set(k, v); return {}; }, get: (k) => ({ result: isi.get(k) }), delete: (k) => { isi.delete(k); return {}; } }) };
    setTimeout(() => tx.oncomplete?.(), 0); return tx;
  } };
  window.indexedDB = { open: () => minta(() => db) };
}
const FOTO = { id: "f1", name: "cacat.jpg", type: "image/jpeg", data: "A".repeat(5000) };
let isi; let antre; let titip;
const muat = () => { jest.resetModules(); jest.doMock("axios", () => http); antre = require("../offlineQueue"); titip = require("../fotoTitipan"); };
const putus = () => { http.defaults.adapter = async () => { const e = new Error("Network Error"); e.code = "ERR_NETWORK"; throw e; }; };
beforeEach(() => { localStorage.clear(); isi = new Map(); pasangGudang(isi); http.defaults.headers.common["X-Entity-Id"] = "ent_ksc"; muat(); });
afterEach(() => { delete window.indexedDB; });

test("tanpa sinyal: isi foto dititip, antrean ringan; dikirim utuh walau aplikasi sempat ditutup; titipannya lalu dibuang", async () => {
  putus();
  const r = await antre.offlinePost("/api/x/inspect", { part: "qc", photos: [FOTO] }, { titip: true, idempotencyKey: "k1", label: "Periksa RL-1" });
  expect(r.queued).toBe(true); expect(localStorage.getItem("kn_offline_queue")).not.toContain("AAAA");
  expect(antre.pending()[0].data.photos).toEqual([{ id: "f1", name: "cacat.jpg", type: "image/jpeg", titip: true }]);
  muat();
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push([c.headers.get("Idempotency-Key"), c.data]); return { data: {}, status: 200, statusText: "OK", headers: {}, config: c }; };
  await antre.syncQueue();
  expect(kirim).toEqual([["k1", JSON.stringify({ part: "qc", photos: [FOTO] })]]); expect(antre.pending()).toEqual([]);
  await new Promise((ok) => setTimeout(ok, 20)); expect(isi.size).toBe(0);
});

test("titipan hilang: butirnya ditandai perlu diperbaiki dan tidak dikirim tanpa foto", async () => {
  putus(); await antre.offlinePost("/api/x/inspect", { photos: [FOTO] }, { titip: true });
  isi.clear(); muat(); const kirim = jest.fn(); http.defaults.adapter = kirim;
  await antre.syncQueue();
  expect(kirim).not.toHaveBeenCalled(); expect(antre.pending()[0].galat.detail).toContain("ambil ulang fotonya");
});

test("HP tanpa tempat titipan, atau pengirim yang tidak menitip: fotonya tetap utuh di antrean", async () => {
  putus(); await antre.offlinePost("/api/y", { photos: [{ name: "a.jpg", data: "QUJD" }] }, {});
  delete window.indexedDB; muat(); await antre.offlinePost("/api/x/inspect", { photos: [FOTO] }, { titip: true });
  expect(antre.pending().map((i) => i.data.photos[0].data.length)).toEqual([4, 5000]);
});

test("sinyal lemah tetapi HP mengira masih tersambung: dikirim ulang sendiri dengan kunci yang sama, tanpa menekan Kirim", async () => {
  const jadwal = jest.spyOn(window, "setTimeout"); putus();
  await antre.offlinePost("/api/x/inspect", { part: "qc" }, { idempotencyKey: "k9" });
  const nanti = jadwal.mock.calls.find(([, ms]) => ms === 5000); jadwal.mockRestore();
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push(c.headers.get("Idempotency-Key")); return { data: {}, status: 200, statusText: "OK", headers: {}, config: c }; };
  expect(nanti).toBeTruthy(); nanti[0](); await new Promise((ok) => setTimeout(ok, 30));
  expect(kirim).toEqual(["k9"]); expect(antre.pending()).toEqual([]);
});
