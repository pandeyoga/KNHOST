// PP-13 — nota debit retur beli dan uang muka ditawarkan sama di tagihan, bayar beberapa, dan kontrabon; potongan yang salah bisa ditarik.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../../../components/ConfirmHost";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
    onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
}));

/* eslint-disable import/first */
import PaySupplierModal from "../PaySupplierModal";
import { usulanPotongan } from "../potonganBayar";
import { rencanaPotonganBanyak, teksPotonganBanyak } from "../../ap/apPartyApi";
import PayManyBillsModal from "../../ap/PayManyBillsModal";
import JatuhTempoModal from "../../../purchasing/JatuhTempoModal";
import VendorBillPayments from "../../../purchasing/VendorBillPayments";
import { DeductionsSection, NaikBanner, PaymentsSection } from "../../../purchasing/contrabon/ContraBonParts";
import { rowLink } from "../../../sales_admin/workDeskApi";
import { invalidatePaymentMethods } from "../../../../config/paymentMethods";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const REK = { id: "rek_a", name: "BCA Operasional", bank_name: "BCA", account_number: "777", is_default: true };
const MET = [{ code: "transfer", name: "Transfer bank", needs_account: "bank", needs_reference: true, needs_due_date: false }];
const UM = { aktif: true, ledger: "usaha", tersedia: 1000000, ruang: 1600000, usulan: 1000000, belum_berlaku: [], ditahan: [],
  sumber: [{ jenis: "ump", id: "ump_1", nomor: "KSC/UMP-1", sisa: 1000000 }],
  nota_debit: { aktif: true, tersedia: 400000, usulan: 400000, dipakai: 400000, belum_berlaku: [], sumber: [{ id: "r1", nomor: "DN-1", sisa: 400000 }] } };
const nb = (s) => String(s || "").replace(/[  ]/g, " ");
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>{el}<ConfirmHost /></EntityScopeProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function type_(el, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush(3);
}
function route(um = UM) {
  const map = { "/payment-methods": MET, "/ap-payments/accounts": [REK], "/ap-payments/pending": null, "/supplier-prepayments/tersedia": um,
    "/contra-bons/cb1/potongan-tersedia": { ...um, toleransi: 5000 },
    "/contra-bons/cb1": { id: "cb1", number: "CB-1", supplier_name: "Pabrik S", entity_id: "ent_ksc", status: "approved", totals: { outstanding: 2000000 }, payments: [] },
    "/vendor-bills/vb1": { id: "vb1", bill_number: "VB-1", supplier_name: "Pabrik S", entity_id: "ent_ksc", status: "posted", financials: { outstanding: 2000000 } } };
  mockGet.mockImplementation((url) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    return Promise.resolve({ data: key ? map[key] : [] });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost].forEach((m) => m.mockReset());
  invalidatePaymentMethods();
  document.body.innerHTML = "";
});

test("usulan: nota debit dulu, lalu uang muka, kas mengisi sisanya", () => {
  expect(usulanPotongan(UM, 2000000)).toEqual({ nota: 400000, uangMuka: 1000000 });
  expect(usulanPotongan(UM, 2000000, 1800000)).toEqual({ nota: 200000, uangMuka: 0 });
  expect(usulanPotongan({ ...UM, aktif: false }, 2000000)).toEqual({ nota: 400000, uangMuka: 0 });
  expect(usulanPotongan(null, 1)).toEqual({ nota: 0, uangMuka: 0 });
});

