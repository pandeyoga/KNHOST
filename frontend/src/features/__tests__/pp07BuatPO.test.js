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
jest.mock("../../hooks/useUomConversions", () => ({ __esModule: true, default: () => ({ unitOptions: () => ["meter", "yard"].map((v) => ({ value: v, label: v })), perDocFactorUnits: [], convert: () => null }) }));
const mockFetch = jest.fn(); const mockConfirm = jest.fn();
jest.mock("../tanya/tanyaApi", () => ({ __esModule: true, fetchAction: (...a) => mockFetch(...a), confirmAction: (...a) => mockConfirm(...a), dismissAction: jest.fn() }));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: jest.fn() }));

import BuatPOModal from "../admin/po/BuatPOModal";
import { dariPermintaan, formKosong, gabungPermintaan, kirimanPO } from "../admin/po/isiPO";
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
let pajak = {};    // PPN bawaan per pemasok (`/purchase-orders/supplier-tax`)
let sumber = {};   // per pemasok: diskon dan dasar PPN sumber harganya
const harga = (per) => ({ price_includes_ppn: false, source_includes_ppn: false, ppn_default: false, price: HARGA[per], unit: per, source: "last_po", source_label: "PO terakhir", source_ref: "KSC/PO-1", source_price: 60000, source_unit: "meter", open_requests: terbuka, discount_percent: 0 });
const PR = { id: "pr1", number: "PR-1", ship_to_site_id: "situs1", needed_by_date: "2027-03-01", preferred_supplier_id: "s1", preferred_supplier_name: "Pemasok",
  items: [{ line_no: 1, product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 100, realized_qty: 40, unit: "yard", est_price: 95000 }, { line_no: 2, product_id: "p2", quantity: 5, unit: "yard", fulfillment_mode: "makloon" }] };

beforeEach(() => {
  terbuka = []; sumber = {}; pajak = {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  mockApi.get.mockImplementation((u, c) => Promise.resolve({ data: u.endsWith("/suppliers") ? [{ id: "s1", code: "S1", name: "Pemasok" }, { id: "s2", code: "S2", name: "Pemasok lain" }]
    : u.endsWith("/supplier-tax") ? pajak[c.params.supplier_id] || {} : u.endsWith("/resolve-sourcing") ? { ...harga(c.params.unit || "yard"), ...sumber[c.params.supplier_id]?.(c.params) } : u.endsWith("/purchase-requisitions/pr1") ? PR : u.endsWith("/payment-terms") ? [] : {} }));
  mockApi.post.mockResolvedValue({ data: { id: "po1", po_number: "PO-1", po: { po_number: "PO-1" } } });
});
afterEach(async () => { for (const r of akar) await act(async () => { r.unmount(); }); akar = []; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("harga mengikuti satuan yang dipilih, dan asalnya disebut; harga jual barangnya tidak pernah masuk", async () => {
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} />);
  await isi("supplier-master-select", "s1");
  await klik("pilih-barang");
  expect(q("item-price-input").value.replace(/\D/g, "")).toBe("54864");
  expect(q("po-price-hint").textContent).toMatch(/KSC\/PO-1.*per yard, belum termasuk PPN, dihitung dari .*60\.000 per meter/);
  await isi("item-unit-select", "meter");
  expect(q("item-price-input").value.replace(/\D/g, "")).toBe("60000");
  await isi("item-qty-input", "10"); await isi("item-qty-rolls-input", "3");
  await klik("add-item-button"); expect(q("po-item-qty-0").textContent).toBe("3 roll");      // yang diketik terbaca lagi di barisnya
  await klik("po-ship-to-site");
  await klik("submit-po-button");
  const [alamat, badan, opsi] = mockApi.post.mock.calls[0];
  expect(alamat).toBe("/api/purchase-orders");
  expect(badan).toMatchObject({ supplier_id: "s1", ship_to_site_id: "situs1", items: [{ product_id: "p1", quantity: 10, unit: "meter", price: 60000 }] });
  expect(opsi.headers["Idempotency-Key"]).toBeTruthy();
});

const diminta = { id: "pr1", number: "PR-1", line_no: 1, product_id: "p1", sku: "K-1", sisa: 60, unit: "yard" };

test("barang yang sudah diminta disebut; memenuhinya menambah barang permintaannya, yang sudah diketik tetap", async () => {
  terbuka = [diminta];
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} awal={{ supplier_id: "s1", supplier_name: "Pemasok", ship_to_site_id: "situs1",
    items: [{ product_id: "p9", sku: "K-9", name: "Kain lain", quantity: 7, unit: "yard", price: 1234, diketik: true, discount_percent: 3, diskonDiketik: true, expected_grade: "A" }] }} />);
  await klik("pilih-barang");
  expect(q("po-open-requests").textContent).toContain("PR-1 K-1 60 yard");
  await klik("po-fulfil-requests");
  expect(q("po-item-pr-1").textContent).toContain("PR-1 sisa 60 yard");
  expect(q("po-open-requests")).toBeNull();
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][0]).toBe("/api/purchase-requisitions/realize-many");
  const badan = mockApi.post.mock.calls[0][1];
  expect(badan).toMatchObject({ pr_refs: [{ pr_id: "pr1", line_nos: [1] }] });
  expect(badan.items).toMatchObject([{ product_id: "p9", quantity: 7, price: 1234, discount_percent: 3 }, { product_id: "p1", quantity: 60, unit: "yard", price: 54864 }]);
});

