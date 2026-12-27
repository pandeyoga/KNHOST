// PP-07 — satu form Buat PO: harga per satuan yang dipilih, permintaan yang sudah ada disebut, dan kartu Tanya KN memakai form yang sama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import EntityScopeContext from "../../context/EntityScopeContext";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: ({ options = [], value, onValueChange, "data-testid": id }) => (
  <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}><option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>) }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: ({ onChange, testId }) => <button type="button" data-testid={testId} onClick={() => onChange("situs1")} /> }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true,
  default: ({ onSelect }) => <button type="button" data-testid="pilih-barang" onClick={() => onSelect({ id: "p1", sku: "K-1", name: "Kain", base_unit: "yard", grade: "A", price: 95000, harga_pokok: 40000 })} /> }));
jest.mock("../../hooks/useUomConversions", () => ({ __esModule: true, default: () => ({ unitOptions: () => [{ value: "meter", label: "meter" }, { value: "yard", label: "yard" }], perDocFactorUnits: [], convert: () => null }) }));
const mockFetch = jest.fn(); const mockConfirm = jest.fn();
jest.mock("../tanya/tanyaApi", () => ({ __esModule: true, fetchAction: (...a) => mockFetch(...a), confirmAction: (...a) => mockConfirm(...a), dismissAction: jest.fn() }));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: jest.fn() }));

import BuatPOModal from "../admin/po/BuatPOModal";
import { dariPermintaan, kirimanPO } from "../admin/po/isiPO";
import { TanyaActionCard } from "../tanya/TanyaActionCard";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
let akar = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const r = createRoot(host); akar.push(r);
  await act(async () => { r.render(el); }); await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, v) => {
  const el = q(id); const K = el.tagName === "SELECT" ? window.HTMLSelectElement : window.HTMLInputElement;
  await act(async () => { Object.getOwnPropertyDescriptor(K.prototype, "value").set.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await tunggu();
};
const HARGA = { yard: 54864, meter: 60000 };
let terbuka = [];
const harga = (per) => ({ price: HARGA[per], unit: per, source: "last_po", source_label: "PO terakhir", source_ref: "KSC/PO-1", source_price: 60000, source_unit: "meter", open_requests: terbuka, discount_percent: 0 });
const PR = { id: "pr1", number: "PR-1", ship_to_site_id: "situs1", needed_by_date: "2027-03-01", preferred_supplier_id: "s1", preferred_supplier_name: "Pemasok",
  items: [{ line_no: 1, product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 100, realized_qty: 40, unit: "yard", est_price: 95000 }, { line_no: 2, product_id: "p2", quantity: 5, unit: "yard", fulfillment_mode: "makloon" }] };

beforeEach(() => {
  terbuka = [];
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((u, c) => Promise.resolve({ data: u.endsWith("/suppliers") ? [{ id: "s1", code: "S1", name: "Pemasok" }]
    : u.endsWith("/resolve-sourcing") ? harga(c.params.unit || "yard") : u.endsWith("/purchase-requisitions/pr1") ? PR : u.endsWith("/payment-terms") ? [] : {} }));
  mockApi.post.mockResolvedValue({ data: { id: "po1", po_number: "PO-1", po: { po_number: "PO-1" } } });
});
afterEach(async () => { for (const r of akar) await act(async () => { r.unmount(); }); akar = []; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("harga mengikuti satuan yang dipilih, dan asalnya disebut; harga jual barangnya tidak pernah masuk", async () => {
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} />);
  await isi("supplier-master-select", "s1");
  await klik("pilih-barang");
  expect(q("item-price-input").value.replace(/\D/g, "")).toBe("54864");
  expect(q("po-price-hint").textContent).toMatch(/KSC\/PO-1.*per yard, dihitung dari .*60\.000 per meter/);
  await isi("item-unit-select", "meter");
  expect(q("item-price-input").value.replace(/\D/g, "")).toBe("60000");
  await isi("item-qty-input", "10");
  await klik("add-item-button");
  await klik("po-ship-to-site");
  await klik("submit-po-button");
  const [alamat, badan, opsi] = mockApi.post.mock.calls[0];
  expect(alamat).toBe("/api/purchase-orders");
  expect(badan).toMatchObject({ supplier_id: "s1", ship_to_site_id: "situs1", items: [{ product_id: "p1", quantity: 10, unit: "meter", price: 60000 }] });
  expect(opsi.headers["Idempotency-Key"]).toBeTruthy();
});

test("barang yang sudah diminta disebut, dan satu tombol mengubah isinya menjadi permintaan itu", async () => {
  terbuka = [{ id: "pr1", number: "PR-1", line_no: 1, product_id: "p1", sku: "K-1", sisa: 60, unit: "yard" }];
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} />);
  await isi("supplier-master-select", "s1");
  await klik("pilih-barang");
  expect(q("po-open-requests").textContent).toContain("PR-1 K-1 60 yard");
  await klik("po-fulfil-requests");
  expect(q("po-item-pr-0").textContent).toContain("PR-1 sisa 60 yard");
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][0]).toBe("/api/purchase-requisitions/realize-many");
  expect(mockApi.post.mock.calls[0][1]).toMatchObject({ pr_refs: [{ pr_id: "pr1", line_nos: [1] }], items: [{ product_id: "p1", quantity: 60, unit: "yard", price: 54864 }] });
});

