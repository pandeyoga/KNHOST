// G1-H (tinjauan 1) — panel harga & pemenuhan pesanan khusus: biaya mengikuti pemenang dan jalur yang dipakai.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../services/apiClient";
import SpecialOrderFulfillmentPanel from "../SpecialOrderFulfillmentPanel";
import SpecialOrderPricingPanel from "../SpecialOrderPricingPanel";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const HARGA = { locked: true, cost_kind: "kontrak", cost_price: 40000, base_unit: "yard", unit: "yard", quantity: 100, final_unit_price: 38000,
  price_per_unit: 38000, total: 3800000, margin_actual_pct: -5, loss: true, supplier_name: "Pemasok Jadi", basis: "pic" };
const OD = { id: "o1", number: "SORD-1", status: "confirmed", customer_decision: "acc", items: [], pricing: HARGA, chain: {} };
let root;
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
}
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });
const pengguna = { permissions: { od_pricing: ["view_cost", "lock", "set_price"], order: ["update"] } };

test("jalur diganti sesudah harga dikunci: biaya baru tampil beserta biaya saat dikunci", async () => {
  axios.get.mockResolvedValue({ data: { ...HARGA, cost_at_lock: { cost_kind: "makloon", cost_price: 35000 } } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={pengguna} />);
  expect(q("od-price-cost").textContent).toContain("40.000");
  expect(q("od-price-cost-ganti").textContent).toContain("saat dikunci Rp 35.000");
});

test("harga beli belum ada: disebut belum ada dengan alasannya, bukan Rp 0", async () => {
  axios.get.mockResolvedValue({ data: { ...HARGA, cost_price: 0, cost_incomplete: true, cost_note: "Biaya belum lengkap: harga belinya belum ada", margin_actual_pct: null, loss: false } });
  await pasang(<SpecialOrderPricingPanel order={OD} currentUser={pengguna} />);
  expect(q("od-price-cost").textContent).toContain("belum ada");
  expect(q("od-price-cost").textContent).not.toContain("Rp 0");
  expect(q("od-price-cost-kurang").textContent).toContain("harga belinya belum ada");
});

test("pemenuhan menyebut jalur mengikuti pemenang sample", async () => {
  axios.get.mockResolvedValue({ data: { can: { choose_route: true }, routes: [], items: [{ key: "i1", line_no: 1, description: "Kain", quantity: 100, unit: "yard",
    route: "", default_route: "purchase", route_from: "pemenang", effective_route: "purchase", source_mode: "makloon", status: "ready", blockers: [], warnings: [],
    docs: [], active_docs: [], history_docs: [], state: {} }] } });
  await pasang(<SpecialOrderFulfillmentPanel order={OD} />);
  expect(q("od-ful-route-info-i1").textContent).toContain("Supplier (ikut pemenang sample)");
});
