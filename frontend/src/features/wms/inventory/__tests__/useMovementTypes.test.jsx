// ADAPTASI P0 — label jenis mutasi dari katalog server (`GET /api/inventory/movement-types`), bukan peta di layar.
// Hasil di-cache per modul (satu permintaan untuk banyak pemakai); galat → label = kode mentah (tidak kosong).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import useMovementTypes, { invalidateMovementTypes, movementTypeOptions } from "../useMovementTypes";
import LedgerTable from "../LedgerTable";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

const KATALOG = {
  types: [
    { code: "manual_receipt", label: "Barang Masuk Manual", arah: "masuk", fisik: true },
    { code: "reservation", label: "Reservasi", arah: "non_fisik", fisik: false },
    { code: "putaway", label: "Penempatan Rak", arah: "pindah", fisik: true },
    { code: "poc_seed", label: "Data Uji POC", arah: "masuk", fisik: true, tampil_filter: false },
  ],
  status_fisik: ["available"],
};

let hasil = null;
function Probe() {
  hasil = useMovementTypes();
  return null;
}

let mounted = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 5; i += 1) await act(async () => {});
  mounted.push({ host, root });
  return host;
}

beforeEach(() => {
  mockGet.mockReset();
  invalidateMovementTypes();
  hasil = null;
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("label dari respons katalog; satu permintaan untuk banyak pemakai", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: KATALOG }));
  await mount(<><Probe /><Probe /></>);
  expect(mockGet).toHaveBeenCalledTimes(1);
  expect(mockGet.mock.calls[0][0]).toBe("/api/inventory/movement-types");
  expect(hasil.loading).toBe(false);
  expect(hasil.label("manual_receipt")).toBe("Barang Masuk Manual");
  expect(hasil.types.reservation).toEqual({ label: "Reservasi", arah: "non_fisik", fisik: false, tampil_filter: true });
  expect(hasil.label("zzz")).toBe("Mutasi lain (zzz)");   // jenis lama tak dikenal: sama dengan server
  expect(hasil.label("poc_seed")).toBe("Data Uji POC");   // tidak di penyaring, tetapi baris lama tetap berlabel
  expect(hasil.label("")).toBe("Mutasi tanpa jenis");
  await mount(<Probe />);   // pemakai baru: dari cache, tanpa permintaan lagi
  expect(mockGet).toHaveBeenCalledTimes(1);
  expect(hasil.label("putaway")).toBe("Penempatan Rak");
});

test("galat → label = kode mentah", async () => {
  mockGet.mockImplementation(() => Promise.reject(new Error("jaringan putus")));
  await mount(<Probe />);
  expect(hasil.loading).toBe(false);
  expect(hasil.label("manual_receipt")).toBe("manual_receipt");
  expect(hasil.label("")).toBe("Mutasi tanpa jenis");
});

test("pilihan penyaring: 'Semua jenis mutasi' lalu urut label, tanpa jenis data lama/skrip uji", () => {
  const types = Object.fromEntries(KATALOG.types.map(({ code, ...v }) => [code, { tampil_filter: true, ...v }]));
  expect(movementTypeOptions(types)).toEqual([
    { value: "", label: "Semua jenis mutasi" },
    { value: "manual_receipt", label: "Barang Masuk Manual" },
    { value: "putaway", label: "Penempatan Rak" },
    { value: "reservation", label: "Reservasi" },
  ]);
});

test("LedgerTable menampilkan label katalog", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: KATALOG }));
  const host = await mount(<LedgerTable movements={[
    { id: "m1", movement_type: "manual_receipt", quantity: 52.5, timestamp: "2026-12-20T03:00:00Z" },
    { id: "m2", movement_type: "zzz", quantity: -2, timestamp: "2026-12-20T04:00:00Z" },
  ]} />);
  expect(host.querySelector('[data-testid="movement-type-m1"]').textContent).toBe("Barang Masuk Manual");
  expect(host.querySelector('[data-testid="movement-type-m2"]').textContent).toBe("Mutasi lain (zzz)");
});
