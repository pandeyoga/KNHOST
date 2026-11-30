// G4-C T9 (VB-2) — antrean tagihan biaya di Meja Keuangan + pratinjau tagihan biaya (uraian & akun beban, tanpa PO).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AppNavContext from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import DocPreviewModal from "../documents/preview/DocPreviewModal";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import { PERLU_TINDAKAN, susunKelompok } from "../finance/FinanceDesk";
import { rowLink } from "../sales_admin/workDeskApi";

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
const BARIS = { ref_type: "vendor_bill", ref_id: "eb1", number: "VB-00009", title: "Sewa Gedung", value: 1000001,
  age_days: 1, entity_id: "ent_ksc", bill_id: "eb1" };
const MEJA = { queues: [{ id: "tagihan_biaya", label: "Tagihan biaya menunggu ACC", count: 1, rows: [BARIS],
  oldest_age_days: 1, action_label: "Buka", izin: [[["expense_bill", "approve"], ["expense_bill", "view"]]] }] };

describe("Meja Keuangan — Tagihan biaya menunggu", () => {
  test("kelompok sendiri, mengikuti syarat server (expense_bill.approve + view)", () => {
    const g = PERLU_TINDAKAN.find((x) => x.queues?.includes("tagihan_biaya"));
    expect(g).toMatchObject({ key: "tagihan_biaya", label: "Tagihan biaya menunggu", izin: [["expense_bill", "approve"]] });
    const ada = (perms) => susunKelompok(perms, { desk: MEJA }).some((x) => x.id === "tagihan_biaya");
    expect(ada({ expense_bill: ["approve", "view"] })).toBe(true);
    expect(ada({ vendor_bill: ["approve", "view"] })).toBe(false);
    // antrean tagihan pemasok (papan `vendor_bill`) tidak memuat tagihan biaya
    expect(PERLU_TINDAKAN.find((x) => x.key === "hutang_jatuh_tempo").queues).not.toContain("tagihan_biaya");
  });

  test("baris membuka Hutang › Tagihan tersorot", () => {
    expect(rowLink(BARIS, "tagihan_biaya", "finance")).toEqual({
      view: "vendor-bills", nav_id: "accounts-payable", focus_type: "vendor_bill", focus_id: "eb1",
      number: "VB-00009", tab: undefined });
  });
});

describe("Pratinjau tagihan biaya", () => {
  test("izin lihat tagihan biaya cukup untuk pratinjau", () => {
    expect(canPreview({ expense_bill: ["view"] }, "vendor_bill")).toBe(true);
    expect(canPreview({ vendor_bill: ["view"] }, "vendor_bill")).toBe(true);
    expect(canPreview({ supplier: ["view"] }, "vendor_bill")).toBe(false);
  });

  test("baris uraian + akun beban, jenis tagihan biaya, tanpa PO", async () => {
    mockGet.mockResolvedValue({ data: { id: "eb1", bill_number: "VB-00009", bill_type: "expense", ap_ledger: "biaya",
      supplier_id: "s1", supplier_name: "Sewa Gedung", status: "pending_approval", entity_id: "ent_ksc", po_number: "",
      supplier_invoice_no: "INV-9", grand_total: 1110000, ppn_amount: 110000,
      items: [{ description: "Sewa ruang rapat", product_name: "Sewa ruang rapat", expense_account_code: "6-4100",
        expense_account_name: "Beban Sewa", line_total: 1000000, billed_qty: 1, unit: "jasa" }],
      financials: { amount_paid: 0, outstanding: 1110000 } } });
    await mount(
      <AppNavContext.Provider value={{ openDocument: () => {}, openSupplierCard: () => {}, cardsEnabled: true }}>
        <EntityScopeProvider selectedEntity="all" entities={ENTS}>
          <DocPreviewModal target={{ docType: "vendor_bill", docId: "eb1" }} onClose={() => {}}
            currentUser={{ permissions: { expense_bill: ["view"] } }} />
        </EntityScopeProvider>
      </AppNavContext.Provider>);
    expect(mockGet).toHaveBeenCalledWith("/api/vendor-bills/eb1");
    const lines = teks(q("doc-preview-lines"));
    expect(lines).toContain("Uraian");
    expect(lines).toContain("Sewa ruang rapat");
    expect(lines).toContain("6-4100 · Beban Sewa");
    expect(lines).toContain("Rp 1.000.000");
    expect(lines).not.toContain("Ditagih");
    const facts = teks(q("doc-preview-facts"));
    expect(facts).toContain("Tagihan biaya (pemasok non-produk)");
    expect(facts).not.toContain("PO");
    expect(teks(q("doc-preview-totals"))).toContain("Rp 1.110.000");
  });
});
