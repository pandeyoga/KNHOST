// T-43 — rincian stok barang yang kosong di PT ini tetapi ada di PT lain: disebut, dengan pemiliknya bagi yang berhak, dan bisa diminta.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../services/apiClient";
import InventoryStatusBoard from "../InventoryStatusBoard";
import MobileStockAtp from "../../sales/mobile/MobileStockAtp";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api", BACKEND_URL: "" }));
jest.mock("../../internal_requests/InternalRequestCreateModal", () => ({ open, prefillProductId, prefillQty }) => (open ? <div data-testid="form-minta">{prefillProductId} {prefillQty}</div> : null));
jest.mock("../../../components/KNSelect", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const DUA = [{ entity_id: "k", entity_name: "Kanda Fabric", available: 50 }, { entity_id: "c", entity_name: "Cipta Sandang", available: 15 }];
const baris = (isi = {}) => ({ product_id: "p1", sku: "CRT", product_name: "Ceruty 15 A", unit: "yard", total_on_hand: 0, total_available: 0, total_reserved: 0, total_incoming: 0,
  total_atp: 0, total_hold: 0, total_pending_demand: 0, global_total: { available: 65 }, other_entities_available: 65, has_intercompany_opportunity: true, detail_scope: "group", pt_lain: DUA,
  by_entity: [], stock_figures: { unit: "yard", local: {}, global: {} }, ...isi });
const BOLEH = { internal_request: ["create"] };
let host; let root;
async function buka(Layar, row, props) {
  axios.get.mockImplementation((u, o) => Promise.resolve({ data: o?.params?.ringkas ? { tab: { "": 1, interco: 1 }, atp: {}, incoming: {} } : { items: [row], total: 1, page: 1, page_size: 25, pages: 1 } }));
  await act(async () => { root.render(<Layar {...props} />); });
  await act(async () => { await new Promise((r) => setTimeout(r, 350)); });
}
const rincian = async (row, izin = BOLEH, pt = "s") => {
  await buka(InventoryStatusBoard, row, { currentUser: { permissions: izin }, selectedEntity: pt, entities: [{ id: "s", short_name: "Sukacita" }] });
  await act(async () => { q("status-board-row-p1").click(); });
  return q("status-board-detail-p1-body").textContent.replace(/\s+/g, " ");
};
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test("kosong di sini, ada di PT lain: disebut dengan pemiliknya, dan tombol mintanya mengisi jumlahnya", async () => {
  const teks = await rincian(baris());
  expect(teks).toMatch(/PT ini belum punya stok/);
  expect(teks).toMatch(/Kanda Fabric 50 yard dan Cipta Sandang 15 yard/);
  expect(teks).not.toMatch(/Belum ada stok/);
  await act(async () => { q("status-board-request-p1").click(); });
  expect(q("form-minta").textContent).toBe("p1 65");
});

test("orang yang hanya boleh melihat satu PT: angka gabungan tanpa nama pemilik, tombolnya tetap ada", async () => {
  const teks = await rincian(baris({ detail_scope: "own_entity", pt_lain: [] }));
  expect(teks).toMatch(/PT ini belum punya stok/);
  expect(teks).toMatch(/PT lain 65 yard/);
  expect(teks).not.toMatch(/Kanda|Cipta/);
  expect(q("status-board-request-p1")).not.toBeNull();
});

test("tanpa izin meminta tidak ada tombol dan tidak ada petunjuknya", async () => {
  expect(await rincian(baris(), {})).not.toMatch(/Pilih satu PT/);
  expect(q("status-board-request-p1")).toBeNull();
});

test("stok PT lain tidak bisa dipesan (BS, diperbaiki): dikatakan begitu, bukan 'belum ada stok'", async () => {
  const teks = await rincian(baris({ other_entities_available: 0, has_intercompany_opportunity: false, pt_lain: [] }));
  expect(teks).toMatch(/PT ini belum punya stok/);
  expect(teks).toMatch(/tidak bisa dipesan/);
  expect(q("status-board-request-p1")).toBeNull();
});

test("tidak ada di PT mana pun: kalimat lamanya tetap", async () => {
  expect(await rincian(baris({ other_entities_available: 0, has_intercompany_opportunity: false, pt_lain: [], global_total: { available: 0 } }))).toMatch(/Belum ada stok atau barang akan datang/);
});

test("HP: kartunya menyebut pemiliknya bila berhak, atau 'PT lain' bila tidak", async () => {
  await buka(MobileStockAtp, baris(), { user: { permissions: BOLEH }, selectedEntity: "s" });
  expect(q("m-stock-interco-p1").textContent).toMatch(/Kanda Fabric 50 yard dan Cipta Sandang 15 yard/);
  await act(async () => { root.unmount(); }); root = createRoot(host);
  await buka(MobileStockAtp, baris({ pt_lain: [] }), { user: { permissions: BOLEH }, selectedEntity: "s" });
  expect(q("m-stock-interco-p1").textContent).toMatch(/PT lain 65 yard/);
});
