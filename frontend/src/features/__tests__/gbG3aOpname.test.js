// G3-A — opname yang terhenti di tengah: barang yang stoknya sudah disesuaikan tidak punya isian lagi, dan finalisasi per roll
// diulang dari keadaan terbaru (roll temuan yang sudah dibuat tidak dikirim lagi).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import CycleCount from "../inventory/CycleCount";
import RollCountPanel from "../inventory/RollCountPanel";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../components/ProductSelect", () => ({ onSelect, triggerTestId }) => <button data-testid={triggerTestId} onClick={() => onSelect({ id: "p1" })} />);
jest.mock("../../components/BinSelect", () => () => null);
jest.mock("../../components/KNSelect", () => {
  const M = ({ onValueChange, "data-testid": tid }) => <button data-testid={tid} onClick={() => onValueChange("ent_ksc")} />;
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../rfid/CetakUlangDialog", () => ({ CetakUlangButton: () => null }));
jest.mock("../../components/ExportMenu", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let host;
let root;
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);   // rincian opname = jendela di <body> (G7-L3)
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
let jawab;
beforeEach(() => {
  Element.prototype.scrollIntoView = jest.fn();   // jsdom tidak punya; kotak galat baku menggulung dirinya ke layar
  localStorage.setItem("kn_user", JSON.stringify({ permissions: { inventory: ["*"] } }));
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab[url] ?? [], headers: {} }));
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); localStorage.clear(); });

test("sesi yang dibuka kembali: hanya barang yang belum disesuaikan yang bisa dihitung", async () => {
  const item = (id, x) => ({ id, product_name: id, sku: id, expected_qty: 50, actual_qty: null, status: "pending", ...x });
  const sesi = { id: "cc1", status: "open", warehouse_id: "w1", items: [
    item("i1", { actual_qty: 45, status: "counted", adjustment: { status: "applied", requested: -5, applied: -5 } }), item("i2", {})] };
  jawab = { "/api/cycle-count/sessions": [sesi], "/api/cycle-count/sessions/cc1": sesi };
  await pasang(<CycleCount token="t" warehouses={[]} userRole="manager" focusSessionId="cc1" />);
  expect(q("cc-item-i1").textContent).toContain("45");
  expect(q("cc-actual-qty-i1")).toBeNull();
  expect(q("cc-actual-qty-i2")).not.toBeNull();
});

test("finalisasi per roll yang gagal di tengah diulang dengan sisanya saja", async () => {
  const baris = (id, x) => ({ id, code: id, kinds: ["unknown"], measured_qty: 5, ...x });
  const rec = (...lines) => ({ enabled: true, node_label: "Rak A", expected_rolls: 0, scanned_rolls: 2, duplicates: 0, counts: {}, labels: {}, missing: [], lines });
  const url = "/api/cycle-count/sessions/cc2/roll-reconcile";
  jawab = { [url]: rec(baris("s1"), baris("s2")) };
  await pasang(<RollCountPanel session={{ id: "cc2", status: "open", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
  for (const id of ["s1", "s2"]) { await klik(`unknown-roll-product-${id}`); await klik(`unknown-roll-owner-${id}`); }
  mockPost.mockImplementationOnce(() => {
    jawab[url] = rec(baris("s1", { adjustment: { status: "applied" } }), baris("s2"));
    return Promise.reject({ response: { status: 409, data: { detail: "Penutupan opname terhenti di tengah." } } });
  });
  mockPost.mockResolvedValue({ data: {} });
  await klik("roll-finalize-button");
  expect(q("roll-count-error").textContent).toContain("terhenti di tengah");
  await klik("roll-finalize-button");
  expect(mockPost.mock.calls.map(([, b]) => b.new_rolls.map((x) => x.scan_id))).toEqual([["s1", "s2"], ["s2"]]);
});
