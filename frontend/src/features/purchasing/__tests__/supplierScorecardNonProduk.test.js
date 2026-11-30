// G4-C putaran perbaikan 2 — tab Skor kartu pemasok NON-PRODUK: server menjawab 200 `applicable false` berkalimat;
// layar menampilkan kalimat itu (bukan galat "Supplier tidak ditemukan", bukan ajakan menunggu PO).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SupplierScorecard from "../SupplierScorecard";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await Promise.resolve(); });
}
afterEach(() => { roots.forEach((r) => act(() => r.unmount())); roots = []; document.body.innerHTML = ""; mockGet.mockReset(); });

test("pemasok non-produk: kalimat tidak dinilai dari server, tanpa galat", async () => {
  const pesan = "Pemasok non-produk tidak dinilai skor: tanpa PO dan penerimaan barang.";
  mockGet.mockResolvedValue({ data: { supplier_id: "s1", has_data: false, applicable: false, message: pesan } });
  await mount(<SupplierScorecard supplierId="s1" />);
  expect(q("scorecard-error")).toBeNull();
  expect(q("scorecard-empty").textContent).toContain(pesan);
  expect(q("scorecard-empty").textContent).not.toContain("Belum ada transaksi PO");
});

test("pemasok produk tanpa PO: tetap kalimat kosong lama", async () => {
  mockGet.mockResolvedValue({ data: { supplier_id: "s2", has_data: false, metrics: {} } });
  await mount(<SupplierScorecard supplierId="s2" />);
  expect(q("scorecard-empty").textContent).toContain("Belum ada transaksi PO untuk supplier ini.");
});
