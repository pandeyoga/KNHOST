// PLB-T3 — pemilih toko server (pemegang + belanja terakhir). API ditiru; jeda cari 300 ms.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

/* eslint-disable import/first */
import TokoPicker from "../crm/picker/TokoPicker";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }

const dasar = { entity_id: "ent_ksc", entity_name: "Sukacita", code: "", verification_status: "belum", last_order_at: "", hari_sejak_belanja: null,
  assigned_sales_id: "", assigned_sales_name: "", kunci: "" };
const ROWS = [
  { ...dasar, id: "c1", name: "Toko Michi", city: "Bandung", assigned_sales_id: "s2", assigned_sales_name: "Rina", relasi: "lain",
    bisa_pilih: false, kunci: "TOKO_SALES_LAIN", last_order_at: "2026-10-12", hari_sejak_belanja: 60 },
  { ...dasar, id: "c2", name: "Toko Sari", city: "Bandung", assigned_sales_id: "s1", assigned_sales_name: "Anda", relasi: "milik",
    bisa_pilih: true, last_order_at: "2026-12-02", hari_sejak_belanja: 9, verification_status: "terverifikasi",
    phone: "0811", addresses: [{ id: "a1", street: "Jl. Satu" }], sales_team: [], segment: "Retail", status: "active",
    shared_walk_in: false, tax_profile: { always_tax_invoice: false } },
  { ...dasar, id: "c3", name: "Toko Abadi", city: "Cimahi", relasi: "lepas", bisa_pilih: false, kunci: "TOKO_LEPAS",
    last_order_at: "2026-08-01", hari_sejak_belanja: 132, verification_status: "menunggu" },
  { ...dasar, id: "c4", name: "Toko Baru", city: "Garut", relasi: "tim", bisa_pilih: true, assigned_sales_name: "Dewi",
    verification_status: "ditolak" },
];
const envelope = (items) => ({ data: { items, total: items.length, page: 1, page_size: 30, has_more: false } });

let root; let host;
async function mount(props = {}) {
  host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<TokoPicker entityId="ent_ksc" testId="tp" onPick={() => {}} {...props} />); });
  await flush();
}
afterEach(async () => {
  await act(async () => { root.unmount(); }); host.remove(); mockGet.mockReset(); jest.useRealTimers();
});

test("baris contoh tampil dengan pemegang, belanja terakhir, tombol, dan lencana", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  await mount();
  expect(q("tp-row-c1").textContent).toContain("Toko Michi · Bandung");
  expect(q("tp-row-c1").textContent).toContain("Dipegang: Rina · Belanja terakhir 12 Okt 2026 (60 hr)");
  expect(q("tp-pick-c1").textContent.trim()).toBe("terkunci");
  expect(q("tp-row-c2").textContent).toContain("Milik Anda · Belanja terakhir 2 Des 2026 (9 hr)");
  expect(q("tp-pick-c2").textContent).toBe("Pilih");
  expect(q("tp-row-c2").textContent).toContain("Terverifikasi");
  expect(q("tp-row-c3").textContent).toContain("Lepas · Belanja terakhir 1 Agu 2026 (132 hr)");
  expect(q("tp-row-c3").textContent).toContain("Menunggu verifikasi");
  expect(q("tp-ajukan-c3").textContent).toBe("Ajukan pegang");   // PLB-T8 — baris lepas terkunci membawa tombol bawaan
  expect(q("tp-row-c4").textContent).toContain("Tim Anda · Belum pernah belanja");
  expect(q("tp-row-c4").textContent).toContain("Ditolak");
  expect(q("tp-row-c1").textContent).not.toContain("Terverifikasi");   // status belum = tanpa lencana
});

test("baris lain terkunci: nonaktif, tooltip TOKO_SALES_LAIN, tidak memanggil onPick", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  const onPick = jest.fn();
  await mount({ onPick });
  const b = q("tp-pick-c1");
  expect(b.disabled).toBe(true);
  expect(b.getAttribute("title")).toBe("Toko Toko Michi dipegang Rina. Pesanan hanya bisa dibuat oleh sales pemegangnya.");
  await act(async () => { b.click(); });
  expect(onPick).not.toHaveBeenCalled();
});

test("baris milik memanggil onPick dengan addresses", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  const onPick = jest.fn();
  await mount({ onPick });
  await act(async () => { q("tp-pick-c2").click(); });
  expect(onPick).toHaveBeenCalledTimes(1);
  expect(onPick.mock.calls[0][0].addresses).toEqual([{ id: "a1", street: "Jl. Satu" }]);
});

test("baris lepas terkunci: onAjukanPegang dari pemanggil menggantikan dialog bawaan", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  const onAjukanPegang = jest.fn(); const onPick = jest.fn();
  await mount({ onAjukanPegang, onPick });
  await act(async () => { q("tp-ajukan-c3").click(); });
  expect(onAjukanPegang).toHaveBeenCalledWith(expect.objectContaining({ id: "c3" }));
  expect(onPick).not.toHaveBeenCalled();
});

test("mengetik memicu satu permintaan sesudah 300 ms", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  await mount();
  jest.useFakeTimers();
  mockGet.mockClear();
  const input = q("tp-search");
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(input, "mic"); input.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { jest.advanceTimersByTime(299); });
  expect(mockGet).not.toHaveBeenCalled();
  await act(async () => { jest.advanceTimersByTime(2); });
  expect(mockGet).toHaveBeenCalledTimes(1);
  expect(mockGet.mock.calls[0][0]).toBe("/api/customer-picker");
  expect(mockGet.mock.calls[0][1].params).toMatchObject({ q: "mic", entity_id: "ent_ksc", page: 1 });
});
