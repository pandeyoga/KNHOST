/* eslint-env jest */
// G7-L4 — Transaksi Antar-PT: kolom pajak terbaca, status berbahasa Indonesia, baris hanya langkah berikutnya, sisanya di rincian.
import { act } from "react";
import { createRoot } from "react-dom/client";
import IntercoView from "../finance/interco/IntercoView";
import { STATUS_LABEL } from "../finance/interco/intercoApi";
import { AppNavProvider } from "../../context/AppNavContext";
import builtin from "../../config/__tests__/fixtures/access_builtin_fixture.json";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api", setActiveEntity: () => {}, setAuthToken: () => {},
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/[\s\u00a0]+/g, " ").trim() : "");
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await act(async () => {}); };
let root;
const ic = (x) => ({ role: "buyer", number: `KSC/IC-${x.id}`, counterpart_number: "CST/IC-1", doc_date: "2026-12-01", seller_entity_name: "Cipta",
  buyer_entity_name: "Sukacita", grand_total: 1110000, returned_amount: 0, tax_apply: true, tax_rate: 11, lines: [], ...x });
const ROWS = [ic({ id: "a", status: "returned", returned_amount: 1110000, warehouse_transfer_code: "TG-1", warehouse_transfer_status: "completed" }),
  ic({ id: "b", status: "draft" })];

async function buka(rows, perms = { ...builtin.permissions.finance, interco: ["view", "create", "approve", "ship", "invoice"] }) {
  mockGet.mockImplementation((u) => {
    if (/\/interco\/transactions\/\w+\/journal/.test(u)) return Promise.resolve({ data: {} });
    if (/\/interco\/transactions\/\w+$/.test(u)) { const d = rows.find((r) => u.endsWith(`/${r.id}`)); return Promise.resolve({ data: { ...d, buyer: d, seller: { ...d, role: "seller" } } }); }
    if (u.includes("/interco/transactions")) return Promise.resolve({ data: rows });
    if (u.includes("/interco/summary")) return Promise.resolve({ data: {} });
    return Promise.resolve({ data: [] });
  });
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(
    <AppNavProvider role="finance" onNavigateTo={() => {}} onOpenDocument={() => {}}>
      <IntercoView currentUser={{ role: "finance", permissions: perms }} selectedEntity="ent_ksc" />
    </AppNavProvider>); });
  await act(async () => {}); await act(async () => {});
}
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear(); });

test("daftar kosong tetap berkepala tabel, termasuk kolom Faktur pajak", async () => {
  await buka([]);
  const kepala = [...q("interco-view").querySelectorAll("th")].map(teks);
  expect(kepala).toEqual(expect.arrayContaining(["Nomor", "Nilai (Rp)", "Diretur (Rp)", "Status", "Barang", "Faktur pajak"]));
  expect(teks(q("interco-view"))).toContain("Belum ada transaksi antar-PT.");
});

test("status berbahasa Indonesia; keadaan barang dan faktur pajak tertulis di baris", async () => {
  await buka(ROWS);
  expect(teks(q("interco-row-a"))).toContain("Diretur penuh");
  expect(teks(q("interco-physical-a"))).toBe("Sudah berpindah");
  expect(teks(q("interco-tax-cell-a"))).toBe("Belum terbit");
  expect(teks(q("interco-physical-b"))).toBe("Belum dikirim");
  Object.values(STATUS_LABEL).forEach((l) => expect(l).not.toMatch(/draft|settled|returned|shipped|invoiced/i));
});

test("baris: satu langkah berikutnya; klik baris membuka rincian dengan tombol lengkap", async () => {
  await buka(ROWS);
  expect(teks(q("interco-advance-b"))).toBe("Konfirmasi");
  expect(q("interco-cancel-b")).toBeNull();
  await klik("interco-row-b");
  expect(q("interco-detail-modal")).not.toBeNull();
  expect(teks(q("interco-rinci-advance-b"))).toBe("Konfirmasi");
  expect(teks(q("interco-rinci-cancel-b"))).toBe("Batalkan transaksi");
});

test("tanpa izin membuat: tidak ada tombol langkah, faktur, atau batal", async () => {
  await buka(ROWS, { ...builtin.permissions.finance, interco: ["view"] });
  await klik("interco-row-b");
  ["interco-advance-b", "interco-tax-a", "interco-rinci-advance-b", "interco-rinci-cancel-b", "interco-create-btn"].forEach((id) => expect(q(id)).toBeNull());
});
