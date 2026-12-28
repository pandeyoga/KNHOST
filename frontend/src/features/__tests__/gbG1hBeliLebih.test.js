// G1-H putaran 4 — membeli lebih dari kebutuhan pesanan khusus: isian alasannya muncul sesudah server memintanya, di setiap pintu.
// Panel pemenuhan: semua PR barangnya, alasan jalur di samping tombol, dan barang pengganti yang ditolak QC.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ options = [], value, onValueChange, "data-testid": id }) => (
    <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
}));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: ({ onChange, testId }) => <button type="button" data-testid={testId} onClick={() => onChange("site1")} /> }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true,
  default: ({ onSelect }) => <button type="button" data-testid="pilih-barang" onClick={() => onSelect({ id: "p1", sku: "K-1", name: "Kain", base_unit: "yard" })} /> }));

import DetailPanel from "../purchasing/PurchaseRequisitionDetailPanel";
import PrCreateModal from "../purchasing/PrCreateModal";
import { MergeModal } from "../purchasing/PrMergePanel";
import SpecialOrderFulfillmentPanel from "../sales/SpecialOrderFulfillmentPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, nilai) => {
  const el = q(id);
  const kelas = el.tagName === "SELECT" ? window.HTMLSelectElement : window.HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(kelas.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
const PESAN = "OD-1 · Kain: kebutuhannya 100 yard dan 100 yard sudah dibeli. Dengan 100 yard ini pembeliannya lebih 100 yard.";
const LEBIH = { response: { status: 409, data: { detail: { code: "LEBIH_KEBUTUHAN", message: PESAN } } } };
const terkirim = (jalur) => mockApi.post.mock.calls.filter((c) => c[0].endsWith(jalur)).map((c) => c[1].over_reason);
const pr = (lain = {}) => ({
  id: "pr1", number: "PR-1", status: "approved", source: "manual", special_order_ids: ["o1"], warehouse_id: "w1", total_est_amount: 100,
  items: [{ line_no: 1, product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 100, unit: "yard", fulfillment_mode: "purchase" }], ...lain,
});
const PEMASOK = [{ id: "s1", name: "Pemenang" }];
// PP-07 — harga dicari server per satuan permintaannya; form Buat PO yang sama dipakai semua pintu.
const jawabPembelian = (u) => (u.endsWith("/suppliers") ? PEMASOK
  : u.endsWith("/resolve-sourcing") ? { price: 9000, unit: "yard", source: "contract", source_label: "kontrak harga", contract_number: "SCT-1", open_requests: [] }
    : u.endsWith("/payment-terms") ? [] : {
      lines: [{ line_no: 1, product_id: "p1", product_name: "Kain", quantity: 100, unit: "yard", fulfillment_mode: "purchase", remaining_qty: 100, realizations: [] }], summary: {}, order_qty: { p1: 100 } });

beforeEach(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((u) => Promise.resolve({ data: jawabPembelian(u) }));
  mockApi.post.mockRejectedValueOnce(LEBIH).mockResolvedValue({ data: { id: "pr9", number: "PR-9", po: { po_number: "PO-9" }, prs: [], warnings: [] } });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = ""; jest.resetAllMocks();
});

const mintaAlasan = async (tombol, isian, jalur) => {
  expect(q(isian)).toBeNull();                       // belum diminta server: tidak ditanya
  await klik(tombol);
  expect(q(isian).textContent).toContain(PESAN);
  await isi(`${isian}-isi`, " cadangan potongan cacat ");
  await klik(tombol);
  expect(terkirim(jalur)).toEqual(["", "cadangan potongan cacat"]);
};

test("PR baru: alasan membeli lebih diminta sesudah server menghitungnya", async () => {
  const jadi = jest.fn();
  await mount(<PrCreateModal warehouses={[]} suppliers={PEMASOK} selectedEntity="ent_ksc" onCancel={() => {}} onCreated={jadi} />);
  await klik("pilih-barang");
  await klik("pr-add-line");
  await klik("pr-site");
  await mintaAlasan("pr-submit", "pr-over-reason", "/purchase-requisitions");
  expect(jadi).toHaveBeenCalled();
});

test("PO dari permintaan dan gabung permintaan: satu form, isian alasan yang sama", async () => {
  await mount(<DetailPanel pr={pr()} suppliers={PEMASOK} warehouses={[]} onBack={() => {}} onChanged={() => {}} reload={() => {}} />);
  expect(q("pr-action-convert")).toBeNull();   // PP-07 (A19) — "Jadikan PO sekaligus" ditutup; satu tombol di panel Pemenuhan
  await klik("pr-realize-po-open");
  await isi("supplier-master-select", "s1");
  await klik("po-ship-to-site");
  await mintaAlasan("submit-po-button", "po-over-reason", "/realize-many");
  const kiriman = mockApi.post.mock.calls.at(-1)[1];
  expect(kiriman).toMatchObject({ pr_refs: [{ pr_id: "pr1", line_nos: [1] }], supplier_id: "s1", ship_to_site_id: "site1", items: [{ product_id: "p1", quantity: 100, unit: "yard", price: 9000 }] });
  mockApi.post.mockReset();
  mockApi.post.mockRejectedValueOnce(LEBIH).mockResolvedValue({ data: { po: { po_number: "PO-9" }, prs: [], warnings: [] } });
  await mount(<MergeModal prs={[pr(), pr({ id: "pr2", number: "PR-2" })]} suppliers={PEMASOK} onClose={() => {}} onDone={() => {}} />);
  await isi("supplier-master-select", "s1");
  await klik("po-ship-to-site");
  await mintaAlasan("submit-po-button", "po-over-reason", "/realize-many");
  expect(mockApi.post.mock.calls.at(-1)[1]).toMatchObject({ pr_refs: [{ pr_id: "pr1", line_nos: [1] }, { pr_id: "pr2", line_nos: [1] }], items: [{ product_id: "p1", quantity: 200 }] });
});

