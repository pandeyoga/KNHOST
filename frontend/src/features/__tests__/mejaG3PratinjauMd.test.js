// Meja gelombang 3 · Tugas 2 — pratinjau Meja MD: permintaan desain, sample R&D, PR, SPK makloon.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AppNavContext from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import DeskRowDetail from "../desks/DeskRowDetail";
import DocPreviewModal from "../documents/preview/DocPreviewModal";
import { DESK_DOC_OF, docOfRow } from "../desks/deskPanels";
import { DOC_PREVIEWS, canPreview } from "../documents/preview/docPreviewRegistry";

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
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; mockGet.mockReset(); });

const ENTS = [{ id: "ent_ksc", short_name: "KSC" }];
const wrap = (el) => (
  <AppNavContext.Provider value={{ openDocument: () => {}, openCustomerCard: () => {}, openSupplierCard: () => {}, cardsEnabled: true }}>
    <EntityScopeProvider selectedEntity="all" entities={ENTS}>{el}</EntityScopeProvider>
  </AppNavContext.Provider>
);
const preview = (docType, docId, perms) => mount(wrap(
  <DocPreviewModal target={{ docType, docId }} onClose={() => {}} currentUser={{ permissions: perms }} />));

const DSR = { id: "dsr1", number: "DSR-00001", entity_id: "ent_ksc", status: "submitted", status_label: "Menunggu penugasan",
  customer_name: "Toko A", requested_by: "Rina", target_label: "Motif", source_label: "Permintaan pelanggan",
  due_date: "2026-12-05", assigned_to: "", assigned_name: "", revision_count: 2, brief: "Motif batik kawung", is_overdue: false };
const SMP = { id: "smp1", number: "SMP-00001", entity_id: "ent_ksc", status: "decided", title: "Labdip biru", product_sku: "KA-01",
  product_name: "Katun A", sample_types: ["labdip"], cost_total: 150000, decision: { result: "acc", master_error: "SKU gagal lahir" },
  spec: { id: "sp1", status: "review" },
  rounds: [
    { id: "r1", round_no: 1, type_code: "labdip", supplier_name: "Mitra X", result: "revisi", cost: 50000 },
    { id: "r2", round_no: 2, type_code: "labdip", supplier_name: "Mitra X", result: "acc", cost: 100000 }] };
const PR = { id: "pr1", number: "KSC/PR-00001", entity_id: "ent_ksc", status: "pending_approval", approval_status: "pending",
  created_by: "Budi", warehouse_name: "Gudang Utama", total_est_amount: 600000, po_number: "KSC/PO-00007",
  items: [{ line_no: 1, product_name: "Benang A", sku: "BN-1", quantity: 20, unit: "kg", est_price: 30000, subtotal: 600000 }] };
const MKO = { id: "mko1", mko_number: "MKO-00001", entity_id: "ent_ksc", status: "in_process", planned_service_cost: 900000,
  material_name: "Greige", material_qty: 100, material_unit: "meter",
  steps: [
    { seq: 2, stage_label: "Printing", makloon_name: "Mitra Print", status: "pending", input_qty: 95, input_unit: "meter", tariff: 600000 },
    { seq: 1, stage_label: "Dyeing", makloon_name: "Mitra Celup", status: "issued", input_qty: 100, input_unit: "meter", issued_at: "2026-11-20T03:00:00Z", tariff: 300000 }],
  service_bills: [{ id: "vb1", bill_number: "VBM-00001", status: "awaiting_invoice", grand_total: 333000 }] };

test("md_sample sku_pending berlabel Menunggu SKU", async () => {
  mockGet.mockResolvedValue({ data: SMP });
  await preview("md_sample", "smp1", { rnd: ["view"] });
  expect(mockGet).toHaveBeenCalledWith("/api/rnd/samples/smp1");
  expect(teks(q("doc-preview-status"))).toBe("Menunggu SKU");
  expect(teks(q("doc-preview-lines"))).toContain("Mitra X");
  expect(teks(q("doc-preview-md-sample"))).toContain("Rp 150.000");
});

test("md_sample berstatus sku_pending dari baris meja juga berlabel Menunggu SKU", async () => {
  mockGet.mockResolvedValue({ data: { ...SMP, status: "sku_pending", spec: null } });
  await preview("md_sample", "smp1", { rnd: ["view"] });
  expect(teks(q("doc-preview-status"))).toBe("Menunggu SKU");
});

test("md_sample status biasa memakai label layar R&D (bukan kode, bukan nama kedua)", async () => {
  // Perbaikan akhir G3 (M8) — nama sama dengan layar R&D (`SAMPLE_STATUS_META`), `docStatus` hanya cadangan.
  mockGet.mockResolvedValue({ data: { ...SMP, status: "assessed", decision: {}, spec: null } });
  await preview("md_sample", "smp1", { rnd: ["view"] });
  expect(teks(q("doc-preview-status"))).toBe("Ada yang ACC");
});

test("md_sample diputuskan = 'Pemenang dipilih'; uji ulang lulus = label uji ulang layar R&D", async () => {
  mockGet.mockResolvedValue({ data: { ...SMP, decision: { result: "acc" }, spec: null } });
  await preview("md_sample", "smp1", { rnd: ["view"] });
  expect(teks(q("doc-preview-status"))).toBe("Pemenang dipilih");
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockResolvedValue({ data: { ...SMP, purpose: "revalidation", decision: { result: "pass" }, spec: null } });
  await preview("md_sample", "smp1", { rnd: ["view"] });
  expect(teks(q("doc-preview-status"))).toBe("Lulus uji ulang");
});