test.each([["vendor_bill", "vb1", "/api/vendor-bills/vb1/pay"], ["contra_bon", "cb1", "/api/contra-bons/cb1/pay"]])(
  "%s: kas yang diusulkan = sisa dikurangi barang diretur dan uang muka", async (type, id, alamat) => {
    route();
    mockPost.mockResolvedValue({ data: { status: "paid" } });
    await mount(<PaySupplierModal target={{ type, id }} onClose={() => {}} onPaid={() => {}} />);
    expect([q("pay-supplier-nota-amount").value, q("pay-supplier-advance-amount").value, q("pay-supplier-amount").value]).toEqual(["400000", "1000000", "600000"]);
    await act(async () => { const s = q("pay-supplier-account"); s.value = "rek_a"; s.dispatchEvent(new Event("change", { bubbles: true })); });
    await click(q("pay-supplier-submit"));
    expect(nb(document.body.textContent)).toMatch(/Dipotong nota debit Rp 400\.000 \(DN-1\) dan uang muka Rp 1\.000\.000 \(KSC\/UMP-1\)/);
    await click(document.body.querySelector('[data-testid="pay-supplier-confirm-confirm"], [data-testid$="confirm-ok"]'));
    expect(mockPost.mock.calls[0][0]).toBe(alamat);
    expect(mockPost.mock.calls[0][1]).toMatchObject({ amount: 600000, potongan_nota_debit: 400000, potongan_uang_muka: 1000000 });
  });

test("nota debit diturunkan butuh alasan; yang dipegang kontrabon lain disebut nomornya", async () => {
  route({ ...UM, ditahan: [{ jenis: "uang_muka", nomor: "UMP-9", amount: 45000000, kontrabon: "CB-9", status_label: "Draf" }] });
  await mount(<PaySupplierModal target={{ type: "vendor_bill", id: "vb1" }} onClose={() => {}} />);
  expect(nb(q("pay-supplier-ditahan").textContent)).toMatch(/uang muka UMP-9 Rp 45\.000\.000 di CB-9 \(Draf\)/);
  await type_(q("pay-supplier-nota-amount"), "100000");
  expect(q("pay-supplier-reason").textContent).toBe("Tulis alasan potongan nota debit diturunkan.");
  await type_(q("pay-supplier-advance-reason"), "pemasok minta bulan depan");
  expect(q("pay-supplier-reason").textContent).not.toMatch(/alasan/);
});

test("bayar beberapa tagihan: nota debit dan uang muka dibagi berurutan", () => {
  const items = [{ bill: { bill_id: "a", outstanding: 300000 }, amount: 0 }, { bill: { bill_id: "b", outstanding: 2000000 }, amount: 0 }];
  const r = rencanaPotonganBanyak(items, { usaha: UM });
  expect(r.per).toMatchObject({ a: { potongan: 0, nomor: [], nota: 300000, nomorNota: ["DN-1"] }, b: { potongan: 1000000, nomor: ["KSC/UMP-1"], nota: 100000, nomorNota: ["DN-1"] } });
  expect(nb(teksPotonganBanyak(r))).toMatch(/nota debit Rp 400\.000 \(DN-1\) dan uang muka Rp 1\.000\.000/);
});

test("riwayat pembayaran dan kontrabon menawarkan Tarik potongan", async () => {
  await mount(<VendorBillPayments bill={{ id: "vb1", payments: [{ id: "p1", amount: 400000, method: "nota_debit:deduction", notes: "Dipotong nota debit DN-1" }] }} canVoid />);
  expect(q("vb-payment-void-p1").textContent).toContain("Tarik potongan");
  expect(q("vb-payment-p1").textContent).toContain("Dipotong nota debit DN-1");
  const onTarik = jest.fn();
  await mount(<DeductionsSection cb={{ deductions: [{ id: "d1", label: "Nota debit", amount: 400000, applied_at: "x" }, { id: "d2", label: "Denda", amount: 1, applied_at: "" }],
    deductions_ditarik: [{ id: "d0", label: "Uang muka", amount: 5, ditarik_by: "Ani", ditarik_alasan: "salah" }] }} canTarik onTarik={onTarik}
    akibatTarik={{ d1: "Bila ditarik, sisanya baru bisa dibayar sesudah kontrabon ini disetujui lagi oleh Manajer." }} />);
  expect(q("cb-akibat-tarik-d1").textContent).toMatch(/disetujui lagi oleh Manajer/);
  expect(q("cb-tarik-deduction-d2")).toBeNull();
  await click(q("cb-tarik-deduction-d1"));
  expect(onTarik).toHaveBeenCalledWith(expect.objectContaining({ id: "d1" }));
  expect(q("cb-ditarik-d0").textContent).toMatch(/salah/);
});

