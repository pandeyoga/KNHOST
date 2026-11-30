// G5-A (Kartu Bagian 2) — layar: posisi bersih di kepala kartu pelanggan & pemasok, rekening koran gabungan pelanggan
// (Tampilan: Gabungan | Piutang saja) dan rekening koran pemasok, tombol "Terima titipan" (E6: kwitansi `jadikan_titipan`;
// transfer oleh bukan pemutus → Lapor titipan), titipan per PT di bagian Pembayaran + tanda "Belum/Sudah disetor",
// panel meja untuk laporan titipan (tanpa pesanan), satu kartu pemasok produk/non-produk.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
}));
jest.mock("../finance/payments/paymentApi", () => ({
  assessVariance: () => Promise.resolve({ direction: "none" }),
  directionMeta: () => ({ label: "", bg: "", fg: "" }), varianceMeta: () => Promise.resolve({ reasons: [] }),
  varianceKindMeta: () => ({ label: "", bg: "", fg: "" }),
}));
jest.mock("../documents/RecordDetailModal", () => () => null);
jest.mock("../purchasing/SupplierPriceList", () => () => null);
jest.mock("../purchasing/SupplierScorecard", () => () => null);
jest.mock("../finance/payments/PaySupplierModal", () => () => null);
jest.mock("../desks/DeskDocPanel", () => () => <div data-testid="stub-desk-doc" />);

/* eslint-disable import/first */
import ReceivePaymentModal, { TEKS_LAPORAN_TITIPAN_DULU, TEKS_LAPOR_TITIPAN, laporanTitipanCocok, receiptBody,
  teksTitipanMenunggu, titipanSiap } from "../finance/payments/ReceivePaymentModal";
import CustomerStatementTab from "../crm/CustomerStatementTab";
import { CustomerCardHead, CustomerPaymentsSection } from "../crm/CustomerCardSections";
import Supplier360Panel from "../purchasing/Supplier360Panel";
import PayReportQueuePanel from "../desks/PayReportQueuePanel";
import { terimaPreviewText } from "../orders/payReport/PayReportList";
import { invalidatePaymentMethods } from "../../config/paymentMethods";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" },
  { id: "ent_kanda", short_name: "Kanda", legal_name: "CV Kanda" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el, entity = "ent_ksc") {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<AppNavProvider role="admin"><EntityScopeProvider selectedEntity={entity} entities={ENT} canSwitch>
      {el}<ConfirmHost /></EntityScopeProvider></AppNavProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pick(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function ketik(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}
function routeGet(map) {
  mockGet.mockImplementation((url, cfg) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    const v = key ? map[key] : [];
    return Promise.resolve({ data: typeof v === "function" ? v(cfg, url) : v });
  });
}
const panggil = (part) => mockGet.mock.calls.filter(([u]) => u.includes(part));
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost].forEach((m) => m.mockReset());
  invalidatePaymentMethods();
  document.body.innerHTML = "";
  window.sessionStorage.clear();
});

const M = (code, name, need = "bank") => ({ code, name, needs_account: need, needs_reference: false, needs_due_date: false });
const MASUK = [M("transfer", "Transfer bank"), M("cash", "Tunai", "kas")];
const REK = { id: "rek_t", name: "BCA KSC", account_type: "bank", cash_type: "kas_besar", entity_id: "ent_ksc", is_active: true,
  is_default: true };
const NET1 = { single_entity: true, entity_id: "ent_ksc", by_entity: [{ entity_id: "ent_ksc", label: "Sukacita", piutang: 200000,
  uang_muka_pesanan: 150000, titipan: 100000, saldo_kredit: 0, titipan_total: 250000, bersih: -50000, overdue: 0,
  kalimat: "Titipan pelanggan lebih besar Rp 50.000." }] };

