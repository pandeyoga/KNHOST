// G4-C T10 (VB-2) — layar tagihan biaya: pop-up Buat tagihan biaya (jumlah baris, PPN ≤ DPP × tarif, Idempotency-Key,
// konfirmasi menyebut nominal & PT, mati di "Semua PT", catatan batas dari `/expense-bills/meta`) dan rincian tagihan
// biaya (uraian + akun beban, tanpa kolom PO; tombol menurut izin `expense_bill.*`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";
import AppNavContext from "../../../context/AppNavContext";
import ExpenseBillModal, { catatanBatas, hitungTagihan } from "../ExpenseBillModal";
import VendorBillDetailPanel from "../VendorBillDetailPanel";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
const mockAsk = jest.fn();
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockAsk(...a),
  askReason: () => Promise.resolve(null), REASON_MIN_LENGTH: 5 }));
// Rincian tagihan memuat bagian lain (aksi dokumen, jejak, pembayaran) — di luar uji ini.
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../documents/trace/DocRefsPanel", () => () => null);
jest.mock("../GrnDocVariance", () => () => <div data-testid="grn-variance-mock" />);
jest.mock("../VendorBillPayments", () => () => null);
jest.mock("../../../components/AskKnButton", () => ({ AskKnButton: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await flush();
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset(); mockAsk.mockReset();
});
const ubah = async (el, v) => act(async () => {
  const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); };

const ENTS = [{ id: "ent_ksc", short_name: "KSC", name: "PT Kain Sejahtera" }];
const META = { entity_id: "ent_ksc", aktif: true, wajib_lampiran: false, ppn_rate: 12, ppn_efektif: 11,
  kontrol: { min_orang: "1", batas_nominal: 1000000 },
  akun_beban: [{ code: "6-4100", name: "Beban ATK" }, { code: "6-4500", name: "Beban Kurir" }],
  pemasok: [{ id: "sup_k", code: "SUP-00042", name: "Kurir Kilat", default_expense_account_code: "6-4500", payment_term_code: "" }] };
const wrap = (el, selectedEntity = "ent_ksc") => (
  <AppNavContext.Provider value={{ openDocument: () => {}, openSupplierCard: () => {}, cardsEnabled: false }}>
    <EntityScopeProvider selectedEntity={selectedEntity} entities={ENTS}>{el}</EntityScopeProvider>
  </AppNavContext.Provider>
);

test("hitungan: DPP = Σ baris, PPN paling banyak ⌈DPP × tarif⌉ rupiah penuh, total = DPP + PPN", () => {
  const h = hitungTagihan([{ amount: "400000" }, { amount: "300000,5" }], "ppn", "77000", 11);
  expect(h).toEqual({ dpp: 700000.5, batasPpn: 77001, ppn: 77000, total: 777000.5 });
  expect(hitungTagihan([{ amount: "100" }], "non_ppn", "11", 11).total).toBe(100);
  expect(catatanBatas({ min_orang: "1", batas_nominal: 1000000 })).toContain("Sampai Rp 1.000.000");
  expect(catatanBatas({ min_orang: "2", batas_nominal: 1000000 })).toContain("Setiap tagihan biaya disetujui orang lain");
});

test("buat tagihan biaya: jumlah, PPN, konfirmasi nominal & PT, Idempotency-Key", async () => {
  mockGet.mockResolvedValue({ data: META });
  mockPost.mockResolvedValue({ data: { id: "eb1", bill_number: "VB-00009" } });
  let pesan = null;
  mockAsk.mockImplementation((opts) => { pesan = opts; return Promise.resolve(true); });
  const onCreated = jest.fn();
  await mount(wrap(<ExpenseBillModal open selectedEntity="ent_ksc" onClose={() => {}} onCreated={onCreated} />));
  expect(mockGet).toHaveBeenCalledWith("/api/expense-bills/meta");
  expect(teks(q("expense-bill-batas"))).toContain("Sampai Rp 1.000.000 langsung dicatat sebagai hutang");
  await ubah(q("expense-bill-vendor"), "sup_k");
  expect(q("expense-bill-line-akun-0").value).toBe("6-4500");          // akun beban bawaan pemasok
  await ubah(q("expense-bill-line-desc-0"), "Kurir dokumen");
  await ubah(q("expense-bill-line-amount-0"), "300000");
  await klik(q("expense-bill-line-add"));
  await ubah(q("expense-bill-line-desc-1"), "Kertas & tinta");
  await ubah(q("expense-bill-line-akun-1"), "6-4100");
  await ubah(q("expense-bill-line-amount-1"), "400000");
  expect(teks(q("expense-bill-dpp"))).toContain("Rp 700.000");
  await ubah(q("expense-bill-tax"), "ppn");
  expect(q("expense-bill-ppn").value).toBe("77000");                    // saran ⌈DPP × 11%⌉
  expect(teks(q("expense-bill-total"))).toContain("Rp 777.000");
  await klik(q("expense-bill-save"));
  await flush();
  expect(mockAsk).toHaveBeenCalledTimes(1);
  const host = document.createElement("div");
  await act(async () => { createRoot(host).render(pesan.message); });
  expect(host.textContent).toContain("Rp 777.000");
  expect(host.textContent).toContain("PT Kain Sejahtera");
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body, config] = mockPost.mock.calls[0];
  expect(url).toBe("/api/expense-bills");
  expect(body).toMatchObject({ vendor_id: "sup_k", tax_mode: "ppn", ppn_amount: 77000, lines: [
    { description: "Kurir dokumen", expense_account_code: "6-4500", amount: 300000 },
    { description: "Kertas & tinta", expense_account_code: "6-4100", amount: 400000 }] });
  expect(config.headers["Idempotency-Key"]).toMatch(/^ebnew-/);
  expect(onCreated).toHaveBeenCalledWith({ id: "eb1", bill_number: "VB-00009" }, expect.stringContaining("VB-00009"));
});

