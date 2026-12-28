// Cek UI UAT v3 (2026-10-22) — Gudang punya izin makloon_order.issue & tab "Order Makloon", tetapi induk
// "Pesanan Pembelian" tertutup untuk gudang → pengeluaran bahan makloon tidak bisa dibuka dari menu.
import { buildNavGroups, hubTabsForRole } from "../../config/navigationConfig";

const item = (role, id) => buildNavGroups(role).flatMap((g) => (g.type === "group" ? g.items : [g])).find((i) => i.id === id);

test.each(["warehouse", "warehouse_admin"])("%s melihat Pembelian › Pesanan Pembelian › Order Makloon", (role) => {
  const po = item(role, "purchase-orders");
  expect(po).toBeTruthy();                                                   // dulu: tidak ada
  const tabs = hubTabsForRole("purchase-orders", role).map((t) => t.view);
  expect(tabs).toEqual(["makloon-orders"]);
  expect(tabs).not.toContain("purchasing");                                 // tab PO tetap tertutup untuk gudang
});

// Fase 3 · P8 (D-22) — gudang dulu melihat skor mitra di Klaim Selisih Makloon; kini satu layar "Kinerja Mitra Makloon"
// (rekap + skor). Admin Gudang mewarisi menu gudang. U06 (28 Des) — layarnya di Master Pembelian, klaimnya di Retur.
test.each(["warehouse", "warehouse_admin"])("%s melihat tab Kinerja Mitra Makloon", (role) => {
  const recap = hubTabsForRole("master-pembelian", role).find((t) => t.view === "makloon-claim-recap");
  expect(hubTabsForRole("returns-hub", role).map((t) => t.view)).toContain("makloon-claims");
  expect(recap).toMatchObject({ label: "Kinerja Mitra Makloon" });
});

test("finance & sales tidak berubah", () => {
  expect(item("finance", "purchase-orders")).toBeTruthy();
  expect(item("sales", "purchase-orders")).toBeFalsy();
});
