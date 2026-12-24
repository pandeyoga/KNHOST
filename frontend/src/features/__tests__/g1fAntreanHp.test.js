/** G1-F (UANG-04) — antrean HP tidak pernah membuang isian: hanya hilang bila berhasil atau dihapus pengguna. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "axios";
import { setActiveEntity } from "../../services/apiClient";
import OfflineBanner from "../mobile/OfflineBanner";
import MobileLeads from "../sales/mobile/MobileLeads";
import { OutboundActions } from "../mobile/MobileTaskActions";
import { enqueue, kirimLagi, offlinePost, pending, results, syncQueue } from "../../utils/offlineQueue";

jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askConfirm: () => Promise.resolve(true) }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
/** Majukan jam tiruan sambil memberi giliran pada janji (jest 27 belum punya versi Async). */
const maju = async (ms) => { for (let t = 0; t < ms; t += 250) { jest.advanceTimersByTime(250); for (let i = 0; i < 30; i += 1) await Promise.resolve(); } };   // eslint-disable-line no-await-in-loop
let jawab; let masuk; const asli = axios.defaults.adapter;
const tolak = (config, status, detail) => Object.assign(new Error(String(status)), { config, response: { status, headers: {}, config, data: detail === undefined ? "<html>Bad Gateway</html>" : { detail } } });
beforeEach(() => {
  jest.useFakeTimers(); localStorage.clear(); sessionStorage.clear(); masuk = [];
  Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
  localStorage.setItem("kn_user", JSON.stringify({ id: "u-a" })); setActiveEntity("ent_ksc");
  axios.defaults.adapter = async (config) => {
    masuk.push({ url: config.url, kunci: config.headers["Idempotency-Key"], data: config.data });
    return { data: (await jawab(config, masuk.length)) || {}, status: 200, statusText: "OK", headers: {}, config };
  };
});
afterEach(() => { jest.clearAllTimers(); jest.useRealTimers(); document.body.innerHTML = ""; });
afterAll(() => { axios.defaults.adapter = asli; });
const antre = (key, url = `/api/x/${key}`, more = {}) => enqueue({ key, method: "post", url, data: { notes: key }, label: key, ...more });

test("server 502: isian tetap di antrean, dicoba lagi otomatis dengan kunci sama, lalu terkirim", async () => {
  jawab = (c, n) => { if (n === 1) throw tolak(c, 502); };
  antre("k1"); await syncQueue();
  expect(pending().map((x) => [x.key, Boolean(x.galat)])).toEqual([["k1", false]]);
  await maju(6000);
  expect(pending()).toEqual([]); expect(masuk.map((m) => m.kunci)).toEqual(["k1", "k1"]);
  expect(results()[0].ok).toBe(true);
});

test("'masih diproses' tidak dilaporkan gagal dan tidak dibuang", async () => {
  jawab = (c) => { throw tolak(c, 409, { code: "SAGA_IN_PROGRESS", message: "Sedang diproses" }); };
  antre("k1"); await syncQueue();
  expect(pending()).toHaveLength(1); expect(pending()[0].galat).toBeFalsy(); expect(results()).toEqual([]);
});

test("ditolak server: tetap di antrean berlabel; aksi lain jalan; kirim lagi memakai kunci baru", async () => {
  jawab = (c, n) => { if (n === 1) throw tolak(c, 400, "Stok tidak cukup"); };
  antre("k1"); antre("k2"); await syncQueue();
  expect(pending()).toHaveLength(1); expect(pending()[0].galat).toMatchObject({ status: 400, pasti: true, detail: "Stok tidak cukup" });
  await kirimLagi("k1");
  expect(pending()).toEqual([]); expect(masuk[2].kunci).not.toBe("k1");
});

test("server galat 500: berlabel, kirim lagi memakai kunci yang sama (belum pasti tercatat)", async () => {
  jawab = (c, n) => { if (n === 1) throw tolak(c, 500); };
  antre("k1"); await syncQueue(); expect(pending()[0].galat.pasti).toBe(false);
  await kirimLagi("k1"); expect(masuk.map((m) => m.kunci)).toEqual(["k1", "k1"]);
});

test("Selesai tidak mendahului Terima yang gagal pada tugas yang sama", async () => {
  jawab = (c) => { if (c.url.endsWith("scan-receive")) throw tolak(c, 400, "Kode salah"); };
  antre("t1", "/api/inbound/tasks/T1/scan-receive"); antre("t2", "/api/inbound/tasks/T1/complete"); antre("t3", "/api/inbound/tasks/T2/complete");
  await syncQueue();
  expect(pending().map((x) => x.key)).toEqual(["t1", "t2"]);
  expect(masuk.map((m) => m.url)).toEqual(["/api/inbound/tasks/T1/scan-receive", "/api/inbound/tasks/T2/complete"]);
});

test("aksi yang direkam selagi sinkron berjalan tidak tertimpa", async () => {
  jawab = (c, n) => { if (n === 1) antre("baru"); };
  antre("k1"); await syncQueue();
  expect(masuk.map((m) => m.kunci)).toEqual(["k1", "baru"]); expect(pending()).toEqual([]);
});