test("barang yang sama: jumlah ketikannya ikut ditautkan ke permintaannya; satuan yang beda mengikuti permintaannya dan disebut", () => {
  const isi = dariPermintaan([PR], { pr1: [1] }), form = (unit) => ({ ...formKosong(), items: [{ product_id: "p1", quantity: 25, unit, price: 500, diketik: true }] });
  expect(gabungPermintaan(form("yard"), isi).items).toMatchObject([{ product_id: "p1", quantity: 25, price: 500, sisa: 60, pr: [{ pr_id: "pr1", line_no: 1 }] }]);
  expect(gabungPermintaan(form("meter"), isi).items).toMatchObject([{ product_id: "p1", quantity: 60, unit: "yard", price: "", diketik: false, dulu: "25 meter" }]);
});

test("ganti pemasok melepas diskon dan PPN pemasok lama; yang diketik orang tetap", async () => {
  sumber = { s1: () => ({ price: 111000, discount_percent: 10, price_includes_ppn: true, source_includes_ppn: true }), s2: () => ({ price: 80000, discount_percent: 0 }) };
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  expect([q("po-item-price-0").value.replace(/\D/g, ""), q("po-item-disc-0").value, q("po-price-incl").value]).toEqual(["111000", "10", "yes"]);
  await isi("supplier-master-select", "s2");
  expect([q("po-item-price-0").value.replace(/\D/g, ""), q("po-item-disc-0").value, q("po-price-incl").value]).toEqual(["80000", "", "no"]);
  await isi("po-item-disc-0", "4");      // diskon di form dari permintaan bisa diubah, dan ketikan orang tidak ditimpa
  await isi("supplier-master-select", "s1");
  expect([q("po-item-price-0").value.replace(/\D/g, ""), q("po-item-disc-0").value]).toEqual(["111000", "4"]);
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][1]).toMatchObject({ price_includes_ppn: true, items: [{ price: 111000, discount_percent: 4 }] });
  expect(mockApi.post.mock.calls[0][1].ppnDipilih).toBeUndefined();
});