// ── Kepala kartu pelanggan ─────────────────────────────────────────────────────────────────────────────────────────
test("kepala kartu pelanggan: Posisi bersih + kalimat + rincian; diklik membuka rekening koran", async () => {
  routeGet({ "/exposure": { rows: [] }, "/balance": { overdue_amount: 0 }, "/net-position": NET1 });
  const buka = jest.fn();
  await mount(<CustomerCardHead customer={{ id: "c1", entity_id: "ent_ksc" }} selectedEntity="ent_ksc" onOpenStatement={buka} />);
  expect(panggil("/net-position")[0][1].params).toEqual({ entity_id: "ent_ksc" });
  const kartu = q("customer-card-net");
  expect(norm(kartu.textContent)).toContain("Posisi bersih");
  expect(norm(kartu.textContent)).toContain("-Rp");
  expect(norm(kartu.textContent)).toContain("Titipan pelanggan lebih besar Rp 50.000.");
  expect(norm(q("customer-card-net-parts").textContent)).toMatch(/Piutang Rp\s?200\.000 − uang muka pesanan Rp\s?150\.000/);
  await click(kartu);
  expect(buka).toHaveBeenCalled();
});

test("kepala kartu pelanggan Semua PT: posisi bersih per PT tanpa dijumlah", async () => {
  routeGet({ "/exposure": { rows: [] }, "/balance": {}, "/net-position": { single_entity: false, entity_id: "all", by_entity: [
    { ...NET1.by_entity[0] }, { entity_id: "ent_kanda", label: "Kanda", bersih: -70000, kalimat: "Titipan pelanggan lebih besar Rp 70.000." }] } });
  await mount(<CustomerCardHead customer={{ id: "c1", entity_id: "ent_ksc" }} selectedEntity="all" entityLabel="Sukacita" />, "all");
  expect(panggil("/net-position")[0][1].params).toEqual({});
  const daftar = norm(q("customer-card-net-per-pt").textContent);
  expect(daftar).toContain("PT Sukacita");
  expect(daftar).toContain("PT Kanda");
  expect(daftar).toContain("tidak dijumlah lintas PT");
});

// ── Rekening koran gabungan ───────────────────────────────────────────────────────────────────────────────────────
const RK = { customer: { id: "c1" }, entity: { id: "ent_ksc", legal_name: "PT Kain Suka Cita" }, from: "2026-01-01", to: "2026-11-30",
  opening: { piutang: 0, titipan: 0, bersih: 0 }, closing: { piutang: 200000, titipan: 100000, bersih: 100000 },
  rows: [{ date: "2026-11-30", doc_label: "Kwitansi", doc_number: "AR-1", doc_id: "arc1", trace_type: "ar_receipt",
    description: "Titipan", piutang: 0, titipan: 200000, bersih: -200000, je_id: "je1", je_number: "JE-1" }],
  penalties: { opening_balance: 0, rows: [], closing_balance: 0 }, note: "Posisi bersih = piutang − titipan" };

test("rekening koran kartu: bawaan Gabungan (Piutang · Titipan & kredit · Posisi bersih), bisa pindah ke Piutang saja", async () => {
  routeGet({ "/statement/combined": RK, "/statement": { rows: [], opening_balance: 0, closing_balance: 0, from: "2026-01-01",
    to: "2026-11-30", penalties: { rows: [], opening_balance: 0, closing_balance: 0 } } });
  await mount(<CustomerStatementTab customer={{ id: "c1", entity_id: "ent_ksc" }} currentUser={{ permissions: {} }}
    selectedEntity="ent_ksc" bawaan="gabungan" />);
  expect(panggil("/statement/combined")).toHaveLength(1);
  const kepala = [...q("customer-statement-combined").querySelectorAll("thead th")].map((t) => t.textContent);
  expect(kepala).toEqual(["Tanggal", "Dokumen", "Keterangan", "Piutang", "Titipan & kredit", "Posisi bersih"]);
  expect(norm(q("customer-statement-combined-closing").textContent)).toMatch(/Rp\s?100\.000$/);
  await pick(q("customer-statement-view"), "piutang");
  expect(mockGet.mock.calls.some(([u]) => u.endsWith("/customers/c1/statement"))).toBe(true);
  expect(q("customer-statement-table")).not.toBeNull();
});

