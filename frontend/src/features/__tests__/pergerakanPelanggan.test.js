// PLB-T12 — tab "Pergerakan Pelanggan": ringkasan per sales dari API, saringan Sales tersembunyi untuk sales
// (cakupan data milik sendiri), dan kolom CSV memuat "Nama toko / brand" + "Hari tanpa belanja".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerMovementView from "../crm/movement/CustomerMovementView";
import { KOLOM_TOKO, KOLOM_PINDAH } from "../crm/movement/useCustomerMovement";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } }, API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const env = (items) => ({ data: { items, total: items.length, page: 1, page_size: 20, has_more: false } });
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push({ root, host });
  await act(async () => { root.render(el); });
  await flush();
}
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = []; mockGet.mockReset();
});
beforeEach(() => {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/customer-movement/summary")) {
      return Promise.resolve(env([
        { sales_id: "s1", sales_name: "Bima", dipegang: 12, belanja_periode: 9, tanpa_belanja: 2, baru: 1, pindah_masuk: 3, pindah_keluar: 4 },
        { sales_id: "", sales_name: "Lepas", dipegang: 5 }]));
    }
    if (url.endsWith("/sales-users")) return Promise.resolve({ data: [{ id: "s1", name: "Bima" }] });
    return Promise.resolve(env([]));
  });
});

test("ringkasan tampil dengan angka dari API", async () => {
  await mount(<CustomerMovementView currentUser={{ role: "manager" }} selectedEntity="all" />);
  const baris = q("movement-sum-s1");
  expect(baris.textContent).toContain("Bima");
  expect(Array.from(baris.querySelectorAll("td")).map((t) => t.textContent)).toEqual(["Bima", "12", "9", "2", "1", "3", "4"]);
  expect(q("movement-sum-lepas").textContent).toContain("5");
  expect(q("movement-filter-sales")).not.toBeNull();
});

test("pengguna sales tidak melihat saringan Sales", async () => {
  await mount(<CustomerMovementView currentUser={{ role: "sales" }} selectedEntity="all" />);
  expect(q("movement-filter-sales")).toBeNull();
  const tampilan = q("movement-tampilan");   // saringan status milik daftar toko
  await act(async () => { tampilan.value = "toko"; tampilan.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush();
  expect(q("movement-filter-sales")).toBeNull();
  expect(q("movement-filter-status")).not.toBeNull();
  expect(mockGet.mock.calls.some(([u]) => u.endsWith("/sales-users"))).toBe(false);
});

test("kolom ekspor memuat judul yang disepakati", () => {
  const h = KOLOM_TOKO.map((c) => c.header);
  expect(h).toEqual(["Nama toko / brand", "Kode", "Kota", "Sales", "PT", "Belanja terakhir", "Hari tanpa belanja",
    "Nilai belanja periode", "Status", "Kasus"]);
  expect(KOLOM_PINDAH.map((c) => c.header)).toEqual(["Tanggal", "Nama toko / brand", "Dari sales", "Ke sales", "Dari PT", "Ke PT",
    "Jenis", "Alasan", "Oleh"]);
});

// Review akhir T12 — jawaban ringkasan permintaan LAMA yang datang sesudah jawaban terbaru tidak menimpa angkanya.
test("jawaban ringkasan lama yang datang belakangan diabaikan", async () => {
  let lepasLama = null;
  const baris = (dipegang) => env([{ sales_id: "s1", sales_name: "Bima", dipegang, belanja_periode: 0, tanpa_belanja: 0,
    baru: 0, pindah_masuk: 0, pindah_keluar: 0 }]);
  mockGet.mockImplementation((url, cfg) => {
    if (url.endsWith("/customer-movement/summary")) {
      if (!cfg?.params?.sales_id) return new Promise((res) => { lepasLama = () => res(baris(99)); });   // lambat
      return Promise.resolve(baris(7));
    }
    if (url.endsWith("/sales-users")) return Promise.resolve({ data: [{ id: "s1", name: "Bima" }] });
    return Promise.resolve(env([]));
  });
  await mount(<CustomerMovementView currentUser={{ role: "manager" }} selectedEntity="all" />);
  const pilih = q("movement-filter-sales");
  await act(async () => { pilih.value = "s1"; pilih.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush();
  const angka = () => Array.from(q("movement-sum-s1").querySelectorAll("td")).map((t) => t.textContent)[1];
  expect(angka()).toBe("7");
  expect(lepasLama).not.toBeNull();
  await act(async () => { lepasLama(); });
  await flush();
  expect(angka()).toBe("7");   // bukan 99 dari permintaan pertama (tanpa saringan Sales)
});
