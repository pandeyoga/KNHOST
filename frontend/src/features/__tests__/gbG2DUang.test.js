// G2-D — nilai PO di Pusat Persetujuan sama dengan Persetujuan Pembelian (termasuk PPN); nominal tersamar tetap tersamar di
// saran beli dan jurnal antar-PT, dan penandanya tidak pernah dikirim balik sebagai angka.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { loadInbox } from "../approvals/approvalInboxData";
import ReorderSuggestions from "../purchasing/ReorderSuggestions";
import { JournalTable } from "../finance/interco/IntercoDetailParts";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: ({ onChange, testId }) => <button type="button" data-testid={testId} onClick={() => onChange("site1")} /> }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root;
async function pasang(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
}
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; host = null; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);

beforeEach(() => { mockGet.mockReset(); mockPost.mockReset(); });

test("PO ber-PPN di Pusat Persetujuan: total termasuk PPN dengan keterangannya; tanpa PPN tanpa keterangan", async () => {
  const PO = { status: "waiting_approval", items: [{}], required_approval_role: "manager" };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/purchase-orders") ? [
    { ...PO, id: "po_1", po_number: "KSC/PO-1", total_amount: 1000000, ppn_amount: 110000, grand_total: 1110000 },
    { ...PO, id: "po_2", po_number: "KSC/PO-2", total_amount: 500000 }] : [] }));
  const { items } = await loadInbox({ purchase_order: ["view", "approve"] });
  const po = Object.fromEntries(items.filter((i) => i.kind === "po").map((i) => [i.id, i]));
  expect(po.po_1).toMatchObject({ amount: 1110000, amountNote: "termasuk PPN" });
  expect(po.po_2).toMatchObject({ amount: 500000, amountNote: "" });
});

test("saran beli dengan harga tersamar: perkiraan tetap tersamar, permintaan dikirim tanpa penandanya", async () => {
  const baris = { product_id: "p1", product_name: "Katun", sku: "K-1", unit: "yard", suggested_qty: 10, est_price: "••••",
    available: 0, on_order: 0, on_request: 0, existing_prs: [], reorder_point: 5 };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("reorder-suggestions") ? { items: [baris] }
    : url.endsWith("/warehouses") ? [{ id: "wh1", name: "Gudang A" }] : [] }));
  mockPost.mockResolvedValue({ data: { number: "PR-1" } });
  await pasang(<ReorderSuggestions selectedEntity="ent_ksc" />);
  await act(async () => { q("reorder-check-p1").click(); });
  expect(host.textContent).toContain("Rp ••••");
  expect(host.textContent).not.toMatch(/NaN|Rp\s?0/);
  await act(async () => { q("reorder-create-pr").click(); });
  expect(mockPost).not.toHaveBeenCalled();   // PP-07 — lokasinya dipilih orangnya, bukan gudang pertama di daftar
  await act(async () => { q("reorder-site").click(); });
  await act(async () => { q("reorder-create-pr").click(); });
  expect(mockPost.mock.calls[0][1].items).toEqual([{ product_id: "p1", quantity: 10, unit: "yard", est_price: 0 }]);
});

test("jurnal antar-PT: baris tersamar menulis penanda, jumlahnya ikut tersamar; angka biasa tetap dijumlah", async () => {
  const baris = (d, c) => [{ account_code: "1-1", account_name: "Piutang", debit: d, credit: 0 }, { account_code: "2-1", account_name: "Hutang", debit: 0, credit: c }];
  await pasang(<><div id="a"><JournalTable lines={baris("••••", "••••")} /></div><div id="b"><JournalTable lines={baris(1500, 1500)} /></div></>);
  const a = host.querySelector("#a").textContent; const b = host.querySelector("#b").textContent;
  expect(a).not.toMatch(/NaN/);
  expect(a.match(/••••/g).length).toBe(4);
  expect(b.match(/1\.500/g).length).toBe(4);
});