test("meja: tagihan yang dipegang kontrabon dibuka di kontrabonnya, biaya masuk di vouchernya", () => {
  expect(rowLink({ ref_type: "vendor_bill", ref_id: "vb1", contra_bon_id: "cb1" }, "hutang_jatuh_tempo", "finance")).toMatchObject({ view: "contra-bons", focus_type: "contra_bon", focus_id: "cb1" });
  expect(rowLink({ ref_type: "landed_cost", ref_id: "lc1", number: "LCV-1" }, "hutang_jatuh_tempo", "finance")).toMatchObject({ view: "landed-cost", focus_type: "landed_cost", focus_id: "lc1" });
});

test("ganti jatuh tempo: butuh tanggal lain dan alasan, dikirim sekali dengan kuncinya", async () => {
  mockPatch.mockResolvedValue({ data: { id: "vb1" } });
  const onSaved = jest.fn();
  await mount(<JatuhTempoModal bill={{ id: "vb1", bill_number: "VB-1", due_date: "2026-12-01" }} onClose={() => {}} onSaved={onSaved} />);
  expect(q("vb-due-save").disabled).toBe(true);
  await type_(q("vb-due-date"), "2026-12-15");
  await type_(q("vb-due-reason"), "pemasok setuju mundur");
  await click(q("vb-due-save"));
  expect(mockPatch.mock.calls[0].slice(0, 2)).toEqual(["/api/vendor-bills/vb1/jatuh-tempo", { due_date: "2026-12-15", reason: "pemasok setuju mundur" }]);
  expect(mockPatch.mock.calls[0][2].headers["Idempotency-Key"]).toBeTruthy();
  expect(onSaved).toHaveBeenCalled();
});

