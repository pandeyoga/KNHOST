// G1-G — tombol "Kirim ke Supplier" pada retur beli menanyakan cara kirim, kurir, nomor resi, dan tanggal; isinya sampai
// ke server dan tampil lagi di rincian serta pratinjau. Dulu tombol itu mengirim isian kosong.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import PurchaseReturns from "../purchasing/PurchaseReturns";
import PurchaseReturnPreview from "../documents/preview/bodies/PurchaseReturnPreview";
import { todayWib } from "../../utils/formatters";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../components/KNDatePicker", () => ({ value, onChange, max, "data-testid": tid }) => (
  <input data-testid={tid} data-max={max} value={value} onChange={(e) => onChange(e.target.value)} />
));
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../purchasing/RollPickerModal", () => () => null);
jest.mock("../purchasing/ReturnBookValue", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../sales/ReturnChainPanel", () => () => null);
jest.mock("../sales/ReturnRollsPanel", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const RET = { id: "pret_1", number: "PRET-00013", supplier_id: "sup_1", supplier_name: "CV Grey Mandiri", status: "approved",
  supplier_flow: true, supplier_status: "requested_supplier", entity_id: "ent_ksc", total_amount: 1000,
  created_at: "2026-12-10T03:00:00+00:00",
  items: [{ product_id: "p", product_name: "Katun", quantity: 5, unit: "yard", rolls: [{ roll_id: "r1", roll_no: "RL-1" }] }] };
const ENTS = [{ id: "ent_ksc", legal_name: "PT Kain Suka Cita", short_name: "Sukacita" }];
const USER = { name: "Admin", permissions: { purchase_return: ["view", "create", "approve"] } };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENTS}>{el}</EntityScopeProvider>); });
  await flush();
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
async function isi(id, v) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(2);
}
async function bukaPopup() {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/purchase-returns")
    ? { items: [RET], total: 1, has_more: false } : [] }));
  await mount(<PurchaseReturns currentUser={USER} user={USER} selectedEntity="ent_ksc" />);
  await click(q("purchase-return-row-pret_1") || [...document.body.querySelectorAll("tr")].find((t) => t.textContent.includes("PRET-00013")));
  await click(q("rma-ship-btn"));
}

afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockGet.mockReset(); mockPost.mockReset();
  document.body.innerHTML = "";
});

test("tombol Kirim membuka pop-up; ekspedisi wajib bernama; isian sampai ke server lalu tampil di rincian", async () => {
  await bukaPopup();
  expect(mockPost).not.toHaveBeenCalled();               // belum ada yang dicatat sebelum diisi
  expect(q("ship-supplier-modal")).not.toBeNull();
  expect(q("ship-supplier-date").value).toBe(todayWib());
  expect(q("ship-supplier-date").dataset.max).toBe(todayWib());
  expect(q("ship-supplier-submit").disabled).toBe(true);
  await isi("ship-supplier-carrier", " Indah Cargo ");
  await isi("ship-supplier-tracking", "IC-998877");
  await isi("ship-supplier-notes", "Titip kernet");
  const jadi = { ...RET, supplier_status: "shipped_supplier", shipped_at: "2026-12-12T03:00:00+00:00", shipped_by: "Admin",
    ship_method: "expedition", carrier: "Indah Cargo", tracking_no: "IC-998877", ship_date: "2026-12-12", ship_notes: "Titip kernet" };
  mockPost.mockResolvedValue({ data: jadi });
  await click(q("ship-supplier-submit"));
  expect(mockPost).toHaveBeenCalledTimes(1);
  expect(mockPost.mock.calls[0]).toEqual(["/api/purchase-returns/pret_1/ship-to-supplier", {
    ship_method: "expedition", carrier: "Indah Cargo", tracking_no: "IC-998877", ship_date: todayWib(), notes: "Titip kernet" }]);
  expect(q("ship-supplier-modal")).toBeNull();
  const kirim = q("return-shipping").textContent;
  for (const t of ["Ekspedisi", "Indah Cargo", "IC-998877", "12 Des 2026", "Titip kernet"]) expect(kirim).toContain(t);
});

test("diambil pemasok: nomor resi tidak ditanya dan tidak dikirim", async () => {
  await bukaPopup();
  await isi("ship-supplier-carrier", "Indah Cargo");
  await isi("ship-supplier-tracking", "SISA-LAMA");
  await isi("ship-supplier-method", "supplier_pickup");
  expect(q("ship-supplier-tracking")).toBeNull();
  await isi("ship-supplier-carrier", "");
  expect(q("ship-supplier-submit").disabled).toBe(false);
  mockPost.mockResolvedValue({ data: { ...RET, supplier_status: "shipped_supplier" } });
  await click(q("ship-supplier-submit"));
  expect(mockPost.mock.calls[0][1]).toMatchObject({ ship_method: "supplier_pickup", carrier: "", tracking_no: "" });
});

test("galat server tampil di dalam pop-up dan isian tidak hilang", async () => {
  await bukaPopup();
  await isi("ship-supplier-carrier", "Indah Cargo");
  mockPost.mockRejectedValue({ response: { status: 400, data: { detail: "Tanggal kirim tidak boleh sesudah hari ini." } } });
  await click(q("ship-supplier-submit"));
  expect(q("ship-supplier-modal").textContent).toContain("Tanggal kirim tidak boleh sesudah hari ini.");
  expect(q("ship-supplier-carrier").value).toBe("Indah Cargo");
});

test("pratinjau dokumen memuat kiriman hanya sesudah barang dikirim", async () => {
  await mount(<PurchaseReturnPreview doc={RET} currentUser={USER} />);
  expect(document.body.textContent).not.toContain("Cara kirim");
  await mount(<PurchaseReturnPreview currentUser={USER} doc={{ ...RET, shipped_at: "2026-12-12T03:00:00+00:00",
    ship_method: "own_fleet", carrier: "Pak Ujang", ship_date: "2026-12-12" }} />);
  for (const t of ["Cara kirim", "Armada sendiri", "Pak Ujang", "12 Des 2026"]) expect(document.body.textContent).toContain(t);
});