test("PR menampilkan baris dan status persetujuan", async () => {
  mockGet.mockResolvedValue({ data: PR });
  await preview("purchase_requisition", "pr1", { purchase_requisition: ["view"] });
  expect(mockGet).toHaveBeenCalledWith("/api/purchase-requisitions/pr1");
  const baris = teks(q("doc-preview-lines"));
  expect(baris).toContain("Benang A");
  expect(baris).toContain("20 kg");
  expect(baris).toContain("Rp 30.000");
  const fakta = teks(q("doc-preview-facts"));
  expect(fakta).toContain("Menunggu persetujuan");
  expect(fakta).toContain("Budi");
  expect(fakta).toContain("Gudang Utama");
  expect(fakta).toContain("KSC/PO-00007");
});

test("makloon menampilkan tahap rute berurutan", async () => {
  mockGet.mockResolvedValue({ data: MKO });
  await preview("makloon_order", "mko1", { makloon_order: ["view"] });
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-orders/mko1");
  const baris = teks(q("doc-preview-lines"));
  expect(baris.indexOf("Dyeing")).toBeGreaterThan(-1);
  expect(baris.indexOf("Dyeing")).toBeLessThan(baris.indexOf("Printing"));
  expect(baris).toContain("Mitra Celup");
  expect(baris).toContain("Bahan dikirim");
  expect(teks(q("doc-preview-makloon-order"))).toContain("VBM-00001");
  expect(teks(q("doc-preview-makloon-order"))).toContain("Rp 900.000");
});

test("design_request tanpa desainer menulis Belum ditugaskan", async () => {
  mockGet.mockResolvedValue({ data: DSR });
  await preview("design_request", "dsr1", { design_request: ["view"] });
  expect(mockGet).toHaveBeenCalledWith("/api/design-requests/dsr1");
  const fakta = teks(q("doc-preview-facts"));
  expect(fakta).toContain("Belum ditugaskan");
  expect(fakta).toContain("Toko A");
  expect(fakta).toContain("Menunggu penugasan");
  expect(fakta).toContain("2");
});

test("design_request dengan desainer menampilkan namanya", async () => {
  mockGet.mockResolvedValue({ data: { ...DSR, assigned_to: "u1", assigned_name: "Sari", status: "assigned", status_label: "Ditugaskan" } });
  await preview("design_request", "dsr1", { design_request: ["view"] });
  expect(teks(q("doc-preview-facts"))).toContain("Sari");
  expect(teks(q("doc-preview-facts"))).not.toContain("Belum ditugaskan");
});

test("baris makloon_faktur membuka pratinjau SPK makloon", async () => {
  mockGet.mockResolvedValue({ data: MKO });
  const row = { ref_type: "makloon_order", ref_id: "mko1", number: "MKO-00001", title: "Mitra Celup", subtitle: "VBM-00001 · langkah 1",
    value: 300000, age_days: 2, entity_id: "ent_ksc", action: "Buka", action_kind: "open" };
  expect(docOfRow(row, { id: "makloon_faktur" })).toEqual({ docType: "makloon_order", docId: "mko1" });
  await mount(wrap(<DeskRowDetail row={row} queue={{ id: "makloon_faktur", label: "SPK makloon menunggu faktur mitra" }}
    currentUser={{ permissions: { makloon_order: ["view"] } }} onClose={() => {}} onAction={() => {}} onOpenFull={() => {}} />));
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-orders/mko1");
  expect(teks(q("doc-preview-lines"))).toContain("Dyeing");
});

test("tanpa rnd.view → panel umum, tanpa muat dokumen", async () => {
  const row = { ref_type: "md_sample", ref_id: "smp1", number: "SMP-00001", title: "Labdip biru", subtitle: "perlu diputuskan",
    age_days: 1, entity_id: "ent_ksc", action: "Buka", action_kind: "open" };
  expect(canPreview({ rnd: ["view"] }, "md_sample")).toBe(true);
  expect(canPreview({ design_request: ["view"] }, "md_sample")).toBe(false);
  await mount(wrap(<DeskRowDetail row={row} queue={{ id: "sample", label: "Sample & labdip" }}
    currentUser={{ permissions: { design_request: ["view"] } }} onClose={() => {}} onAction={() => {}} onOpenFull={() => {}} />));
  expect(mockGet).not.toHaveBeenCalled();
  expect(q("doc-preview-md-sample")).toBeNull();
});

test("registri: kunci DESK_DOC_OF dan tujuan layar penuh memakai pola ROLE_DESK_TARGET", () => {
  ["design_request", "md_sample", "purchase_requisition", "makloon_order"].forEach((k) => {
    expect(DESK_DOC_OF[k]({ ref_id: "x1" })).toEqual({ docType: k, docId: "x1" });
  });
  expect(DOC_PREVIEWS.design_request.full({ id: "d1", number: "DSR-1" })).toMatchObject({ view: "design-requests", focus_id: "d1", focus_type: "design_request" });
  expect(DOC_PREVIEWS.md_sample.full({ id: "s1", number: "SMP-1" })).toMatchObject({ view: "rnd-samples", focus_id: "s1" });
  expect(DOC_PREVIEWS.purchase_requisition.full({ id: "p1", number: "PR-1" })).toMatchObject({ view: "purchase-requisitions", focus_id: "p1" });
  expect(DOC_PREVIEWS.makloon_order.full({ id: "m1", mko_number: "MKO-1" })).toMatchObject({ view: "makloon-orders", focus_id: "m1", number: "MKO-1" });
});