test("PPN di atas batas → ditolak di layar tanpa kirim", async () => {
  mockGet.mockResolvedValue({ data: META });
  await mount(wrap(<ExpenseBillModal open selectedEntity="ent_ksc" vendorId="sup_k" onClose={() => {}} />));
  await ubah(q("expense-bill-line-desc-0"), "Kurir");
  await ubah(q("expense-bill-line-akun-0"), "6-4500");
  await ubah(q("expense-bill-line-amount-0"), "100000");
  await ubah(q("expense-bill-tax"), "ppn");
  await ubah(q("expense-bill-ppn"), "12000");
  await klik(q("expense-bill-save"));
  expect(document.body.textContent).toContain("paling banyak Rp 11.000");
  expect(mockAsk).not.toHaveBeenCalled();
  expect(mockPost).not.toHaveBeenCalled();
});

test("Semua PT → tombol simpan mati, isian tidak dimuat", async () => {
  await mount(wrap(<ExpenseBillModal open selectedEntity="all" onClose={() => {}} />, "all"));
  expect(teks(q("expense-bill-mati"))).toContain("Pilih satu PT dulu");
  expect(q("expense-bill-save").disabled).toBe(true);
  expect(mockGet).not.toHaveBeenCalled();
});

test("PT belum memakai tagihan biaya → disebut, simpan mati", async () => {
  mockGet.mockResolvedValue({ data: { ...META, aktif: false } });
  await mount(wrap(<ExpenseBillModal open selectedEntity="ent_ksc" onClose={() => {}} />));
  expect(teks(q("expense-bill-mati"))).toContain("belum dipakai di PT ini");
  expect(q("expense-bill-save").disabled).toBe(true);
});

const TAGIHAN = { id: "eb1", bill_number: "VB-00009", bill_type: "expense", ap_ledger: "biaya", status: "draft",
  supplier_id: "sup_k", supplier_name: "Kurir Kilat", entity_id: "ent_ksc", po_id: "", po_number: "",
  supplier_invoice_no: "INV-9", dpp: 700000, ppn_amount: 77000, grand_total: 777000, match_status: "not_applicable",
  items: [{ line_no: 1, description: "Kurir dokumen", expense_account_code: "6-4500", expense_account_name: "Beban Kurir",
    line_total: 300000 }, { line_no: 2, description: "Kertas & tinta", expense_account_code: "6-4100",
    expense_account_name: "Beban ATK", line_total: 400000 }],
  attachments: [{ id: "att1", filename: "faktur.pdf", content_type: "application/pdf" }],
  financials: { grand_total: 777000, amount_paid: 0, outstanding: 777000 } };

test("rincian tagihan biaya: uraian & akun, tanpa kolom PO; Ajukan untuk pemegang expense_bill.update", async () => {
  await mount(wrap(<VendorBillDetailPanel bill={TAGIHAN} canApprove={false}
    currentUser={{ id: "u1", permissions: { expense_bill: ["view", "update"] } }} onClose={() => {}} />));
  const lines = teks(q("eb-detail-lines"));
  expect(lines).toContain("Uraian");
  expect(lines).toContain("Kurir dokumen");
  expect(lines).toContain("6-4500 · Beban Kurir");
  expect(lines).toContain("Rp 777.000");
  expect(document.body.textContent).not.toContain("Harga PO");
  expect(q("grn-variance-mock")).toBeNull();
  expect(q("vb-detail-match")).toBeNull();
  expect(teks(q("vb-detail-subtitle"))).toContain("Tagihan biaya (pemasok non-produk)");
  expect(teks(q("eb-detail-attachments"))).toContain("Lampiran faktur (1)");
  expect(q("eb-attachment-upload")).toBeTruthy();
  expect(teks(q("vb-action-submit"))).toBe("Ajukan");
});

test("rincian tagihan biaya: izin tagihan pemasok saja → tanpa tombol ubah/ajukan", async () => {
  await mount(wrap(<VendorBillDetailPanel bill={TAGIHAN} canApprove={false}
    currentUser={{ id: "u1", permissions: { vendor_bill: ["view", "update", "pay"] } }} onClose={() => {}} />));
  expect(q("vb-action-submit")).toBeNull();
  expect(q("vb-action-cancel")).toBeNull();
  expect(q("eb-attachment-upload")).toBeNull();
});
