// G5 perbaikan akhir (T5 M2, ruling pemimpin) — Bayar banyak menyebut potongan uang muka yang akan diterapkan server
// (nominal + nomor UMP) dari pratinjau server yang sama dengan form Bayar, dan mengirimnya apa adanya per tagihan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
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
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: jest.fn(), askReason: jest.fn(), askText: jest.fn(), askChoice: jest.fn(), default: {},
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

/* eslint-disable import/first */
import { askConfirm } from "../../services/confirmService";
import PayManyBillsModal, { TEKS_PRATINJAU_GAGAL } from "../finance/ap/PayManyBillsModal";
import { payBodyFor, rencanaPotonganBanyak, teksPotonganBanyak } from "../finance/ap/apPartyApi";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const nbsp = (s) => String(s || "").replace(/\u00a0/g, " ");
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<AppNavProvider role="finance"><EntityScopeProvider selectedEntity="ent_ksc" entities={ENT} canSwitch>
      {el}</EntityScopeProvider></AppNavProvider>);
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
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost, askConfirm].forEach((m) => m.mockReset());
  document.body.innerHTML = "";
});

const B1 = { bill_id: "vb1", bill_number: "VB-1", entity_id: "ent_ksc", outstanding: 1500000, grand_total: 1500000,
  ap_ledger: "usaha", due_date: "2026-12-01" };
const B2 = { ...B1, bill_id: "vb2", bill_number: "VB-2", outstanding: 800000, grand_total: 800000 };
const PRATINJAU = { aktif: true, ledger: "usaha", tersedia: 1200000, ruang: 1500000, usulan: 1200000,
  sumber: [{ nomor: "KSC/UMP-1", sisa: 1000000 }, { nomor: "KSC/UMP-2", sisa: 200000 }] };

test("rencanaPotonganBanyak: kolam dibagi berurutan (sisa − kas), nomor tertua dulu; tidak aktif = 0", () => {
  const items = [{ bill: B1, amount: 500000 }, { bill: B2, amount: 300000 }];
  const r = rencanaPotonganBanyak(items, { usaha: PRATINJAU });
  expect(r.per).toMatchObject({ vb1: { potongan: 1000000, nomor: ["KSC/UMP-1"] }, vb2: { potongan: 200000, nomor: ["KSC/UMP-2"] } });
  expect([r.total, r.nomor]).toEqual([1200000, ["KSC/UMP-1", "KSC/UMP-2"]]);
  expect(nbsp(teksPotonganBanyak(r))).toBe(" Dipotong uang muka Rp 1.200.000 (KSC/UMP-1, KSC/UMP-2) sebagai pelunasan non-kas, di luar kas keluar.");
  expect(rencanaPotonganBanyak(items, { usaha: { ...PRATINJAU, aktif: false } }).total).toBe(0);
  expect(teksPotonganBanyak({ total: 0 })).toBe("");
  expect(payBodyFor({ amount: 1, method: "transfer", paidAt: "2026-11-30", accountId: "r", potongan: 0 }).potongan_uang_muka).toBe(0);
  expect("potongan_uang_muka" in payBodyFor({ amount: 1, method: "transfer", paidAt: "2026-11-30", accountId: "r" })).toBe(false);
});

function routes(tersedia) {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/ap-payments/accounts")) return Promise.resolve({ data: [{ id: "rek1", name: "BCA KSC", bank_name: "BCA" }] });
    if (url.endsWith("/supplier-prepayments/tersedia")) return tersedia;
    if (url.includes("payment-methods")) return Promise.resolve({ data: [] });
    return Promise.resolve({ data: {} });
  });
}

const isian = (id) => q(`pay-many-amount-${id}`).querySelector("input") || q(`pay-many-amount-${id}`);
const ketik = async (el, v) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  });
  await flush();
};