test("kirim langsung: server galat lalu ditekan lagi = kunci sama; isian sama sesudah masuk antrean = aksi baru", async () => {
  jawab = (c, n) => { if (n === 1) throw tolak(c, 502); if (n >= 3) throw Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }); };
  await expect(offlinePost("/api/sales-orders", { a: 1 })).rejects.toBeTruthy();
  await offlinePost("/api/sales-orders", { a: 1 });
  expect(masuk[1].kunci).toBe(masuk[0].kunci);
  await offlinePost("/api/sales-orders", { a: 1 }); await offlinePost("/api/sales-orders", { a: 1 });
  expect(new Set(pending().map((x) => x.key)).size).toBe(2);
});

test("layar: Perlu diperbaiki → Buka, ubah jumlah, buang satu barang, kirim lagi; Hapus hanya atas permintaan", async () => {
  jawab = (c, n) => { if (n <= 2) throw tolak(c, 400, "Stok Katun tidak cukup"); };
  enqueue({ key: "so", method: "post", url: "/api/sales-orders", label: "Pesanan Toko A", baris: ["Katun", "Rayon"],
    data: { customer_id: "c1", items: [{ product_id: "p1", quantity: 50, unit: "yard" }, { product_id: "p2", quantity: 20, unit: "yard" }] } });
  antre("lain"); await syncQueue();
  const host = document.body.appendChild(document.createElement("div"));
  await act(async () => { createRoot(host).render(<OfflineBanner />); });
  const el = (id) => document.querySelector(`[data-testid="${id}"]`);
  const tekan = (id) => act(async () => { el(id).click(); await maju(50); });
  await act(async () => { await maju(50); });
  expect(el("mw-offline-status").textContent).toContain("2 aksi perlu diperbaiki");
  await tekan("mw-offline-lihat");
  expect(el("antrean-label-so").textContent).toBe("Perlu diperbaiki"); expect(el("antrean-galat-so").textContent).toBe("Stok Katun tidak cukup");
  await tekan("antrean-buka-so");
  expect(el("antrean-baris-0").textContent).toContain("Katun");
  const isian = el("antrean-isian-items.0.quantity");
  await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(isian, "30,5"); isian.dispatchEvent(new Event("input", { bubbles: true })); });
  await tekan("antrean-baris-hapus-1"); await tekan("antrean-isian-kirim");
  expect(JSON.parse(masuk[2].data)).toEqual({ customer_id: "c1", items: [{ product_id: "p1", quantity: 30.5, unit: "yard" }] });
  expect(masuk[2].kunci).not.toBe("so"); expect(pending().map((x) => x.key)).toEqual(["lain"]);
  await tekan("antrean-hapus-lain"); expect(pending()).toEqual([]);
});

test("prospek yang sudah masuk antrean: form ditutup dengan kabar, membukanya lagi mulai kosong", async () => {
  jawab = (c) => { if (c.method === "post") throw Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }); return []; };
  const host = document.body.appendChild(document.createElement("div"));
  await act(async () => { createRoot(host).render(<MobileLeads />); await maju(250); });
  const el = (id) => document.querySelector(`[data-testid="${id}"]`);
  await act(async () => { el("m-lead-new").click(); });
  const isi = el("lead-form-name");
  await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(isi, "Bu Rina"); isi.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { el("lead-form-save").click(); await maju(250); });
  expect(pending()).toHaveLength(1); expect(el("m-leads-msg").textContent).toContain("tersimpan di HP");
  expect(el("lead-form-save")).toBeNull();
  await act(async () => { el("m-lead-new").click(); });
  expect(el("lead-form-name").value).toBe(""); expect(el("lead-form-save").disabled).toBe(true);
});

test("ambil darurat yang sudah masuk antrean: jumlah dikosongkan supaya tidak terambil dua kali", async () => {
  jawab = (c) => { if (c.method === "post") throw Object.assign(new Error("putus"), { code: "ERR_NETWORK", config: c }); return []; };
  const host = document.body.appendChild(document.createElement("div"));
  const t = { id: "T9", status: "picking", quantity: 50, picked_qty: 0, shipped_qty: 0, unit: "yard", product_name: "Katun" };
  await act(async () => { createRoot(host).render(<OutboundActions task={t} />); await maju(250); });
  const el = (id) => host.querySelector(`[data-testid="${id}-T9"]`);
  const isi = (id, v) => act(async () => { const e = el(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { el("mw-pick-emergency-toggle").click(); });
  await isi("mw-pick-qty", "20"); await isi("mw-pick-reason", "label rusak");
  await act(async () => { el("mw-pick-emergency-btn").click(); await maju(250); });
  expect(pending()).toHaveLength(1);
  expect(el("mw-pick-qty").value).toBe(""); expect(el("mw-pick-emergency-btn").disabled).toBe(true);
});
