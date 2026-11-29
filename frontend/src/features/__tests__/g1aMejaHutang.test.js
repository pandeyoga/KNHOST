// G1-A (09-CC-05) — antrean Meja Keuangan "Hutang supplier jatuh tempo" memuat tagihan pemasok (termasuk tanpa PO)
// selain PO yang belum ditagih. Baris tagihan membuka layar Tagihan Pemasok tersorot; baris PO tetap ke PO.
import { ROW_TARGET, rowLink } from "../sales_admin/workDeskApi";

describe("rowLink antrean hutang jatuh tempo", () => {
  test("baris tagihan → Tagihan Pemasok tersorot", () => {
    const baris = { ref_type: "vendor_bill", ref_id: "vb_1", number: "VB-00001", supplier_id: "sup_1" };
    expect(rowLink(baris, "hutang_jatuh_tempo", "finance")).toEqual({
      view: "vendor-bills", nav_id: "accounts-payable", focus_type: "vendor_bill", focus_id: "vb_1",
      number: "VB-00001", tab: undefined });
    expect(ROW_TARGET.vendor_bill.view).toBe("vendor-bills");
  });

  test("baris PO tetap ke Pembelian (perilaku lama)", () => {
    const baris = { ref_type: "purchase_order", ref_id: "po_1", number: "PO-00001" };
    expect(rowLink(baris, "hutang_jatuh_tempo", "finance")).toEqual({
      view: "purchasing", nav_id: "purchase-orders", focus_type: "purchase_order", focus_id: "po_1",
      number: "PO-00001", tab: undefined });
  });
});
