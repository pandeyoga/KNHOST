/** P1-A — ongkos perbaikan di mitra: tagihannya terlihat, fakturnya dicocokkan di alamat perbaikan, dan dokumen lama dibuatkan tagihan. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RepairBillSection from "../RepairBillSection";

const mockPost = jest.fn();
const mockMoney = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(async () => ({ data: {} })), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../utils/moneyRequest", () => ({ __esModule: true, ...jest.requireActual("../../../../utils/moneyRequest"), moneyPost: (...a) => mockMoney(...a) }));
jest.mock("@/services/confirmService", () => ({ __esModule: true, askConfirm: async () => true }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ro = { id: "ro1", number: "RPR-1", partner_name: "Pencelup", actual_cost: 50000, entity_id: "ent_ksc" };
const tagihan = { id: "vb1", bill_number: "SVC-1", status: "awaiting_invoice", step_seq: 1, net_amount: 50000, grand_total: 50000, supplier_name: "Pencelup" };
const boleh = { permissions: { vendor_bill: ["create", "approve"] } };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await act(async () => {}); };
const isi = async (el, v) => { await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const run = jest.fn((fn) => fn());
let root;
async function pasang(isiRo, currentUser = boleh) {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<RepairBillSection ro={{ ...ro, ...isiRo }} currentUser={currentUser} busy={false} run={run} />); });
}
beforeEach(() => { mockPost.mockResolvedValue({ data: {} }); mockMoney.mockResolvedValue({ data: {} }); run.mockImplementation((fn) => fn()); });
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; jest.clearAllMocks(); });

test("menunggu faktur: dicocokkan ke alamat perbaikannya, lalu rinciannya dimuat ulang", async () => {
  await pasang({ service_bill: tagihan });
  expect(q("repair-bill").textContent).toContain("Menunggu faktur");
  await klik(q("repair-bill-match"));
  await isi(q("mko-invoice-no"), "INV-9");
  await klik(q("mko-invoice-confirm"));
  expect(mockMoney.mock.calls[0][0]).toBe("/api/repair-orders/ro1/service-invoice");
  expect(mockMoney.mock.calls[0][1]).toMatchObject({ supplier_invoice_no: "INV-9", net_amount: 50000, bill_id: "vb1" });
  expect(run).toHaveBeenCalled();
});

test("selisih yang diajukan diputus di alamat perbaikannya", async () => {
  await pasang({ service_bill: { ...tagihan, invoice_variance_request: { id: "p1", status: "menunggu", amount: 9000, net_amount: 59000 } } });
  expect(q("repair-bill-match")).toBeNull();
  await klik(q("mko-selisih-setujui-vb1"));
  await klik(q("mko-selisih-ya-vb1"));
  expect(mockMoney.mock.calls[0][0]).toBe("/api/repair-orders/ro1/service-invoice/approve");
});

test("dokumen lama: tombol Buat tagihan", async () => {
  await pasang({ perlu_tagihan: true });
  await klik(q("repair-bill-create"));
  expect(mockPost).toHaveBeenCalledWith("/api/repair-orders/ro1/service-bill");
});

test("tanpa izin tagihan: hanya melihat; tanpa tagihan: tidak tampil", async () => {
  await pasang({ service_bill: tagihan }, { permissions: { repair_order: ["view"] } });
  expect(q("repair-bill")).not.toBeNull();
  expect(q("repair-bill-match")).toBeNull();
  await act(async () => root.unmount()); document.body.innerHTML = "";
  await pasang({});
  expect(q("repair-bill")).toBeNull();
});