test("rekening koran tanpa prop bawaan tetap Piutang saja (rincian piutang)", async () => {
  routeGet({ "/statement": { rows: [], opening_balance: 0, closing_balance: 0, from: "2026-01-01", to: "2026-11-30",
    penalties: { rows: [], opening_balance: 0, closing_balance: 0 } } });
  await mount(<CustomerStatementTab customer={{ id: "c1", entity_id: "ent_ksc" }} currentUser={{ permissions: {} }} selectedEntity="ent_ksc" />);
  expect(panggil("/statement/combined")).toHaveLength(0);
  expect(q("customer-statement-view").value).toBe("piutang");
});

// ── Terima titipan ────────────────────────────────────────────────────────────────────────────────────────────────
const formDasar = (mode = "kas_langsung") => ({
  "/payment-methods": MASUK, "/ar-receipts/open-orders": [{ order_id: "so1", number: "SO-1", outstanding: 500000 }],
  "/ar-receipts/deposit": { deposit_balance: 90000 }, "/bank-accounts/receiving": [REK],
  "/settings/effective": { payment: { wajib_nomor_referensi: false } }, "/cash-holdings/me/summary": { mode } });

test("Terima titipan (pemutus): tanpa tagihan & titipan lama; isi permintaan jadikan_titipan, tanpa alokasi", async () => {
  routeGet(formDasar());
  mockPost.mockResolvedValue({ data: { id: "arc_9", number: "AR-9", amount: 300000, unapplied_amount: 300000 } });
  const done = jest.fn();
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko C" titipanMode canDecide onClose={() => {}} onDone={done} />);
  expect(panggil("/ar-receipts/open-orders")).toHaveLength(0);
  expect(q("ar-receipt-use-deposit")).toBeNull();
  expect(q("ar-receipt-mode")).toBeNull();
  expect(norm(q("ar-receipt-titipan-note").textContent)).toContain("Seluruh uang menjadi titipan pelanggan di Sukacita");
  await ketik(q("ar-receipt-amount"), "300000");
  await click(q("ar-receipt-submit"));
  expect(norm(q("ar-receipt-confirm-message").textContent)).toContain("Seluruh uang menjadi titipan pelanggan di Sukacita.");
  await click(q("ar-receipt-confirm-confirm"));
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/ar-receipts");
  expect(body).toMatchObject({ jadikan_titipan: true, amount: 300000, use_deposit_amount: 0 });
  expect(body.allocations).toBeUndefined();
  expect(done.mock.calls[0][0]).toContain("Titipan AR-9");
});

test("Terima titipan transfer oleh bukan pemutus: simpan mati beralasan + Lapor titipan", async () => {
  routeGet(formDasar());
  const lapor = jest.fn();
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko C" titipanMode canDecide={false}
    onLaporTitipan={lapor} onClose={() => {}} onDone={() => {}} />);
  await ketik(q("ar-receipt-amount"), "200000");
  expect(q("ar-receipt-submit").disabled).toBe(true);
  expect(q("ar-receipt-reason").textContent).toBe(TEKS_LAPOR_TITIPAN);
  await click(q("ar-receipt-lapor-titipan"));
  expect(lapor).toHaveBeenCalledWith(expect.objectContaining({ amount: 200000, method: "transfer" }));
  await pick(q("ar-receipt-method"), "cash");            // tunai: D1 berlaku, boleh dicatat
  expect(q("ar-receipt-lapor-titipan")).toBeNull();
});

test("receiptBody: bendera titipan hanya bila diminta", () => {
  expect(receiptBody({ customerId: "c", amount: 1, method: "transfer", date: "2026-11-30" }).jadikan_titipan).toBeUndefined();
  expect(receiptBody({ customerId: "c", amount: 1, method: "transfer", date: "2026-11-30", jadikanTitipan: true }).jadikan_titipan)
    .toBe(true);
});