test("penolakan lain tidak membuka isian alasan, dan catatannya terbaca di rincian PR", async () => {
  mockApi.post.mockReset();
  mockApi.post.mockRejectedValue({ response: { status: 409, data: { detail: "PR sedang diproses." } } });
  await mount(<DetailPanel pr={pr({ split_from: { id: "pr0", number: "PR-0" }, over_need: [{ product_id: "p1", lebih: 40, unit: "yard", reason: "cadangan" }] })} canApprove
    suppliers={PEMASOK} warehouses={[]} onBack={() => {}} onChanged={() => {}} reload={() => {}} />);
  expect(q("pr-over-need-0").textContent).toContain("40 yard di atas kebutuhan pesanan khusus. Alasan: cadangan");
  expect(q("pr-split-from").textContent).toContain("PR-0");
  await klik("pr-realize-po-open");
  await isi("supplier-master-select", "s1");
  await klik("po-ship-to-site");
  await klik("submit-po-button");
  expect(q("po-over-reason")).toBeNull();
  expect(document.body.textContent).toContain("PR sedang diproses.");
});

const barang = (lain) => ({ key: "i1", line_no: 1, description: "Kawung", quantity: 100, unit: "yard", quantity_base: 100, base_unit: "yard", route: "purchase", effective_route: "purchase",
  source_mode: "supplier", blockers: [], warnings: [], history_docs: [], active_docs: [], docs: [], prs: [], state: {}, status: "ready", ...lain });
async function panel(butir) {
  mockApi.post.mockReset();
  mockApi.get.mockResolvedValue({ data: { items: [butir], can: { realize: true, release: true, create_pr: true, cancel: true, choose_route: true } } });
  mockApi.post.mockResolvedValue({ data: { fulfillment: { items: [butir], can: {} } } });
  await mount(<SpecialOrderFulfillmentPanel order={{ id: "o1", status: "in_production", pricing: { locked: true } }} />);
}

test("panel: ditolak QC tampil Butuh pengganti dan tombolnya membeli penggantinya", async () => {
  await panel(barang({ status: "replacement", pengganti: 100, sisa_beli: 100, belum_diminta: 100, can_create_pr: true, docs: [{ id: "po1", type: "po", number: "PO-1", quantity: 100, unit: "yard" }],
    active_docs: [{ id: "po1", type: "po", number: "PO-1" }], warnings: ["100 yard ditolak QC (PO-1) dan belum ada barang penggantinya."] }));
  expect(q("od-ful-status-i1").textContent).toBe("Butuh pengganti");
  expect(q("od-ful-realize-i1").textContent.trim()).toBe("Beli pengganti 100 yard");
  await klik("od-ful-cancel-open-i1");
  expect(q("od-ful-cancel-info-i1").textContent).toContain("Barang lain di PO atau PR yang sama tetap berjalan");
});

test("panel: semua PR barangnya terlihat, dan tombolnya menyebut sisa yang belum diminta", async () => {
  await panel(barang({ prs: [{ id: "a", number: "PR-1", status: "converted", jumlah: 60 }, { id: "b", number: "PR-2", status: "approved", jumlah: 20, barang_lain: 1 }], belum_diminta: 20, can_create_pr: true }));
  expect(q("od-ful-pr-i1").textContent).toMatch(/PR-1.*60 yard.*PR-2.*20 yard · bersama 1 barang lain/);
  expect(q("od-ful-create-pr-i1").textContent.trim()).toBe("Buat PR 20 yard");
});

test("panel: jalur makloon yang butuh alasan diisi di samping tombolnya dan ikut terkirim", async () => {
  await panel(barang({ route: "makloon", effective_route: "makloon", butuh_alasan_jalur: "Rute utama Kawung adalah beli. Tulis alasan memilih jalur makloon.", belum_diminta: 100, can_create_pr: true }));
  expect(q("od-ful-realize-i1").disabled).toBe(true);
  expect(q("od-ful-create-pr-i1").disabled).toBe(true);
  await isi("od-ful-route-need-i1", " pemasoknya kosong ");
  await klik("od-ful-create-pr-i1");
  expect(mockApi.post).toHaveBeenCalledWith("/api/special-orders/o1/create-pr", { item_key: "i1", submit_now: true, route_reason: "pemasoknya kosong" });
  await klik("od-ful-realize-i1");
  expect(mockApi.post).toHaveBeenCalledWith("/api/special-orders/o1/fulfillment/i1/realize", { route_reason: "pemasoknya kosong" });
});