test("isi dari permintaan: sisanya saja, barang makloon tidak ikut, taksiran harganya tidak terbawa; harga tersamar dikirim nol", () => {
  const f = dariPermintaan([PR]);
  expect(f.items).toHaveLength(1);
  expect(f.items[0]).toMatchObject({ product_id: "p1", quantity: 60, price: 0 });
  expect(kirimanPO({ ...f, items: [{ ...f.items[0], price: "••••" }] }).items[0].price).toBe(0);
});

test("kartu Tanya KN: draf yang barangnya sudah diminta diperiksa di form, alasan yang diminta server diisi di form itu", async () => {
  const kartu = { id: "k1", type: "draft_po", status: "pending", title: "Draf", entity_id: "ent_ksc", payload: { pos: [{ supplier_id: "s1", supplier_name: "Pemasok", ship_to_site_id: "situs1", ship_to_site_name: "Lokasi A",
    open_requests: [{ id: "pr1", number: "PR-1", line_no: 1, product_id: "p1", sku: "K-1", sisa: 60, unit: "yard" }],
    items: [{ product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 10, unit: "yard", price: 54864, expected_grade: "A" }] }] } };
  mockFetch.mockResolvedValue(kartu);
  mockConfirm.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "PERMINTAAN_TERBUKA", po_ke: 0, message: "sudah diminta PR-1" } } } }).mockResolvedValue({ ...kartu, status: "confirmed", result: ["PO-9"] });
  await pasang(<EntityScopeContext.Provider value={{ selectedEntity: "ent_ksc", entities: [], canWrite: true }}><TanyaActionCard proposalId="k1" /></EntityScopeContext.Provider>);
  expect(q("tanya-action-confirm").disabled).toBe(true);
  expect(q("tanya-action-diminta-0").textContent).toContain("PR-1 60 yard");
  await klik("tanya-action-form-0");
  await klik("submit-po-button");
  expect(q("po-separate-reason").textContent).toContain("sudah diminta PR-1");
  await isi("po-separate-reason-isi", "contoh toko");
  await klik("submit-po-button");
  expect(mockConfirm.mock.calls[1][1].pos[0]).toMatchObject({ separate_reason: "contoh toko", ship_to_site_id: "situs1", items: [{ product_id: "p1", quantity: 10, price: 54864 }] });
  expect(q("tanya-action-status").textContent).toContain("PO-9");
});

test("kartu Tanya KN berisi beberapa PO: PO yang butuh alasan membuka formnya sendiri, lalu semuanya disetujui bersama", async () => {
  const po = (n) => ({ supplier_id: "s1", supplier_name: `Pemasok ${n}`, ship_to_site_id: "situs1", ship_to_site_name: "Lokasi A", open_requests: [],
    items: [{ product_id: `p${n}`, sku: `K-${n}`, product_name: `Kain ${n}`, quantity: 10, unit: "yard", price: 1000, expected_grade: "A" }] });
  const kartu = { id: "k2", type: "draft_po", status: "pending", title: "Draf", entity_id: "ent_ksc", payload: { pos: [po(1), po(2)] } };
  mockFetch.mockResolvedValue(kartu);
  mockConfirm.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "BUKAN_PEMENANG", po_ke: 1, message: "Pemasok 2 bukan pemenang sample" } } } })
    .mockResolvedValue({ ...kartu, status: "confirmed", result: ["PO-1", "PO-2"] });
  await pasang(<EntityScopeContext.Provider value={{ selectedEntity: "ent_ksc", entities: [], canWrite: true }}><TanyaActionCard proposalId="k2" /></EntityScopeContext.Provider>);
  await klik("tanya-action-confirm");
  expect(q("po-create-modal").textContent).toContain("Periksa draf PO Pemasok 2");
  expect(q("po-supplier-reason").textContent).toContain("bukan pemenang sample");
  await isi("po-supplier-reason-isi", "pemenang kehabisan benang");
  await klik("submit-po-button");
  expect(q("po-create-modal")).toBeNull();
  expect(mockConfirm).toHaveBeenCalledTimes(1);          // belum disetujui: PO lainnya masih bisa diperiksa
  await klik("tanya-action-confirm");
  const pos = mockConfirm.mock.calls[1][1].pos;
  expect(pos[0]).toEqual({ items: [{ quantity: 10 }] });
  expect(pos[1]).toMatchObject({ supplier_reason: "pemenang kehabisan benang", items: [{ product_id: "p2", quantity: 10, price: 54864 }] });   // harganya dicari lagi saat formnya dibuka
});