// ── Pembayaran: titipan per PT + tanda setor ──────────────────────────────────────────────────────────────────────
test("bagian Pembayaran: titipan dibaca per PT; kwitansi titipan berlabel + Belum disetor", async () => {
  routeGet({ "/ar-receipts/deposit": { entity_id: "ent_ksc", deposit_balance: 100000, by_entity: [] },
    "/store-credit/ledger": [],
    "/ar-receipts": { items: [{ id: "r1", number: "AR-1", status: "posted", amount: 150000, receipt_date: "2026-11-30",
      method: "cash", jadikan_titipan: true, setor: "belum_disetor" }], total: 1 } });
  await mount(<CustomerPaymentsSection customerId="c1" selectedEntity="ent_ksc" />);
  expect(panggil("/ar-receipts/deposit")[0][1].params).toEqual({ customer_id: "c1", entity_id: "ent_ksc" });
  expect(norm(q("customer-card-deposit-amount").textContent)).toMatch(/Rp\s?100\.000/);
  expect(q("customer-card-receipt-titipan-r1").textContent).toBe("Titipan (tanpa pesanan)");
  expect(norm(q("customer-card-receipt-setor-r1").textContent)).toBe("Belum disetor");
});

// ── G5-A R1 (T2 I-1): titipan siap pakai vs menunggu kepastian ────────────────────────────────────────────────────
test("titipanSiap: respons baru dipecah; respons lama tanpa deposit_ready = seluruh titipan siap", () => {
  expect(titipanSiap({ deposit_balance: 150000, deposit_ready: 50000, deposit_pending: 100000,
    pending: [{ sebab: "tunai belum disetor" }, { sebab: "giro belum cair" }, { sebab: "tunai belum disetor" }] }))
    .toEqual({ siap: 50000, menunggu: 100000, sebab: ["tunai belum disetor", "giro belum cair"] });
  expect(titipanSiap({ deposit_balance: 80000 })).toEqual({ siap: 80000, menunggu: 0, sebab: [] });
  expect(teksTitipanMenunggu({ menunggu: 0 })).toBe("");
  expect(norm(teksTitipanMenunggu({ menunggu: 100000, sebab: ["tunai belum disetor"] })))
    .toMatch(/^Rp\s?100\.000 titipan menunggu kepastian \(tunai belum disetor\) — belum bisa dipakai/);
});

test("bagian Pembayaran: titipan menunggu kepastian ditulis terpisah dari yang siap pakai", async () => {
  routeGet({ "/ar-receipts/deposit": { entity_id: "ent_ksc", deposit_balance: 150000, deposit_ready: 50000,
    deposit_pending: 100000, pending: [{ sebab: "tunai belum disetor", amount: 100000 }], by_entity: [] },
    "/store-credit/ledger": [], "/ar-receipts": { items: [], total: 0 } });
  await mount(<CustomerPaymentsSection customerId="c1" selectedEntity="ent_ksc" />);
  expect(norm(q("customer-card-deposit-amount").textContent)).toMatch(/Rp\s?150\.000/);
  const t = norm(q("customer-card-deposit-pending").textContent);
  expect(t).toMatch(/^Siap pakai Rp\s?50\.000\./);
  expect(t).toMatch(/Rp\s?100\.000 titipan menunggu kepastian \(tunai belum disetor\)/);
});

test("form kwitansi: hanya titipan siap pakai yang bisa dipakai; yang menunggu kepastian ditulis tanpa centang", async () => {
  routeGet({ ...formDasar(), "/ar-receipts/deposit": { entity_id: "ent_ksc", deposit_balance: 100000, deposit_ready: 0,
    deposit_pending: 100000, pending: [{ sebab: "giro belum cair", amount: 100000 }] } });
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko C" onClose={() => {}} onDone={() => {}} />);
  expect(q("ar-receipt-use-deposit")).toBeNull();
  expect(norm(q("ar-receipt-deposit-pending").textContent)).toMatch(/Rp\s?100\.000 titipan menunggu kepastian \(giro belum cair\)/);
});

test("form kwitansi: centang titipan menyebut yang siap pakai saja", async () => {
  routeGet({ ...formDasar(), "/ar-receipts/deposit": { entity_id: "ent_ksc", deposit_balance: 100000, deposit_ready: 30000,
    deposit_pending: 70000, pending: [{ sebab: "tunai belum disetor", amount: 70000 }] } });
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko C" onClose={() => {}} onDone={() => {}} />);
  expect(norm(q("ar-receipt-deposit-box").textContent)).toMatch(/Pakai titipan \(siap pakai Rp\s?30\.000\)/);
  await click(q("ar-receipt-use-deposit"));
  expect(q("ar-receipt-deposit-amount").value.replace(/\D/g, "")).toBe("30000");
});