test("harga diketik: diskon dari sumber lama tidak menempel di harga baru, disebut, dan diskon ketikan tetap", async () => {
  sumber = { s1: () => ({ price: 111000, discount_percent: 10, price_includes_ppn: true, source_includes_ppn: true }) };
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  await isi("po-item-price-0", "95000");
  expect(q("po-item-disc-0").value).toBe("");
  expect(q("po-item-diskon-lepas-0").textContent).toContain("Diskon 10%");
  await isi("po-item-disc-0", "5");
  expect(q("po-item-diskon-lepas-0")).toBeNull();
  await isi("po-item-price-0", "96000");
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][1].items[0]).toMatchObject({ price: 96000, discount_percent: 5 });
  expect(Object.keys(mockApi.post.mock.calls[0][1].items[0])).not.toContain("diskonLepas");
});

test("pilihan PPN: harga yang ditemukan dihitung ke dasar itu, bukan hanya tandanya yang berganti", async () => {
  sumber = { s1: (p) => (p.termasuk_ppn === false ? { price: 100000, price_includes_ppn: false, source_includes_ppn: true } : { price: 111000, price_includes_ppn: true, source_includes_ppn: true }) };
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  expect(q("po-price-incl").value).toBe("yes");
  await isi("po-price-incl", "no");
  expect([q("po-item-price-0").value.replace(/\D/g, ""), q("po-price-incl").value]).toEqual(["100000", "no"]);
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][1]).toMatchObject({ price_includes_ppn: false, items: [{ price: 100000 }] });
});

test("pemasok bukan PKP: form ikut tanpa PPN dan menyebut sebabnya; pilihan orang tidak ikut ke pemasok berikutnya", async () => {
  pajak = { s1: { tax_mode: "non_ppn", note: "Pemasok ini tercatat bukan PKP, jadi PO-nya tanpa PPN." }, s2: { tax_mode: "", note: "Status PKP pemasok ini belum diisi di datanya, jadi PPN-nya mengikuti pengaturan." } };
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  expect([q("po-tax-mode-select").value, q("po-price-incl")]).toEqual(["non_ppn", null]);
  expect(q("po-tax-note").textContent).toContain("tercatat bukan PKP");
  expect(mockApi.get.mock.calls.filter((c) => c[0].endsWith("/resolve-sourcing")).pop()[1].params.termasuk_ppn).toBe(false);
  await isi("po-tax-mode-select", "ppn");                 // tetap bisa dipilih kena PPN
  await isi("supplier-master-select", "s2");
  expect(q("po-tax-mode-select").value).toBe("");
  expect(q("po-tax-note").textContent).toContain("belum diisi");
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[0][1].tax_mode).toBe("");
});

test("jumlah yang dikosongkan tidak dikirim: disebut dan isiannya langsung dituju", async () => {
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 150)); });   // jendelanya sudah selesai memilih isian pertamanya
  await isi("po-item-qty-input-0", "");
  await klik("submit-po-button");
  await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
  expect(mockApi.post).not.toHaveBeenCalled();
  expect(q("po-form-error").textContent).toContain("Isi jumlah Kain");
  expect(document.activeElement).toBe(q("po-item-qty-input-0"));
});

test("isian alasan yang diminta langsung dituju, juga saat diminta lagi", async () => {
  mockApi.post.mockRejectedValue({ response: { status: 409, data: { detail: { code: "LEBIH_PERMINTAAN", message: "lebih 40 yard" } } } });
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 150)); });
  await klik("submit-po-button");
  expect(document.activeElement).toBe(q("po-over-reason-isi"));
  q("po-item-qty-input-0").focus();
  await klik("submit-po-button");
  expect(document.activeElement).toBe(q("po-over-reason-isi"));
});

test("melebihi permintaannya: boleh dengan alasan yang diminta server", async () => {
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} prs={[PR]} />);
  await isi("po-item-qty-input-0", "75");
  expect(q("po-item-lebih-0").textContent).toContain("Lebih 15 yard");
  mockApi.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "LEBIH_PERMINTAAN", message: "K-1: lebih 15 yard." } } } });
  await klik("submit-po-button");
  await isi("po-over-reason-isi", "satu bal utuh");
  await klik("submit-po-button");
  expect(mockApi.post.mock.calls[1][1]).toMatchObject({ over_reason: "satu bal utuh", items: [{ quantity: 75 }] });
});

