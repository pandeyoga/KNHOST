// Des 2026 (U1) — tiga layar contoh komponen baku: kepala tabel ada saat kosong, klik baris = jendela rincian di atas daftar,
// angka rata kanan, dan daftar tetap terlihat di belakangnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OrdersView from "../orders/OrdersView";
import SalesReturns from "../sales/SalesReturns";
import RollsTable from "../wms/inventory/RollsTable";
import BalancesTable from "../wms/inventory/BalancesTable";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: async () => ({ data: {} }), isCancel: () => false, defaults: { headers: { common: {} } } },
  API: "/api",
}));
let mockIsi = [];
jest.mock("../../hooks/usePagedList", () => ({
  usePagedList: () => ({ items: mockIsi, total: mockIsi.length, loading: false, page: 1, pageSize: 20, hasMore: false,
    prev: () => {}, next: () => {}, setPageSize: () => {}, refresh: () => {}, fetchAll: async () => [] }),
}));
jest.mock("../orders/OrderDetailPanel", () => ({ OrderDetailPanel: () => <div data-testid="isi-rincian" /> }));
jest.mock("../orders/OrderDashboard", () => () => null);
jest.mock("../sales/ReturnDetail", () => () => <div data-testid="isi-retur" />);
jest.mock("../wms/RollJourneyPopup", () => ({ rollId }) => <div data-testid="isi-jejak">{rollId}</div>);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.querySelector(`[data-testid="${id}"]`);
let akar = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  akar.push({ root, host });
}
const klik = async (el) => { await act(async () => { el.click(); }); await act(async () => {}); };
beforeEach(() => { mockIsi = []; mockGet.mockImplementation(async () => ({ data: [] })); });
afterEach(async () => { for (const a of akar) { await act(async () => { a.root.unmount(); }); a.host.remove(); } akar = []; });

const ADMIN = { role: "admin", permissions: { order: ["*"], sales_return: ["*"] } };
const SO = { id: "so1", number: "KSC/SO-00001", customer_name: "Toko Maju", status: "reserved", grand_total: 1110000, ppn_amount: 110000, dpp: 1000000,
  items: [{ qty: 10, unit: "yard", qty_rolls: 1 }], created_at: "2026-12-01T03:00:00Z" };

test("Pesanan: kosong tetap berkepala tabel; klik baris membuka jendela rincian, daftar tetap ada", async () => {
  await pasang(<OrdersView orders={[]} user={ADMIN} />);
  const kepala = [...document.querySelectorAll("thead th")].map((t) => t.textContent);
  expect(kepala).toEqual(["Nomor", "Pelanggan", "Jumlah", "Roll", "Total + PPN", "Pembayaran", "Tanggal", "Tahap"]);
  mockIsi = [SO];
  await pasang(<OrdersView orders={[]} user={ADMIN} />);
  const total = q("order-total-so1").closest("td");
  expect(total.className).toContain("rt-num");
  expect(q("so-detail-popup")).toBeNull();
  await klik(q("order-number-so1").closest("tr"));
  expect(q("so-detail-popup")).not.toBeNull();
  expect(q("isi-rincian")).not.toBeNull();
  expect(q("order-number-so1")).not.toBeNull();
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
  expect(q("so-detail-popup")).toBeNull();
});

test("Retur: klik baris membuka jendela rincian di atas daftar", async () => {
  mockIsi = [{ id: "r1", number: "RTR-00001", customer_name: "Toko Maju", status: "pending_approval", return_type: "retur", items: [], estimated_value: 126000, created_at: "2026-12-01T03:00:00Z" }];
  await pasang(<SalesReturns currentUser={ADMIN} />);
  expect(q("return-est-r1").textContent).toMatch(/^± Rp\s?126\.000$/);   // nilai terbaca sebelum disetujui
  await klik(q("returns-table").querySelector("tbody tr"));
  expect(q("return-window")).not.toBeNull();
  expect(q("isi-retur")).not.toBeNull();
  expect(q("returns-table")).not.toBeNull();
});

test("Daftar roll: klik baris = Jejak Barang; tombol di baris tidak ikut membukanya", async () => {
  const roll = { id: "ro1", roll_no: "R-0001", product_name: "Katun", sku: "KTN", length_remaining: 40, unit: "yard", status: "available", lot: "L1", lot_id: "x" };
  const patok = jest.fn();
  await pasang(<RollsTable rolls={[roll]} canPeg onPeg={patok} />);
  await klik(q("roll-peg-btn-ro1"));
  expect(patok).toHaveBeenCalledWith(roll);
  expect(q("isi-jejak")).toBeNull();
  await klik(q("roll-row-ro1"));
  expect(q("isi-jejak").textContent).toBe("ro1");
});

test("Saldo stok: kosong tetap berkepala tabel; klik baris memanggil kartu stok", async () => {
  const buka = jest.fn();
  await pasang(<BalancesTable rows={[]} />);
  expect(document.querySelectorAll('[data-testid="balances-table"] thead th').length).toBeGreaterThan(5);
  const baris = { id: "b1", sku: "KTN", product_name: "Katun", warehouse_name: "Woven", on_hand_qty: 100, available_qty: 60, base_unit: "yard" };
  await pasang(<BalancesTable rows={[baris]} onRowClick={buka} />);
  await klik(q("balance-row-b1"));
  expect(buka).toHaveBeenCalledWith(baris);
});