test.each([["vendor_bill", "vb1"], ["contra_bon", "cb1"]])("%s: kas diisi penuh → potongannya dilewati, alasannya wajib dan disebut di konfirmasi", async (type, id) => {
  route();
  mockPost.mockResolvedValue({ data: { status: "paid" } });
  await mount(<PaySupplierModal target={{ type, id }} onClose={() => {}} onPaid={() => {}} />);
  await type_(q("pay-supplier-amount"), "2000000");
  expect([q("pay-supplier-nota-amount").value, q("pay-supplier-advance-amount").value]).toEqual(["0", "0"]);
  await act(async () => { const s = q("pay-supplier-account"); s.value = "rek_a"; s.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(q("pay-supplier-submit").disabled).toBe(true);
  expect(nb(q("pay-supplier-dilewati").textContent)).toMatch(/Tidak dipotong nota debit Rp 400\.000 \(DN-1\) dan uang muka Rp 1\.000\.000 \(KSC\/UMP-1\)/);
  await type_(q("pay-supplier-advance-reason"), "pemasok minta uangnya dulu");
  await click(q("pay-supplier-submit"));
  expect(nb(q("pay-supplier-confirm-message").textContent)).toMatch(/Tidak dipotong nota debit Rp 400\.000.*Alasan: pemasok minta uangnya dulu\./);
  await click(q("pay-supplier-confirm-confirm"));
  expect(mockPost.mock.calls[0][1]).toMatchObject({ amount: 2000000, potongan_nota_debit: 0, potongan_uang_muka: 0, alasan_potongan: "pemasok minta uangnya dulu" });
});

test("rencana bayar banyak: yang dilewati satu tagihan tetapi dipakai tagihan lain tidak ditanyakan", () => {
  const a = { bill_id: "a", outstanding: 2000000 }; const b = { bill_id: "b", outstanding: 2000000 };
  const semua = rencanaPotonganBanyak([{ bill: a, amount: 2000000 }, { bill: b, amount: 2000000 }], { usaha: UM });
  expect(semua.dilewati).toEqual([{ jenis: "nota_debit", amount: 400000, nomor: "DN-1" }, { jenis: "uang_muka", amount: 1000000, nomor: "KSC/UMP-1" }]);
  const satu = rencanaPotonganBanyak([{ bill: a, amount: 2000000 }, { bill: b, amount: null }], { usaha: UM });
  expect(satu.dilewati).toBeUndefined();
  expect(satu.per.a.lewat.map((x) => x.amount)).toEqual([400000, 1000000]);
  expect(satu.per.b).toMatchObject({ kas: 600000, nota: 400000, potongan: 1000000 });
});

test("bayar banyak: kas penuh butuh satu alasan, dikirim ke tiap tagihan yang melewatinya", async () => {
  route();
  mockPost.mockResolvedValue({ data: { status: "paid", financials: { outstanding: 0 } } });
  const bill = (i) => ({ bill_id: i, bill_number: i.toUpperCase(), entity_id: "ent_ksc", outstanding: 2000000, grand_total: 2000000, payment_tolerance: 0 });
  await mount(<PayManyBillsModal supplierName="Pabrik S" entityId="ent_ksc" ptName="Sukacita" bills={[bill("vb1"), bill("vb2")]} onClose={() => {}} onDone={() => {}} />);
  const kas = (i) => q(`pay-many-amount-${i}`).querySelector("input") || q(`pay-many-amount-${i}`);
  expect([kas("vb1").value, kas("vb2").value]).toEqual(["600000", "2000000"]);
  await act(async () => { const s = q("pay-many-account"); s.value = "rek_a"; s.dispatchEvent(new Event("change", { bubbles: true })); });
  await type_(kas("vb1"), "2000000");
  expect(kas("vb2").value).toBe("600000");   // potongannya pindah ke tagihan berikutnya: belum ada yang dilewati
  expect(q("pay-many-dilewati")).toBeNull();
  await type_(kas("vb2"), "2000000");
  expect(nb(q("pay-many-dilewati").textContent)).toMatch(/Tidak dipotong nota debit Rp 400\.000 \(DN-1\) dan uang muka Rp 1\.000\.000/);
  expect(q("pay-many-submit").disabled).toBe(true);
  await type_(q("pay-many-alasan"), "pemasok minta uangnya dulu");
  await click(q("pay-many-submit"));
  expect(nb(q("pay-many-confirm-message").textContent)).toMatch(/Tidak dipotong.*Alasan: pemasok minta uangnya dulu\./);
  await click(q("pay-many-confirm-confirm"));
  expect(mockPost.mock.calls.map(([, b]) => b.alasan_potongan)).toEqual(["pemasok minta uangnya dulu", "pemasok minta uangnya dulu"]);
});

test("riwayat menyebut potongan yang dilewati; kontrabon yang nilainya naik menyebut perlu disetujui lagi", async () => {
  const lewat = { potongan_dilewati: [{ jenis: "nota_debit", amount: 400000, nomor: "DN-1" }], alasan_dilewati: "bulan depan saja" };
  await mount(<VendorBillPayments bill={{ id: "vb1", payments: [{ id: "p1", amount: 2000000, method: "transfer", ...lewat }] }} />);
  expect(nb(q("vb-payment-dilewati-p1").textContent)).toBe("Tidak dipotong nota debit Rp 400.000 (DN-1). Alasan: bulan depan saja.");
  await mount(<PaymentsSection cb={{ payments: [{ id: "p2", amount: 1, method: "transfer", ...lewat }] }} />);
  expect(q("cb-payment-dilewati-p2").textContent).toMatch(/bulan depan saja/);
  await mount(<NaikBanner cb={{ naik_sesudah_disetujui: { approved_net: 554000, net_sekarang: 1554000, sebab: "Uang muka UMP-1 ditarik", oleh: "Ani" } }} />);
  expect(nb(q("cb-naik-banner").textContent)).toMatch(/dari Rp 554\.000 yang disetujui menjadi Rp 1\.554\.000/);
});