test("kwitansi dari mutasi: Lapor titipan menunggu bernominal sama → Terima bersama mutasi, tanpa alokasi", async () => {
  const LT = [{ id: "lb1", number: "LB-1", jenis: "titipan", status: "menunggu", amount: 200000, method: "transfer",
    transfer_date: "2026-11-29" }, { id: "lb2", number: "LB-2", jenis: "titipan", status: "menunggu", amount: 50000 },
  { id: "lb3", number: "LB-3", jenis: "", status: "menunggu", amount: 200000 }];
  expect(laporanTitipanCocok(LT, ["lb1", "lb3"]).map((r) => r.id)).toEqual(["lb1"]);   // hanya titipan menunggu
  // G5-A R2 — cocok menurut server (toleransi & jendela tanggal pengaturan), bukan Rp 1 tertanam di layar
  routeGet({ ...formDasar(), "/customers/c1/payment-reports": { items: LT, bisa_putuskan: true, cocok_ids: ["lb1"] } });
  mockPost.mockResolvedValue({ data: { receipt: { id: "arc_7", number: "AR-7", amount: 200000 }, released_order_ids: [] } });
  const done = jest.fn();
  await mount(<ReceivePaymentModal customerId="c1" customerName="Toko C" bankLineId="ln1" amountHint={200000}
    onClose={() => {}} onDone={done} />);
  expect(norm(q("ar-receipt-line-titipan").textContent)).toContain("LB-1");
  expect(panggil("/customers/c1/payment-reports")[0][1].params).toMatchObject({ cocok_nominal: 200000 });
  expect(panggil("/customers/c1/payment-reports")[0][1].params.cocok_tanggal).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  // G5-A R2 (Q5) — menuntun menerima laporan yang sah dulu, bukan "tolak bila bukan"
  expect(q("ar-receipt-line-titipan-help").textContent).toBe(TEKS_LAPORAN_TITIPAN_DULU);
  expect(TEKS_LAPORAN_TITIPAN_DULU).toContain("Terima laporan itu dulu bila uangnya sah");
  expect(TEKS_LAPORAN_TITIPAN_DULU.toLowerCase()).not.toContain("tolak bila bukan");
  expect(q("ar-receipt-line-titipan-terima-lb2")).toBeNull();
  await click(q("ar-receipt-line-titipan-terima-lb1"));
  await click(q("ar-receipt-line-titipan-confirm-confirm"));
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/ln1/receipt");
  expect(body).toEqual({ customer_id: "c1", amount: 200000, method: "transfer", payment_report_id: "lb1" });
  expect(done.mock.calls[0][0]).toContain("Laporan titipan LB-1 diterima dengan mutasi bank — kwitansi AR-7");
});

test("kepala kartu: posisi bersih menyebut titipan siap pakai vs menunggu kepastian", async () => {
  const net = { ...NET1, by_entity: [{ ...NET1.by_entity[0], titipan_siap: 40000, titipan_menunggu: 60000 }] };
  routeGet({ "/exposure": { rows: [] }, "/balance": { overdue_amount: 0 }, "/net-position": net });
  await mount(<CustomerCardHead customer={{ id: "c1", entity_id: "ent_ksc" }} selectedEntity="ent_ksc" />);
  expect(norm(q("customer-card-net-pending").textContent))
    .toMatch(/Titipan siap pakai Rp\s?40\.000 · menunggu kepastian Rp\s?60\.000/);
});

