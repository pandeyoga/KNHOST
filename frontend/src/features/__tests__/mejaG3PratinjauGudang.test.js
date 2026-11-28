// Meja gelombang 3 · Tugas 1 — pratinjau persetujuan & gudang: harga khusus, retur pembelian, opname, transfer, SPK inspeksi.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AppNavContext from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { docEntityFor } from "../../services/docEntityRegistry";
import DeskRowDetail from "../desks/DeskRowDetail";
import { DESK_DOC_OF } from "../desks/deskPanels";
import DocPreviewModal from "../documents/preview/DocPreviewModal";
import { canPreview, previewFor } from "../documents/preview/docPreviewRegistry";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  return host;
}
const klik = async (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; mockGet.mockReset(); });

const ENTS = [{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_mkj", short_name: "MKJ" }];
const wrap = (el, nav = {}) => (
  <AppNavContext.Provider value={{ openDocument: () => {}, openCustomerCard: () => {}, openSupplierCard: () => {}, cardsEnabled: true, ...nav }}>
    <EntityScopeProvider selectedEntity="all" entities={ENTS}>{el}</EntityScopeProvider>
  </AppNavContext.Provider>
);
const PERMS = { price_approval: ["view"], purchase_return: ["view"], inventory: ["cycle_count"], transfer: ["view"], inspection: ["view"], order: ["view"] };
const buka = (docType, docId, perms = PERMS, target = {}) => mount(wrap(
  <DocPreviewModal target={{ docType, docId, ...target }} onClose={() => {}} currentUser={{ permissions: perms }} />));
const bukaBaris = (row, perms = PERMS) => mount(wrap(
  <DeskRowDetail row={row} queue={{ id: "persetujuan_gudang", label: "Persetujuan gudang" }} currentUser={{ permissions: perms }}
    onClose={() => {}} onAction={() => {}} onOpenFull={() => {}} />));

const HARGA = { id: "pra1", entity_id: "ent_ksc", customer_id: "c1", customer_name: "Toko Sinar", product_name: "Katun Combed", sku: "KC-30",
  normal_price: 50000, requested_price: 42500, discount_percent: 15, savings_per_unit: 7500, unit: "meter", min_quantity: 100,
  scope: "order", so_id: "so77", status: "pending", status_label: "Menunggu", source_label: "Pengajuan sales",
  requested_by_name: "Sari Sales", reason: "Pesanan besar, pelanggan lama", valid_until: "" };
const RETUR = { id: "pret1", number: "RB-001", entity_id: "ent_ksc", supplier_id: "s1", supplier_name: "CV Benang Jaya", po_number: "PO-9",
  warehouse_name: "Gudang Utama", status: "pending_approval", reason: "Cacat tenun", total_amount: 1000000, ppn_amount: 110000, grand_total: 1110000,
  items: [{ product_name: "Benang A", sku: "BA-1", quantity: 10, unit: "kg", price: 100000, subtotal: 1000000, qty_rolls: 2, reason: "Cacat" }] };
const OPNAME = { id: "cc1", entity_id: "ent_ksc", name: "Opname Akhir Bulan", warehouse_name: "Gudang Utama", warehouse_city: "Bandung", status: "submitted",
  created_by: "Budi Gudang", submitted_by: "Budi Gudang",
  items: [
    { id: "i1", product_name: "Kain Sama", sku: "KS-1", bin_code: "A-01", expected_qty: 100, actual_qty: 100, status: "counted" },
    { id: "i2", product_name: "Kain Selisih", sku: "KB-2", bin_code: "B-02", expected_qty: 80, actual_qty: 75, status: "counted" },
    { id: "i3", product_name: "Kain Belum", sku: "KC-3", bin_code: "C-03", expected_qty: 10, actual_qty: null, status: "pending" },
  ] };
const TRANSFER = { id: "tr1", code: "TRF-001", entity_id: "ent_ksc", transfer_kind: "intra_entity", status: "waiting_approval",
  source_warehouse_name: "Gudang Utama", dest_warehouse_name: "Gudang Toko", requested_by: "Andi", notes: "Isi ulang etalase",
  items: [{ product_name: "Kain Polos", sku: "KP-1", qty: 30, unit: "meter", qty_rolls: 2 }] };
const INSPEKSI = { id: "ins1", number: "INS-001", entity_id: "ent_ksc", kind: "po_receipt", ref_doc_number: "PO-9", supplier_name: "CV Benang Jaya",
  assigned_name: "Dewi QC", status: "in_progress", spk_date: "2026-11-20",
  lines: [{ id: "l1", roll_no: "R-1", article: "Kain Polos", quantity: 50, unit: "meter", decision: "terima", grade_after: "A" },
    { id: "l2", roll_no: "R-2", article: "Kain Polos", quantity: 40, unit: "meter", decision: "tolak", grade_after: "" }],
  summary: { lines: 2, rolls: 2, rejected: 1 } };

test("registri: lima jenis terdaftar; inspeksi menerima salah satu dari tiga izin; bentuk lama tetap", () => {
  expect(previewFor("price_approval").perm).toEqual(["price_approval", "view"]);
  expect(previewFor("cycle_count").perm).toEqual(["inventory", "cycle_count"]);
  expect(canPreview({ inspection: ["view"] }, "inspection")).toBe(true);
  expect(canPreview({ md_quality: ["view"] }, "inspection")).toBe(true);
  expect(canPreview({ qc: ["view"] }, "inspection")).toBe(true);
  expect(canPreview({ order: ["view"] }, "inspection")).toBe(false);
  expect(canPreview({ order: ["view"] }, "sales_order")).toBe(true);
  expect(canPreview({}, "sales_order")).toBe(false);
  ["price_approval", "purchase_return", "cycle_count", "warehouse_transfer", "inspection"].forEach((k) => {
    expect(DESK_DOC_OF[k]({ ref_id: "x1" })).toEqual({ docType: k, docId: "x1" });
  });
});

test("price_approval menampilkan harga normal → diminta, selisih, dan jalan ke pesanan", async () => {
  mockGet.mockResolvedValue({ data: HARGA });
  await buka("price_approval", "pra1");
  expect(mockGet).toHaveBeenCalledWith("/api/price-approvals/pra1");
  const t = teks(q("doc-preview-price-approval"));
  expect(t).toContain("Toko Sinar");
  expect(t).toContain("Katun Combed");
  expect(t).toContain("Rp 50.000");
  expect(t).toContain("Rp 42.500");
  expect(t).toContain("15");
  expect(t).toContain("Sari Sales");
  expect(t).toContain("Pesanan besar, pelanggan lama");
  expect(t).toContain("Menunggu");
  expect(q("doc-preview-price-order")).toBeTruthy();
});

test("purchase_return: pemasok, PO asal, baris, total", async () => {
  mockGet.mockResolvedValue({ data: RETUR });
  await buka("purchase_return", "pret1");
  expect(mockGet).toHaveBeenCalledWith("/api/purchase-returns/pret1");
  const t = teks(q("doc-preview-purchase-return"));
  expect(t).toContain("CV Benang Jaya");
  expect(t).toContain("PO-9");
  expect(t).toContain("Benang A");
  expect(t).toContain("Rp 1.110.000");
  expect(t).toContain("Cacat tenun");
  expect(t).not.toContain("pending_approval");
});

test("cycle_count hanya menampilkan baris berselisih lebih dulu", async () => {
  mockGet.mockResolvedValue({ data: OPNAME });
  await buka("cycle_count", "cc1");
  expect(mockGet).toHaveBeenCalledWith("/api/cycle-count/sessions/cc1");
  expect(teks(q("doc-preview-lines-row-0"))).toContain("Kain Selisih");
  expect(teks(q("doc-preview-lines-row-0"))).toContain("-5");
  expect(teks(q("doc-preview-lines"))).toContain("Kain Belum");
  expect(teks(q("doc-preview-cycle-count"))).toContain("1 baris berselisih dari 3");
  expect(teks(q("doc-preview-cycle-count"))).toContain("Gudang Utama");
});

test("transfer antar-PT ditandai", async () => {
  mockGet.mockResolvedValue({ data: { ...TRANSFER, transfer_kind: "inter_entity", source_entity_id: "ent_ksc", dest_entity_id: "ent_mkj" } });
  await buka("warehouse_transfer", "tr1");
  expect(mockGet).toHaveBeenCalledWith("/api/transfers/tr1");
  const t = teks(q("doc-preview-warehouse-transfer"));
  expect(t).toContain("Antar-PT");
  expect(t).toContain("KSC → MKJ");
  expect(t).toContain("Gudang Utama → Gudang Toko");
  expect(t).toContain("Kain Polos");
});

test("transfer satu PT tidak ditandai antar-PT", async () => {
  mockGet.mockResolvedValue({ data: TRANSFER });
  await buka("warehouse_transfer", "tr1");
  expect(teks(q("doc-preview-warehouse-transfer"))).not.toContain("Antar-PT");
  expect(teks(q("doc-preview-warehouse-transfer"))).toContain("Isi ulang etalase");
});

test("inspection terbaca dengan izin md_quality.view saja", async () => {
  mockGet.mockResolvedValue({ data: INSPEKSI });
  await buka("inspection", "ins1", { md_quality: ["view"] });
  expect(mockGet).toHaveBeenCalledWith("/api/inspections/ins1");
  const t = teks(q("doc-preview-inspection"));
  expect(t).toContain("Inspeksi Penerimaan PO");
  expect(t).toContain("PO-9");
  expect(t).toContain("Dewi QC");
  expect(t).toContain("R-1");
  expect(t).toContain("Ditolak");
});

test.each(["price_approval", "purchase_return", "cycle_count", "warehouse_transfer", "inspection"])(
  "tanpa izin baca → panel umum (%s)", async (refType) => {
    await bukaBaris({ ref_type: refType, ref_id: "x1", number: "DOK-1", title: "Judul", subtitle: "Sub", entity_id: "ent_ksc", action: "Lihat", action_kind: "open" }, {});
    expect(mockGet).not.toHaveBeenCalled();
    expect(q("desk-detail-field-subtitle")).toBeTruthy();
  });

test("baris meja gudang membuka pratinjau lewat ref_type", async () => {
  mockGet.mockResolvedValue({ data: TRANSFER });
  await bukaBaris({ ref_type: "warehouse_transfer", ref_id: "tr1", number: "TRF-001", title: "Transfer", subtitle: "Sub", entity_id: "ent_ksc", action: "Setujui", action_kind: "approve" });
  expect(mockGet).toHaveBeenCalledWith("/api/transfers/tr1");
  expect(q("doc-preview-warehouse-transfer")).toBeTruthy();
});

test("baris PT lain memuat dengan entityId baris", async () => {
  mockGet.mockResolvedValue({ data: { ...RETUR, id: "pret_mkj", entity_id: "ent_mkj" } });
  await bukaBaris({ ref_type: "purchase_return", ref_id: "pret_mkj", number: "RB-001", title: "Retur", subtitle: "Sub", entity_id: "ent_mkj", action: "Setujui", action_kind: "approve" });
  expect(mockGet).toHaveBeenCalledWith("/api/purchase-returns/pret_mkj");
  expect(docEntityFor("/api/purchase-returns/pret_mkj")).toBe("ent_mkj");
});

test("404 → ErrorNotice + Coba lagi", async () => {
  mockGet.mockRejectedValueOnce({ response: { status: 404, data: { detail: "Dokumen inspeksi tidak ditemukan." } } });
  mockGet.mockResolvedValueOnce({ data: INSPEKSI });
  await buka("inspection", "ins1");
  expect(teks(q("doc-preview-error"))).toContain("Dokumen inspeksi tidak ditemukan.");
  const ulang = Array.from(q("doc-preview-error").querySelectorAll("button")).find((b) => /Coba lagi/.test(b.textContent));
  await klik(ulang);
  expect(q("doc-preview-inspection")).toBeTruthy();
});

test("layar penuh memakai tujuan yang sudah ada", () => {
  expect(previewFor("cycle_count").full({ id: "cc1" })).toMatchObject({ view: "operations", tab: "cycle", focus_id: "cc1" });
  expect(previewFor("warehouse_transfer").full({ id: "t1" })).toMatchObject({ view: "operations", tab: "transfer", focus_id: "t1" });
  expect(previewFor("inspection").full({ id: "i1" })).toMatchObject({ view: "inspections", focus_id: "i1" });
  expect(previewFor("price_approval").full({ id: "p1" })).toMatchObject({ view: "price-approvals", focus_id: "p1" });
});