test("Bayar banyak kas penuh: tidak ada potongan (0 dikirim eksplisit), konfirmasi tanpa kalimat potongan", async () => {
  routes(Promise.resolve({ data: PRATINJAU }));
  mockPost.mockImplementation((url, body) => Promise.resolve({ data: { status: "paid", financials: { outstanding: 0 },
    potongan_uang_muka: { nominal: body.potongan_uang_muka } } }));
  askConfirm.mockImplementation(async () => true);
  await mount(<PayManyBillsModal supplierName="Pemasok P" entityId="ent_ksc" ptName="Sukacita" bills={[B1, B2]}
    onClose={() => {}} onDone={() => {}} />);
  await pick(q("pay-many-account"), "rek1");
  expect([isian("vb1").value, isian("vb2").value]).toEqual(["300000", "800000"]);   // PP-13: bawaannya sisa sesudah potongan
  await ketik(isian("vb1"), "1500000");   // dibayar kas penuh karena diketik orang
  await ketik(isian("vb2"), "800000");
  await ketik(q("pay-many-alasan"), "pemasok minta tunai");   // PP-13: potongannya dilewati, jadi butuh alasan
  expect(q("pay-many-advance")).toBeNull();
  await click(q("pay-many-submit"));
  expect(askConfirm.mock.calls[0][0].message).not.toContain("Dipotong uang muka");
  const [c1, c2] = mockPost.mock.calls;
  expect(c1[1]).toMatchObject({ amount: 1500000, potongan_uang_muka: 0 });
  expect(c2[1]).toMatchObject({ amount: 800000, potongan_uang_muka: 0 });
});

test("Bayar banyak kas sebagian: konfirmasi menyebut potongan + nomor UMP; potongan berurutan dikirim per tagihan", async () => {
  routes(Promise.resolve({ data: PRATINJAU }));
  mockPost.mockImplementation((url, body) => Promise.resolve({ data: { status: "paid", financials: { outstanding: 0 },
    potongan_uang_muka: { nominal: body.potongan_uang_muka } } }));
  askConfirm.mockImplementation(async () => true);
  await mount(<PayManyBillsModal supplierName="Pemasok P" entityId="ent_ksc" ptName="Sukacita" bills={[B1, B2]}
    onClose={() => {}} onDone={() => {}} />);
  const in1 = q("pay-many-amount-vb1").querySelector("input") || q("pay-many-amount-vb1");
  const in2 = q("pay-many-amount-vb2").querySelector("input") || q("pay-many-amount-vb2");
  await ketik(in1, "500000");
  await ketik(in2, "300000");
  await pick(q("pay-many-account"), "rek1");
  expect(nbsp(q("pay-many-advance").textContent)).toMatch(/Rp 1\.200\.000 \(KSC\/UMP-1, KSC\/UMP-2\)/);
  await click(q("pay-many-submit"));
  expect(nbsp(askConfirm.mock.calls[0][0].message)).toContain("Dipotong uang muka Rp 1.200.000 (KSC/UMP-1, KSC/UMP-2)");
  const [c1, c2] = mockPost.mock.calls;
  expect([c1[1].amount, c1[1].potongan_uang_muka, c2[1].amount, c2[1].potongan_uang_muka]).toEqual([500000, 1000000, 300000, 200000]);
  expect(nbsp(q("pay-many-result-vb1").textContent)).toMatch(/Lunas · dipotong uang muka Rp 1\.000\.000/);
});

test("Bayar banyak: pratinjau uang muka gagal dimuat → bayar ditahan berkalimat", async () => {
  routes(Promise.reject(new Error("jaringan")));
  await mount(<PayManyBillsModal supplierName="Pemasok P" entityId="ent_ksc" ptName="Sukacita" bills={[B1]}
    onClose={() => {}} onDone={() => {}} />);
  await pick(q("pay-many-account"), "rek1");
  expect(q("pay-many-submit").disabled).toBe(true);
  expect(q("pay-many-reason").textContent).toBe(TEKS_PRATINJAU_GAGAL);
});