// ── Meja: laporan titipan ─────────────────────────────────────────────────────────────────────────────────────────
test("panel meja laporan titipan: dimuat per pelanggan, tanpa pratinjau pesanan; pratinjau Terima menyebut titipan", async () => {
  const rep = { id: "lb1", number: "LB-1", status: "menunggu", jenis: "titipan", amount: 200000, account_name: "BCA KSC",
    customer_id: "c1", order_id: "", order_number: "", attachments: [], attachment_count: 0, pt_nama: "Sukacita" };
  routeGet({ "/customers/c1/payment-reports": { items: [rep], bisa_putuskan: true } });
  await mount(<PayReportQueuePanel row={{ ref_id: "lb1", jenis: "titipan", customer_id: "c1", order_id: "", entity_id: "ent_ksc" }}
    queue={{ id: "lapor_bayar" }} currentUser={{ permissions: { payment_report: ["decide"] } }} />);
  expect(panggil("/customers/c1/payment-reports")).toHaveLength(1);
  expect(panggil("/sales-orders/")).toHaveLength(0);
  expect(q("stub-desk-doc")).toBeNull();
  expect(q("desk-payreport-titipan")).not.toBeNull();
  expect(terimaPreviewText(rep)).toMatch(/ke rekening BCA KSC akan diterbitkan sebagai titipan pelanggan \(tanpa pesanan\) di Sukacita\. Lanjutkan\?$/);
});

// ── Kartu pemasok ─────────────────────────────────────────────────────────────────────────────────────────────────
const SUP = (kind = "produk", sec = ["ringkasan", "tagihan", "pembayaran", "rekening_koran", "lainnya"]) => ({
  id: "s1", name: "Pemasok S", code: "S1", entity_id: "ent_ksc", status: "active", vendor_kind: kind, sections_allowed: sec,
  counts: {}, documents: [], price_history: [], purchase_orders: [], returns: [],
  payables: { single_entity: true, entity_id: "ent_ksc", outstanding: 300000, due_soon: 0, advance: 200000, due_soon_days: 7,
    by_entity: [] } });
const NETS = { single_entity: true, entity_id: "ent_ksc", by_entity: [{ entity_id: "ent_ksc", label: "Sukacita", hutang: 300000,
  nota_debit: 0, uang_muka: 200000, potongan: 200000, bersih: 100000, overdue: 50000, kalimat: "Kita masih harus membayar Rp 100.000." }] };
const RKS = { supplier: { id: "s1" }, entity: { id: "ent_ksc", legal_name: "PT Kain Suka Cita" }, from: "2026-01-01", to: "2026-11-30",
  opening: { hutang: 0, uang_muka: 0, bersih: 0 }, closing: { hutang: 300000, uang_muka: 200000, bersih: 100000 }, rows: [],
  note: "Posisi bersih = hutang − uang muka" };

test("kartu pemasok: Posisi bersih di kepala → bagian Rekening koran (Hutang · Uang muka · Posisi bersih)", async () => {
  routeGet({ "/suppliers/s1/360": SUP(), "/suppliers/s1/net-position": NETS, "/suppliers/s1/statement": RKS, "/card/": { items: [], total: 0 } });
  await mount(<Supplier360Panel variant="card" supplierId="s1" selectedEntity="ent_ksc"
    currentUser={{ permissions: { vendor_bill: ["view"], supplier: ["view"] } }} />);
  const kartu = q("supplier-card-net");
  expect(norm(kartu.textContent)).toContain("Kita masih harus membayar Rp 100.000.");
  expect(norm(q("supplier-card-payable").textContent)).toMatch(/lewat jatuh tempo Rp\s?50\.000/);
  await click(kartu);
  expect(panggil("/suppliers/s1/statement")).toHaveLength(1);
  expect([...q("supplier-statement-table").querySelectorAll("thead th")].map((t) => t.textContent))
    .toEqual(["Tanggal", "Dokumen", "Keterangan", "Hutang", "Uang muka", "Posisi bersih"]);
});

test("kartu pemasok non-produk: jenis tertulis di kepala; bagian mengikuti server", async () => {
  routeGet({ "/suppliers/s1/360": SUP("non_produk"), "/suppliers/s1/net-position": NETS, "/card/": { items: [], total: 0 } });
  await mount(<Supplier360Panel variant="card" supplierId="s1" selectedEntity="ent_ksc"
    currentUser={{ permissions: { vendor_bill: ["view"], supplier: ["view"] } }} />);
  expect(q("supplier-360-kind").textContent).toContain("Vendor non-produk");
  expect(q("supplier-360-tab-retur")).toBeNull();
  expect(q("supplier-360-tab-rekening_koran")).not.toBeNull();
});
