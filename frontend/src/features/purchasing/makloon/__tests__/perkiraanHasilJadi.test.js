// GUDANG-2 (T-37): Perkiraan Hasil Jadi terbuka berisi order makloon yang berjalan, dan alat hitungnya dua arah dengan satuan dari master. Semua angkanya dari
// server; layar tidak menghitung sendiri.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonEstimateView from "../MakloonEstimateView";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../components/ProductSelect", () => (props) => (
  <button type="button" data-testid={props.triggerTestId} onClick={() => props.onSelect(props.triggerTestId === "estimate-bahan" ? { id: "bn", name: "Benang 30s", base_unit: "kg" } : { id: "jd", name: "Kain Jadi", base_unit: "yard" })}>{props.valueName || "pilih"}</button>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const BARIS = [
  { mko_id: "m1", mko_number: "KSC/MKO-00012", entity_id: "ent_ksc", mitra: "Pencelup Jaya", tahap: "Celup", seq: 1, jumlah_langkah: 2, bahan: "Greige Lurik", hasil: "PFD Lurik", akhir: "Kain Jadi", akhir_id: "jd", satuan_akhir: "yard",
    dikirim: 500, satuan_bahan: "yard", perkiraan: 480, kembali: 0, sisa: 480, selisih: null, satuan_hasil: "yard", eta: "2026-12-20", keadaan: "di_mitra", lewat: true, umur_hari: 30 },
  { mko_id: "m2", mko_number: "KSC/MKO-00013", entity_id: "ent_ksc", mitra: "Rajut Satu", tahap: "Rajut", seq: 1, jumlah_langkah: 1, bahan: "Benang 30s", hasil: "Greige 30s", akhir: "Greige 30s", akhir_id: "g", satuan_akhir: "kg",
    dikirim: 40, satuan_bahan: "kg", perkiraan: 39.2, kembali: 35.28, sisa: 0, selisih: -3.92, selisih_pct: -10, satuan_hasil: "kg", keadaan: "kurang", lewat: false },
];
let butuh; let root; let host;
beforeEach(() => {
  butuh = { ready: true, produk: { product_id: "jd", name: "Kain Jadi", satuan: "yard" }, asal: { jenis: "rute", nama: "R" }, bahan: { product_id: "bn", name: "Benang 30s", satuan: "kg", butuh: 212.5, ada: 300, kurang: 0 },
    rantai: [{ jenis: "barang", product_id: "jd", name: "Kain Jadi", tahap: "Jadi", butuh: 1000, ada: 20, satuan: "yard" }, { jenis: "proses", tahap: "Celup", mitra: "Pencelup Jaya", susut_pct: 4, sumber_susut: "kontrak KSC/SCT-1" },
      { jenis: "barang", product_id: "bn", name: "Benang 30s", tahap: "Benang", butuh: 212.5, ada: 300, satuan: "kg" }] };
  mockGet.mockReset();
  mockGet.mockImplementation(async (url) => ({ data: url.endsWith("/berjalan") ? { items: BARIS, total: 2, page: 1, page_size: 20, jumlah: { semua: 2, di_mitra: 1, lewat: 1, kurang: 1 } }
    : url.endsWith("/kebutuhan") ? butuh
      : url.endsWith("/dari-bahan") ? { qty_bahan: 300, bahan: { base_unit: "kg" }, items: [{ product_id: "jd", name: "Kain Jadi", langkah: 2, rute: "R", estimasi_jadi: 1411.76, satuan: "yard" }] } : {} }));
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; });
const buka = async (perms, pt = "ent_ksc") => {
  await act(async () => { root.render(<MakloonEstimateView currentUser={{ permissions: perms }} selectedEntity={pt} />); });
  await tunggu(); await tunggu(420);
};
const SEMUA = { makloon_estimate: ["view"], makloon_order: ["view"] };

test("terbuka berisi: order berjalan dengan bahan dikirim, perkiraan, yang kembali, dan sisa atau selisihnya", async () => {
  await buka(SEMUA);
  expect(q("estimate-order-m1").textContent).toMatch(/KSC\/MKO-00012.*Pencelup Jaya.*langkah 1 dari 2.*500 yard.*480 yard.*0 yard.*sisa 480 yard.*lewat tenggat, 30 hari di mitra/);
  expect(q("estimate-order-m2").textContent).toMatch(/40 kg.*39,2 kg.*35,28 kg.*kurang 3,92 kg \(10/);
  expect(q("estimate-angka-lewat").textContent).toMatch(/1/);
});
test("barang dari order pertama langsung terhitung; hasilnya dari server, satuan dari master", async () => {
  await buka(SEMUA);
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-perkiraan/kebutuhan", { params: { product_id: "jd", qty: 1000 } });
  expect(q("hitung-kesimpulan").textContent).toMatch(/Siapkan 212,5 kg Benang 30s\. Stoknya cukup/);
  expect(q("hitung-barang-jd").textContent).toMatch(/1\.000 yard/);
});
test("bahan kurang disebut kurang berapa", async () => {
  butuh.bahan = { ...butuh.bahan, ada: 100, kurang: 112.5 };
  await buka(SEMUA);
  expect(q("hitung-kesimpulan").textContent).toMatch(/Stoknya 100 kg, masih kurang 112,5 kg/);
});
test("barang yang belum punya rute: sebabnya disebut dan bahannya boleh dipilih sendiri, bukan jalan buntu", async () => {
  butuh = { ready: false, reason: "Rute barang ini belum dibuat.", bisa_pilih: true, produk: butuh.produk };
  await buka(SEMUA);
  expect(q("hitung-belum").textContent).toMatch(/Rute barang ini belum dibuat/);
  await act(async () => { q("estimate-asal").click(); }); await tunggu(420);
  expect(mockGet).toHaveBeenLastCalledWith("/api/makloon-perkiraan/kebutuhan", { params: { product_id: "jd", qty: 1000, bahan_id: "jd" } });
});
test("arah sebaliknya: punya bahan sekian jadi berapa", async () => {
  await buka(SEMUA);
  await act(async () => { [...document.querySelectorAll('[role="tab"]')].find((t) => /Jadinya berapa/.test(t.textContent)).click(); });
  await act(async () => { q("estimate-bahan").click(); }); await tunggu(420);
  expect(q("hitung-jadi").textContent).toMatch(/Dari 300 kg bisa menjadi.*Kain Jadi.*1\.411,76 yard/);
});
test("tanpa izin melihat order: hanya alat hitung; semua PT sekaligus: diminta memilih PT, tidak menghitung", async () => {
  await buka({ makloon_estimate: ["view"] });
  expect(q("estimate-order")).toBeNull();
  expect(mockGet.mock.calls.some(([u]) => u.endsWith("/berjalan"))).toBe(false);
  await act(async () => { root.unmount(); }); root = createRoot(host); mockGet.mockClear();
  await buka(SEMUA, "all");
  expect(q("hitung-bahan").textContent).toMatch(/Pilih satu PT/);
  expect(mockGet.mock.calls.some(([u]) => u.endsWith("/kebutuhan"))).toBe(false);
});
