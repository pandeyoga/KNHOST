// G1-E (keputusan E8.10, O1-6) — sales hanya melihat pesanannya sendiri, jadi layar harus mengatakan apa yang tidak
// tampil: form Terima pembayaran menyebut JUMLAH tagihan toko yang masih dipegang sales sebelumnya (dari header server
// `X-Held-By-Others`), dan papan antrean Beranda Sales memberi label cakupan yang benar per papan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../finance/payments/paymentApi", () => ({
  assessVariance: () => Promise.resolve({ direction: "none", needs_decision: false }),
  directionMeta: () => ({ label: "", bg: "", fg: "" }), varianceMeta: () => Promise.resolve({ reasons: [] }),
}));

/* eslint-disable import/first */
import ReceivePaymentModal from "../finance/payments/ReceivePaymentModal";
import SalesHome from "../home/SalesHome";
import MobileSalesHome from "../sales/mobile/MobileSalesHome";
import { boardTitle } from "../../config/waitingBoards";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
if (!window.matchMedia) window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });

const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const SO = { order_id: "so1", number: "KSC/SO-0082", outstanding: 100000 };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(
      <AppNavProvider role="sales">
        <EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch={false}>{el}<ConfirmHost /></EntityScopeProvider>
      </AppNavProvider>);
  });
  for (let i = 0; i < 8; i += 1) await act(async () => {});
}
function rute(peta) {
  mockGet.mockImplementation((url) => {
    const kunci = Object.keys(peta).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    return Promise.resolve(kunci ? peta[kunci] : { data: [] });
  });
}
const form = (rows, headers) => rute({
  "/ar-receipts/open-orders": { data: rows, headers }, "/ar-receipts/deposit": { data: {} },
  "/settings/effective": { data: {} }, "/cash-holdings/me/summary": { data: {} },
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockGet.mockReset();
  document.body.innerHTML = "";
});

test("form Terima pembayaran menyebut jumlah tagihan yang masih dipegang sales sebelumnya", async () => {
  form([], { "x-held-by-others": "2" });
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko Oper" onClose={() => {}} onDone={() => {}} />);
  expect(q("ar-receipt-held-by-others").textContent).toContain("2 tagihan");
  expect(q("ar-receipt-held-by-others").textContent).toContain("sales sebelumnya");
  expect(q("ar-receipt-held-by-others").textContent).toContain("Tertua dulu");
  expect(q("ar-receipt-no-orders").textContent).toBe("Tidak ada tagihan terbuka atas nama Anda.");
});

test("tanpa tagihan sales lain (atau server lama tanpa header) keterangannya tidak ada", async () => {
  for (const headers of [{ "x-held-by-others": "0" }, undefined]) {
    form([SO], headers);
    // eslint-disable-next-line no-await-in-loop
    await mount(<ReceivePaymentModal customerId="c1" customerName="Toko" onClose={() => {}} onDone={() => {}} />);
    expect(q("ar-receipt-held-by-others")).toBeNull();
    expect(q("ar-receipt-order-so1")).not.toBeNull();
    document.body.innerHTML = "";
  }
});

test("label cakupan papan: PO Custom = pelanggan Anda, papan lain = milik Anda, tanpa saringan = judul biasa", () => {
  const look = { title: "Papan" };
  expect(boardTitle({ key: "special_order", owner_scoped: true }, look)).toBe("Papan · pelanggan Anda");
  expect(boardTitle({ key: "sales_order", owner_scoped: true }, look)).toBe("Papan · milik Anda");
  expect(boardTitle({ key: "price", owner_scoped: true }, look)).toBe("Papan · milik Anda");
  expect(boardTitle({ key: "price", owner_scoped: false }, look)).toBe("Papan");
});

test("Beranda Sales di komputer dan HP memakai label yang sama", async () => {
  const papan = ["special_order", "sales_order"].map((key) => ({ key, view: "orders", count: 1, owner_scoped: true,
    rows: [{ id: `d_${key}`, number: key, title: "Toko" }] }));
  rute({ "/home/sales": { data: { commission: {}, target: {}, kpi: {}, history: [], customers: [], collections: [], recent_orders: [], waiting_boards: papan } } });
  await mount(<SalesHome token="t" user={{ role: "sales" }} onNavigate={() => {}} />);
  expect(q("sales-home-board-sales_order").textContent).toContain("milik Anda");
  expect(q("sales-home-board-special_order").textContent).toContain("pelanggan Anda");
  document.body.innerHTML = "";
  await mount(<MobileSalesHome user={{ role: "sales", id: "u1", name: "S" }} onOpenSub={() => {}} onOpenTab={() => {}} />);
  expect(q("m-home-board-sales_order").textContent).toContain("milik Anda");
  expect(q("m-home-board-special_order").textContent).toContain("pelanggan Anda");
});
