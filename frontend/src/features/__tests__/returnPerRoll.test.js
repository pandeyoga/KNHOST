// Permintaan pemilik 23 Okt — klaim retur PER ROLL (alasan, kondisi, checklist, foto) dan keputusan Terima/Tolak
// per roll oleh pemegang `sales_return.decide_rolls`. Form retur pelanggan kini `sales/__tests__/ajukanRetur.test.js` (G6-C).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ReturnRollsPanel from "../sales/ReturnRollsPanel";

jest.mock("../../services/apiClient", () => {
  const fn = { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() };
  return { __esModule: true, default: fn, API: "/api" };
});
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
const axios = require("../../services/apiClient").default;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const setValue = async (el, v) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  return { host, root };
}

const RET = { id: "sret_1", status: "pending_approval", attachments: [{ id: "a1", roll_id: "r2", filename: "potong.jpg" }] };
const ITEM = { product_id: "p1", product_name: "Kain A", sku: "SKU-A", unit: "yard", quantity_returned: 30, qty_rolls: 2,
  roll_ids: ["r1", "r2"], roll_qtys: { r1: 10, r2: 20 }, roll_nos: { r1: "RL-1", r2: "RL-2" },
  roll_details: { r1: { reason: "hangtag", condition: "ok", hangtag_missing: true },
                  r2: { reason: "dipotong", condition: "ok", cut_by_customer: true } } };

test("panel: pemegang decide_rolls menolak roll dengan alasan → POST roll-decisions; tanpa izin tak ada tombol", async () => {
  axios.post.mockResolvedValue({ data: {} });
  const onChanged = jest.fn();
  let m = await mount(<ReturnRollsPanel ret={RET} items={[ITEM]} fullView canDecide onChanged={onChanged} />);
  expect(q(m.host, "return-roll-r2").textContent).toContain("Sudah dipotong");
  expect(q(m.host, "return-roll-r2").querySelector("[data-url]").getAttribute("data-url")).toBe("/api/sales-returns/sret_1/attachments/a1/download");
  await act(async () => { q(m.host, "roll-reject-r2").click(); });
  await act(async () => { q(m.host, "roll-decisions-save").click(); });
  expect(q(m.host, "roll-decisions-error").textContent).toMatch(/alasan tolak/i);   // alasan wajib
  expect(axios.post).not.toHaveBeenCalled();
  await setValue(q(m.host, "roll-reject-reason-r2"), "Kain sudah dipotong");
  await act(async () => { q(m.host, "roll-accept-r1").click(); });
  await act(async () => { q(m.host, "roll-decisions-save").click(); });
  await flush();
  expect(axios.post).toHaveBeenCalledWith("/api/sales-returns/sret_1/roll-decisions", { decisions: [
    { roll_id: "r2", decision: "reject", reason: "Kain sudah dipotong" }, { roll_id: "r1", decision: "accept", reason: "" }] });
  expect(onChanged).toHaveBeenCalled();
  await act(async () => { m.root.unmount(); });
  m = await mount(<ReturnRollsPanel ret={RET} items={[{ ...ITEM, rejected_rolls: [{ roll_id: "r3", roll_no: "RL-3", qty: 5, unit: "yard", reason: "dipotong", by: "Admin" }] }]}
    fullView={false} canDecide={false} />);
  expect(q(m.host, "roll-reject-r2")).toBeNull();
  expect(q(m.host, "roll-decisions-save")).toBeNull();
  expect(q(m.host, "return-item-value-0")).toBeNull();
  expect(q(m.host, "return-roll-rejected-r3").textContent).toContain("Ditolak");
  await act(async () => { m.root.unmount(); });
});

// ─── Diteruskan ke retur supplier & antar-PT (23 Okt) ──────────────────────────────────────────────────────────
test("roll terpilih (supplier/antar-PT): isian per roll tanpa qty, alasan wajib, detail API tanpa berkas", async () => {
  const { PickedRollClaims, pickedClaimErrors, claimDetails } = require("../sales/ReturnRollClaims");
  const rolls = [{ roll_id: "r1", roll_no: "RL-1", lot: "L1", remaining: 10, unit: "kg" }];
  let claims = {};
  const onChange = (c) => { claims = c; };
  const { host, root } = await mount(<PickedRollClaims rolls={rolls} claims={claims} onChange={onChange} testId="pk" />);
  expect(q(host, "pk-roll-r1-qty")).toBeNull();                       // roll utuh — qty tidak diketik
  expect(q(host, "pk-roll-r1-cut").parentElement.textContent).toContain("Roll sudah dipotong");
  await setValue(q(host, "pk-roll-r1-reason"), "Belang");
  expect(claims.r1.reason).toBe("Belang");
  expect(pickedClaimErrors(rolls, {})).toEqual(["RL-1: isi alasan roll ini"]);
  expect(pickedClaimErrors(rolls, { r1: { reason: "Belang" } })).toEqual([]);
  expect(claimDetails({ r1: { qty: "10", files: [{}], reason: "Belang", condition: "damaged" } })).toEqual({ r1: { reason: "Belang", condition: "damaged" } });
  await act(async () => { root.unmount(); });
});

test("panel roll generik: URL keputusan & foto milik modul pemanggil; canReject=false (R-10) tanpa tombol Tolak", async () => {
  axios.post.mockResolvedValue({ data: {} });
  const ret = { id: "icr_1", status: "draft", attachments: [{ id: "a9", roll_id: "r1" }] };
  const item = { product_id: "p1", product_name: "Kain", unit: "yard", quantity_returned: 10, roll_ids: ["r1"],
    roll_qtys: { r1: 10 }, roll_nos: { r1: "RL-1" }, roll_details: { r1: { reason: "warna" } } };
  const { host, root } = await mount(<ReturnRollsPanel ret={ret} items={[item]} canDecide canReject={false}
    decideUrl="/api/interco/returns/icr_1/roll-decisions" valueLabel="Nilai retur antar-PT" fullView estimatedValue={100}
    attachmentHref={(a) => `/api/interco/returns/icr_1/attachments/${a.id}/download`} />);
  expect(q(host, "roll-reject-r1")).toBeNull();
  expect(q(host, "return-roll-r1").querySelector("[data-url]").getAttribute("data-url")).toBe("/api/interco/returns/icr_1/attachments/a9/download");
  expect(q(host, "return-estimated-value").textContent).toContain("Nilai retur antar-PT");
  await act(async () => { q(host, "roll-accept-r1").click(); });
  await act(async () => { q(host, "roll-decisions-save").click(); });
  await flush();
  expect(axios.post).toHaveBeenCalledWith("/api/interco/returns/icr_1/roll-decisions",
    { decisions: [{ roll_id: "r1", decision: "accept", reason: "" }] });
  await act(async () => { root.unmount(); });
});
