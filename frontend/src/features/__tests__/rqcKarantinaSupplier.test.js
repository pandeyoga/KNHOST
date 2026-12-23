// RQC-FIX Minor 3 — panel karantina retur: "Teruskan ke Supplier" (buat retur beli dari retur jual) tidak ditawarkan untuk
// retur qc2 (barang ke pemasok lewat nasib QC → Klaim Pemasok; server menolak 409 `ALUR_QC2_JALUR_LAIN`). Retur lama tetap.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ReturnQuarantinePanel from "../sales/ReturnQuarantinePanel";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../hooks/useDomainEnums", () => ({
  __esModule: true,
  default: () => ({ options: () => [{ value: "A", label: "A" }], labelOf: (k, v) => v || "—", fieldRules: () => ({ required: [] }),
    fieldLabels: {}, loading: false }),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset();
});

const ROLL = { id: "q1", roll_no: "RL-1", status: "quarantine", grade: "A", product_name: "Kain", length_remaining: 100,
  unit: "yard", owner_entity_id: "ent_ksc", warehouse_id: "w1" };

test("Teruskan ke Supplier: retur lama tampil, retur qc2 tidak", async () => {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/quarantine") ? [ROLL] : [] }));
  await mount(<ReturnQuarantinePanel ret={{ id: "sr1", status: "credit_settled" }} canApprove onReleased={() => {}} />);
  expect(q("create-supplier-return-btn")).not.toBeNull();
  await act(async () => { document.body.innerHTML = ""; });
  await mount(<ReturnQuarantinePanel ret={{ id: "sr2", flow: "qc2", status: "credit_settled" }} canApprove onReleased={() => {}} />);
  expect(q("quarantine-panel")).not.toBeNull();
  expect(q("create-supplier-return-btn")).toBeNull();
});
