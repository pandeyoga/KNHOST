// GALAT-JENDELA — penolakan atas tombol di dalam jendela rincian terbaca di jendela itu. Dulu kalimatnya jatuh ke bilah halaman di belakang,
// tertutup jendelanya. Yang menyangkut uang dan stok dijalankan di sini; semua layar dibaca `components/__tests__/galatDiJendela.test.js`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DetailModal from "../../components/DetailModal";
import DetailPopup from "../../components/DetailPopup";
import { setAccessContext } from "../../config/roles";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import ARReceiptsHistory from "../crm/ARReceiptsHistory";
import CashHoldingsView from "../finance/cashholding/CashHoldingsView";
import FundTransfersView from "../finance/fundtransfer/FundTransfersView";
import CuttingOpsView from "../wms/CuttingOpsView";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {}, setAuthToken: () => {}, setActiveEntity: () => {}, rememberDocEntities: () => {}, docEntityHeaders: () => ({}),
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../../services/confirmService", () => ({ __esModule: true, REASON_MIN_LENGTH: 5, askConfirm: async () => true, askReason: async () => "alasan uji", askText: async () => null, askChoice: async () => null, subscribeConfirm: () => () => {}, default: {} }));
jest.mock("../../context/AppNavContext", () => ({ __esModule: true, useAppNav: () => ({ go: () => {}, canOpen: () => true, openDocument: () => {}, previewsEnabled: true, openDocPreview: () => {} }) }));
jest.mock("../rfid/useRfidLive", () => ({ __esModule: true, RFID_TOPICS: {}, useRfidLive: () => {} }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms = 30) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(60); };
let root;
const pasang = async (el) => { const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); await tunggu(80); };
const tolak = (detail) => ({ response: { status: 409, data: { detail } } });
const jawab = (peta) => mockApi.get.mockImplementation((u) => Promise.resolve({ headers: {}, data: Object.entries(peta).find(([k]) => u.endsWith(k))?.[1] ?? { items: [], total: 0 } }));
/** Kalimatnya ada di dalam jendela, bukan di halaman di belakangnya; menutup jendelanya ikut mengosongkannya. */
const diJendela = async (jendela, bilah, kalimat) => {
  expect(q(jendela).contains(q(`${jendela}-error`))).toBe(true);
  expect(q(`${jendela}-error`).textContent).toContain(kalimat);
  expect(q(bilah)).toBe(null);
  await klik(q(`${jendela}-close`));
  expect([q(jendela), q(bilah)]).toEqual([null, null]);
};
beforeEach(() => { mockApi.get.mockReset(); mockApi.post.mockReset(); });
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

const USER = { id: "u1", name: "Admin", permissions: { cash: ["view", "create", "approve", "delete"], ar_receipt: ["view", "create", "void"], fund_transfer: ["view", "approve", "cancel"], outbound: ["view", "update"] } };

test.each([["DetailPopup", DetailPopup, {}], ["DetailModal", DetailModal, { framed: true }]])("%s: hanya galat yang datang selagi jendelanya terbuka, menempel di luar isi yang digulir", async (_n, Jendela, lain) => {
  const buang = jest.fn(); const tutup = jest.fn();
  const isi = (error) => <Jendela {...lain} open onClose={tutup} testId="j" label="J" title="J" error={error} onDismissError={buang}><p data-testid="isi">Isi</p></Jendela>;
  await pasang(isi("galat dari halaman, sebelum dibuka"));
  expect(q("j-error")).toBe(null);
  await act(async () => { root.render(isi("")); });
  await act(async () => { root.render(isi("Ditolak: sudah diputus orang lain.")); });
  expect(q("j-error").textContent).toContain("sudah diputus orang lain");
  expect(q("isi").parentElement.contains(q("j-error"))).toBe(false);
});

test("Pindah Dana: pembatalan yang ditolak", async () => {
  jawab({ "/fund-transfers": { items: [{ id: "ft1", number: "PD-1", status: "selesai", entity_id: "ent_ksc", nominal: 5000000, biaya: 0, rekening_asal: "Bank A", rekening_tujuan: "Bank B", tanggal_kirim: "2030-01-02", kas_ids: { a: 1 } }], total: 1 } });
  mockApi.post.mockRejectedValue(tolak("Kasnya sudah dicocokkan dengan mutasi bank."));
  await pasang(<FundTransfersView currentUser={USER} selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]} />);
  await klik(q("ft-row-ft1"));
  await klik(document.querySelector('[data-testid^="ft-rinci-"][data-testid$="-ft1"]'));
  await diJendela("ft-detail", "ft-error", "sudah dicocokkan dengan mutasi bank");
});

test("Titipan Sales: penolakan setoran yang gagal", async () => {
  jawab({ "/cash-deposits": { items: [{ id: "d1", number: "ST-1", amount: 250000, status: "submitted", holder_user_id: "s1", holder_name: "Rina", created_at: "2030-01-02T00:00:00Z", entity_id: "ent_ksc" }], total: 1, amount_total: 250000 }, "/cash-holdings": { items: [], total: 0, holders: [] } });
  mockApi.post.mockRejectedValue(tolak("Setoran ini sudah diterima orang lain."));
  setAccessContext({ role: "finance", permissions: { cash_holding: ["view", "approve"] } });
  await pasang(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}><CashHoldingsView currentUser={USER} /></EntityScopeProvider>);
  await klik(q("cth-deposit-row-d1"));
  await klik(q("cth-rinci-reject-d1"));
  await diJendela("cth-detail", "cth-action-error", "sudah diterima orang lain");
});

test("Riwayat penerimaan: pembatalan kwitansi yang ditolak", async () => {
  jawab({ "/ar-receipts": { items: [{ id: "r1", number: "KW-1", amount: 100000, status: "posted", customer_name: "Toko A", entity_id: "ent_ksc", receipt_date: "2030-01-02", method: "transfer", allocations: [] }], total: 1 } });
  mockApi.post.mockRejectedValue(tolak("Deposit dari kwitansi ini sudah dipakai."));
  await pasang(<ARReceiptsHistory currentUser={USER} canVoid selectedEntity="ent_ksc" />);
  await klik(q("ar-history-row-r1"));
  await klik([...q("ar-history-detail").querySelectorAll("button")].find((b) => /Batalkan/.test(b.textContent)));
  await diJendela("ar-history-detail", "ar-history-action-error", "sudah dipakai");
});

test("Cutting: baris yang gagal dipotong tetap disebut sesudah daftarnya dimuat ulang", async () => {
  const baris = (id, nama) => ({ id, order_id: "so1", order_number: "SO-1", customer_name: "Toko A", warehouse_id: "w1", warehouse_name: "Gudang", task_subtype: "sample_cut", status: "pending", product_name: nama, quantity: 1, unit: "yard" });
  jawab({ "/outbound/tasks": [baris("t1", "Katun"), baris("t2", "Rayon")], "/warehouses": [{ id: "w1", name: "Gudang" }] });
  mockApi.post.mockResolvedValue({ data: { cut: [], failed: [{ product_name: "Rayon", error: "rollnya sudah habis" }] } });
  await pasang(<CuttingOpsView currentUser={USER} />);
  await klik(q("cutting-pkg-so1"));
  await klik(q("cutting-detail-cut-all-so1"));
  await diJendela("cutting-detail-so1", "cutting-ops-error", "Rayon (rollnya sudah habis)");
});