test("tidak berhak melihat harganya: kalimat dari server, bukan 'belum ada'", async () => {
  mockApi.get.mockImplementation((u) => (u.endsWith("/resolve-sourcing") ? Promise.reject({ response: { status: 403, data: { detail: "Akses Anda hanya untuk pembelian bahan (Greige)." } } })
    : Promise.resolve({ data: u.endsWith("/suppliers") ? [{ id: "s1", code: "S1", name: "Pemasok" }] : [] })));
  await pasang(<BuatPOModal selectedEntity="ent_ksc" onClose={() => {}} />);
  await isi("supplier-master-select", "s1");
  await klik("pilih-barang");
  expect(q("po-price-hint").textContent).toContain("hanya untuk pembelian bahan");
});

test("isi dari permintaan: sisanya saja, barang makloon tidak ikut, taksiran harganya tidak terbawa; harga tersamar dikirim nol", () => {
  const f = dariPermintaan([PR]);
  expect(f.items).toHaveLength(1);
  expect(f.items[0]).toMatchObject({ product_id: "p1", quantity: 60, price: 0 });
  const kirim = kirimanPO({ ...f, items: [{ ...f.items[0], price: "••••", discount_percent: "••••" }] }).items[0];
  expect(kirim.price).toBe(0);
  expect("discount_percent" in kirim).toBe(false);   // diskonnya dicari server bersama harganya, bukan dianggap nol
});

test("kartu Tanya KN: permintaan disebut tanpa menahan, dasar PPN kartunya ikut, dan alasan yang diminta server diisi di form itu", async () => {
  sumber = { s1: () => ({ price: 111000, discount_percent: 10, price_includes_ppn: true, source_includes_ppn: true }) };
  const kartu = { id: "k1", type: "draft_po", status: "pending", title: "Draf", entity_id: "ent_ksc", payload: { pos: [{ supplier_id: "s1", supplier_name: "Pemasok", ship_to_site_id: "situs1", ship_to_site_name: "Lokasi A",
    open_requests: [diminta], price_includes_ppn: true, items: [{ product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 10, unit: "yard", price: 111000, discount_percent: 10, expected_grade: "A" }] }] } };
  mockFetch.mockResolvedValue(kartu);
  mockConfirm.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "LEBIH_KEBUTUHAN", po_ke: 0, message: "lebih 10 yard" } } } }).mockResolvedValue({ ...kartu, status: "confirmed", result: ["PO-9"] });
  await pasang(<EntityScopeContext.Provider value={{ selectedEntity: "ent_ksc", entities: [], canWrite: true }}><TanyaActionCard proposalId="k1" /></EntityScopeContext.Provider>);
  expect(q("tanya-action-diminta-0").textContent).toContain("PR-1 60 yard");
  expect(q("tanya-action-po-0").textContent).toMatch(/sudah termasuk PPN.*diskon 10%/);
  await isi("tanya-action-qty-0-0", "");   // kosong bukan nol
  expect([q("tanya-action-confirm").disabled, q("tanya-action-kosong").textContent]).toEqual([true, expect.stringContaining("Isi jumlah")]);
  await isi("tanya-action-qty-0-0", "10");
  await klik("tanya-action-confirm");
  await isi("po-over-reason-isi", "cadangan");
  await klik("submit-po-button");
  expect(mockConfirm.mock.calls[1][1].pos[0]).toMatchObject({ over_reason: "cadangan", price_includes_ppn: true, ship_to_site_id: "situs1", items: [{ product_id: "p1", quantity: 10, price: 111000, discount_percent: 10 }] });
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
