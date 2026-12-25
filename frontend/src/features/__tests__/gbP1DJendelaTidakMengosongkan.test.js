// P1-D (X2-A W-1) — layar induk digambar ulang (kabar masuk, daftar segar sendiri) tidak mengosongkan jendela yang sedang diisi:
// objek baru dengan isi yang sama bukan alasan mengisi ulang, dan data tidak dimuat dua kali.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import WhatsAppModal from "../documents/WhatsAppModal";
import ESignModal from "../documents/ESignModal";
import CreditOverrideModal from "../crm/CreditOverrideModal";
import CustomerFormModal from "../crm/CustomerFormModal";
import CreditProfileRequestModal from "../crm/CreditProfileRequestModal";
import LeadConvertDialog from "../crm/LeadConvertDialog";
import OngkirForm from "../logistics/rencana/OngkirForm";
import BankAccountForm from "../finance/BankAccountForm";
import { JournalDraftModal } from "../finance/JournalProposalsPanel";
import ExpenseVendorModal from "../finance/ap/ExpenseVendorModal";
import RecurringTemplateModal from "../finance/recurring/RecurringTemplateModal";
import ReconMatchModal from "../finance/bank/ReconMatchModal";
import CatatMutasiModal from "../finance/bank/CatatMutasiModal";
import SupplierFormModal from "../purchasing/SupplierFormModal";
import SupplierItemFormModal from "../purchasing/supplier-items/SupplierItemFormModal";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import OrderPriceRequestModal from "../pos/OrderPriceRequestModal";
import { EmployeeFormDrawer } from "../hr/EmployeeFormDrawer";
import { useSaatBuka } from "../../hooks/useSaatBuka";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), defaults: { headers: { common: {} } } },
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {} }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.ResizeObserver = globalThis.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };

const flush = async (n = 8) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const isian = () => [...document.body.querySelectorAll("input, textarea")].filter((e) => !e.disabled && !e.readOnly
  && (e.tagName === "TEXTAREA" || ["text", "tel", "email", "search", ""].includes(e.getAttribute("type") || "")));
const ketik = async (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor((el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement).prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true })); });
const salin = (p) => Object.fromEntries(Object.entries(p).map(([k, v]) => [k, typeof v === "function" ? (...a) => v(...a) : v && typeof v === "object" ? JSON.parse(JSON.stringify(v)) : v]));
let root;
beforeEach(() => { mockGet.mockReset(); mockGet.mockImplementation((u) => Promise.resolve({ data: /rancang/.test(u) ? { amount: 0, sumber: { number: "SJ-1" }, tercatat: [], baris: [{ id: "d1", number: "SJ-1", order_number: "SO-1", shipment_nos: ["SJ-1"], customer_name: "Toko", bobot: 1, amount: 0 }] } : [] })); });
afterEach(async () => { await act(async () => root?.unmount()); root = null; document.body.innerHTML = ""; });

