// G1-H (X1-07) — pesanan khusus yang baru sebagian terkirim: lencana "Dikirim sebagian" + sisa, di komputer dan HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { docStatus, odPhaseOf, StatusPill, tahapOptions } from "../SpecialOrderShared";
import SpecialOrders from "../SpecialOrders";
import SpecialOrderShippingPanel from "../SpecialOrderShippingPanel";
import { MobileSpecialOrderDetail } from "../mobile/MobileSalesFlows";
import { MobileSpecialOrders } from "../mobile/MobileSalesNative";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const OD = { id: "o1", number: "SORD-1", status: "ready", customer_name: "Toko", items: [], linked_mko_id: "m1",
  shipping_progress: { shipped_qty: 96, total_qty: 109.36, remaining_qty: 13.36, unit: "yard" },
  chain: { phase: "ready", phases: [["ready", "Siap"], ["shipped", "Dikirim"]], review: {}, pricing: {}, outbound_tasks: [], shipments: [] } };
let root;
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });

test("komputer: lencana dan panel pengiriman menyebut kiriman sebagian beserta sisanya", async () => {
  await pasang(<><StatusPill status={OD.status} phase={odPhaseOf(OD)} /><SpecialOrderShippingPanel order={OD} currentUser={{}} /></>);
  expect(q("so-status-pill-ready").textContent).toContain("Dikirim sebagian");
  expect(q("od-shipping-partial").textContent).toContain("96 dari 109,36 yard");
  expect(q("od-shipping-partial").textContent).toContain("Sisa 13,36 yard belum dikirim");
});

test("sudah terkirim penuh atau belum dikirim: lencana biasa, tanpa baris sisa", async () => {
  const penuh = { ...OD, status: "shipped" }, belum = { ...OD, shipping_progress: undefined };
  await pasang(<><StatusPill status="shipped" phase={odPhaseOf(penuh)} /><StatusPill status="ready" phase={odPhaseOf(belum)} />
    <SpecialOrderShippingPanel order={belum} currentUser={{}} /></>);
  expect(q("so-status-pill-shipped").textContent.trim()).toBe("Dikirim");
  expect(q("so-status-pill-ready").textContent.trim()).toBe("Siap");
  expect(q("od-shipping-partial")).toBeNull();
  expect(docStatus("partially_shipped")).toBe("Dikirim sebagian");
});

test("HP: rincian pesanan khusus menyebut kiriman sebagian beserta sisanya", async () => {
  require("../../../services/apiClient").default.get.mockResolvedValue({ data: OD });
  await pasang(<MobileSpecialOrderDetail id="o1" onBack={() => {}} />);
  expect(q("m-od-status").textContent).toBe("Dikirim sebagian");
  expect(q("od-shipping-partial").textContent).toContain("Sisa 13,36 yard");
});

test("HP: harga final ditulis per satuan pesanan, bukan per satuan dasar barang", async () => {
  const satu = { locked: true, final_unit_price: 25000, price_per_unit: 27340, unit: "meter", total: 2734000 };
  require("../../../services/apiClient").default.get.mockResolvedValue({ data: { ...OD, chain: { ...OD.chain, pricing: satu } } });
  await pasang(<MobileSpecialOrderDetail id="o1" onBack={() => {}} />);
  expect(q("m-od-final-price").textContent).toMatch(/27\.340\/meter/);
  act(() => root.unmount());
  require("../../../services/apiClient").default.get.mockResolvedValue({ data: { ...OD, chain: { ...OD.chain, pricing: { ...satu, mode: "items", items: [{ line_no: 1, ...satu }] } } } });
  await pasang(<MobileSpecialOrderDetail id="o1" onBack={() => {}} />);
  expect(q("m-od-final-price").textContent).toMatch(/27\.340\/meter/);
});

test("saringan tahap menawarkan Dikirim sebagian dengan jumlah dari server, di komputer dan HP", async () => {
  const by_status = { ready: { count: 1 }, partially_shipped: { count: 3 }, cancelled: { count: 1 } };
  const label = tahapOptions(by_status).map((o) => o.label);
  expect(label).toEqual(expect.arrayContaining(["Semua tahap (5)", "Siap (1)", "Dikirim sebagian (3)", "Dikirim (0)"]));
  const axios = require("../../../services/apiClient").default;
  axios.get.mockResolvedValue({ data: { items: [OD], by_status } });
  localStorage.setItem("kn_token", "uji");
  await pasang(<SpecialOrders currentUser={{}} />);
  expect(q("special-order-status-filter").textContent).toContain("Semua tahap (5)");
  act(() => root.unmount());
  await pasang(<MobileSpecialOrders />);
  expect(q("m-special-tahap").textContent).toContain("Semua tahap (5)");
  expect(q("m-special-o1").textContent).toContain("Dikirim sebagian");
});

test("sisa ditutup: keterangan kurangnya tampil di daftar dan rincian, komputer dan HP", async () => {
  const tutup = { ...OD, status: "shipped", shipping_progress: undefined, closed_short: { qty: 13.36, unit: "yard", reason: "Cukup 96" } };
  const axios = require("../../../services/apiClient").default;
  axios.get.mockResolvedValue({ data: { items: [tutup], by_status: {} } });
  await pasang(<><SpecialOrders currentUser={{}} /><MobileSpecialOrders /><SpecialOrderShippingPanel order={tutup} currentUser={{}} /></>);
  // G6-A — kartu buatan sendiri di komputer diganti baris `ResponsiveTable` (keputusan: daftar memakai komponen baku).
  for (const id of ["special-order-closed-o1", "special-order-row-o1", "m-special-closed-o1", "od-shipping-closed"]) expect(q(id).textContent).toContain("Ditutup, kurang 13,36 yard");
  expect(q("od-shipping-partial")).toBeNull();
  axios.get.mockResolvedValue({ data: tutup });
  act(() => root.unmount());
  await pasang(<MobileSpecialOrderDetail id="o1" onBack={() => {}} />);
  expect(q("od-shipping-closed").textContent).toContain("Ditutup, kurang 13,36 yard");
});