const DOK = { doc_type: "invoice", source_id: "inv1", entity_id: "e1", number: "INV-1", label: "Faktur" };
const USER = { id: "u1", name: "Dewi", permissions: {} };
const LINE = { id: "l1", amount: 1000, direction: "in", description: "TRF", stmt_date: "2026-12-01", entity_id: "e1" };
const KASUS = [
  ["Kirim WhatsApp", WhatsAppModal, { open: true, doc: DOK, onClose() {} }],
  ["Tanda tangan", ESignModal, { open: true, doc: DOK, currentUser: USER, onClose() {} }],
  ["Izin kredit", CreditOverrideModal, { open: true, customer: { id: "c1", name: "Toko" }, order: { id: "so1", number: "SO-1" }, amount: 5000, onClose() {} }],
  ["Ubah pelanggan", CustomerFormModal, { open: true, editTarget: { id: "c1", name: "Toko Maju", phone: "081" }, currentUser: USER, onClose() {} }],
  ["Ajukan aturan kredit", CreditProfileRequestModal, { open: true, data: { customer_id: "c1", effective: { credit_limit: 100, limit_mode: "khusus" } }, onClose() {} }],
  ["Jadikan pelanggan", LeadConvertDialog, { lead: { id: "ld1", company: "Toko", name: "Bu", phone: "081" }, onClose() {} }],
  ["Ongkos kirim", OngkirForm, { sumber: { jenis: "pengiriman", id: "d1", number: "SJ-1" }, onClose() {} }],
  ["Rekening", BankAccountForm, { open: true, account: { id: "r1", name: "BCA", account_type: "bank", entity_id: "e1" }, onClose() {} }],
  ["Draf jurnal", JournalDraftModal, { draft: { id: "j1", payload: { date: "2026-12-01", description: "Sewa", lines: [] } }, onClose() {} }],
  ["Pemasok biaya", ExpenseVendorModal, { open: true, vendor: { id: "v1", name: "PLN" }, onClose() {} }],
  ["Templat berulang", RecurringTemplateModal, { open: true, kind: "tagihan", template: { id: "t1", name: "Sewa", lines: [] }, selectedEntity: "e1", onClose() {} }],
  ["Pemasok", SupplierFormModal, { open: true, target: { id: "s1", name: "PT Benang" }, onClose() {} }],
  ["Barang pemasok", SupplierItemFormModal, { editing: { id: "si1", supplier_sku: "X", supplier_id: "s1", product_id: "p1" }, suppliers: [], onClose() {} }],
  ["Putusan tahap", MyApprovalDecisionModal, { modal: { item: { id: "a1", stage: "design_acc", title: "Motif", number: "DSN-1" }, action: "reject" }, onClose() {} }],
  ["Harga khusus pesanan", OrderPriceRequestModal, { open: true, item: { product: { id: "p1", name: "Rayon" }, unit: "yard", quantity: 5 }, normalPrice: 100, value: { price: 90, reason: "langganan" }, onClose() {} }],
  ["Karyawan", EmployeeFormDrawer, { open: true, editEmployee: { id: "k1", name: "Sari" }, onClose() {} }],
];
async function pasang(K, props) {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<K {...props} />); }); await flush();
}
test.each(KASUS)("%s: ketikan tetap ada sesudah induknya digambar ulang", async (_n, K, props) => {
  await pasang(K, props);
  const el = isian().slice(-1)[0];
  await ketik(el, "7"); await flush();
  const n = mockGet.mock.calls.length; const nilai = el.value;
  expect(nilai).toContain("7");
  await act(async () => { root.render(<K {...salin(props)} />); }); await flush();
  expect(isian().slice(-1)[0].value).toBe(nilai);
  expect(mockGet.mock.calls.length).toBe(n);
});
test.each([["Cocokkan mutasi", ReconMatchModal], ["Catat mutasi", CatatMutasiModal]])("%s: fungsi baru dari induk tidak memuat ulang", async (_n, K) => {
  const props = { line: LINE, onClose() {}, onDone() {}, onError() {} };
  await pasang(K, props);
  const n = mockGet.mock.calls.length;
  await act(async () => { root.render(<K {...salin(props)} />); }); await flush();
  expect(mockGet.mock.calls.length).toBe(n);
});
test("barang lain dibuka: isian diisi ulang", async () => {
  await pasang(WhatsAppModal, { open: true, doc: DOK, onClose() {} });
  await act(async () => { root.render(<WhatsAppModal open doc={{ ...DOK, source_id: "inv2", number: "INV-2" }} onClose={() => {}} />); }); await flush();
  expect(isian().some((e) => e.value.includes("INV-2"))).toBe(true);
});
test("useSaatBuka menolak objek sebagai kunci", () => {
  const H = () => { useSaatBuka({ id: 1 }, () => {}); return null; };
  const diam = jest.spyOn(console, "error").mockImplementation(() => {});
  const host = document.createElement("div"); root = createRoot(host);
  expect(() => act(() => root.render(<H />))).toThrow(/kunci harus/);
  diam.mockRestore(); root = null;
});
