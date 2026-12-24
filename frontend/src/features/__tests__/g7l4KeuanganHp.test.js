/* eslint-env jest */
// G7-L4 — HP akun Keuangan: tab "Hari ini" (daftar pekerjaan) dan pintu di atas tab "Uang masuk".
import { act } from "react";
import { createRoot } from "react-dom/client";
import FinanceDesk from "../finance/FinanceDesk";
import PintuUangMasukHp from "../finance/PintuUangMasukHp";
import { barisHariIni } from "../finance/KeuanganHariIni";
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
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
let roots = [];
async function mount(el, nav = jest.fn()) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(<AppNavProvider role="finance" onNavigateTo={nav} onOpenDocument={() => {}}>{el}</AppNavProvider>); });
  await act(async () => {}); await act(async () => {});
}
const lebar = (hp) => { window.matchMedia = (m) => ({ matches: hp && /max-width/.test(m), addEventListener() {}, removeEventListener() {} }); };
beforeEach(() => lebar(true));
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear(); delete window.matchMedia;
});

const PERMS = { ...builtin.permissions.finance, cash_holding: ["view", "approve"] };
const USER = { role: "finance", permissions: PERMS };
const baris = (x) => ({ action: "Buka", action_kind: "open", ...x });
const DESK = { queues: [
  { id: "siap_faktur_pajak", count: 49, oldest_age_days: 23, rows: [baris({ ref_type: "sales_order", ref_id: "so7", number: "SO-7", title: "Toko C", value: 100, action_kind: "issue_tax" })] },
  { id: "jatuh_tempo", count: 12, oldest_age_days: 40, rows: [baris({ ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko A", value: 54354055 })] },
  { id: "mutasi_berkode", count: 1, total_value: 8235090, rows: [baris({ ref_type: "bank_line", ref_id: "bl1", line_id: "bl1", number: "MUT-1",
    order_number: "SO-92", title: "Konveksi Maju Bersama", value: 8235090, action_kind: "receipt_from_line" })] },
] };
const SETORAN = { items: [{ id: "d1", holder_name: "Ayu" }, { id: "d2", holder_name: "Ayu" }], total: 2, amount_total: 1550000 };
const rute = (tambah = {}) => {
  const peta = { "/finance/desk": DESK, "/home/finance": { waiting_boards: [] }, "/cash-deposits": SETORAN, "/posting-failures": { items: [], total: 0 }, ...tambah };
  mockGet.mockImplementation((u) => {
    const k = Object.keys(peta).find((x) => String(u).includes(x));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
};

test("urutan: setoran, piutang lewat tempo, hutang jatuh tempo, faktur pajak, lalu yang lain", () => {
  const g = (id) => ({ id, label: id, count: 1, total_value: 10, oldest_age_days: 0, rows: [] });
  expect(barisHariIni([g("kontrabon"), g("faktur_pajak"), g("hutang_jatuh_tempo"), g("piutang_lewat_tempo")], SETORAN).map((b) => b.id))
    .toEqual(["setoran", "piutang_lewat_tempo", "hutang_jatuh_tempo", "faktur_pajak", "kontrabon"]);
});

test("Hari ini: daftar pekerjaan; ketuk = kartu kelompoknya, tombol kembali ke daftar", async () => {
  rute(); const nav = jest.fn();
  await mount(<FinanceDesk currentUser={USER} selectedEntity="ent_ksc" />, nav);
  expect(teks(q("fin-hp-setoran"))).toContain("2 setoran dari Ayu"); expect(teks(q("fin-hp-setoran"))).toContain("1.550.000");
  expect(teks(q("fin-hp-faktur_pajak"))).toContain("49");
  expect(teks(q("fin-hp-faktur_pajak"))).toContain("paling lama 23 hari");
  expect(q("fin-desk-groups")).toBeNull();
  await klik("fin-hp-faktur_pajak");
  expect(q("fin-desk-queue-faktur_pajak")).not.toBeNull(); expect(q("fin-hp")).toBeNull();
  await klik("fin-hp-kembali");
  expect(q("fin-hp")).not.toBeNull();
  await klik("fin-hp-setoran");
  expect(nav.mock.calls.at(-1)[0]).toBe("cash-holdings");
});

test("Pembayaran masuk, belum dicocokkan: Cocokkan membuka form terima pembayaran yang sama", async () => {
  rute();
  await mount(<FinanceDesk currentUser={USER} selectedEntity="ent_ksc" />);
  expect(teks(q("fin-hp-masuk-bl1"))).toContain("Konveksi Maju Bersama"); expect(teks(q("fin-hp-masuk-bl1"))).toContain("Mutasi bank, SO-92");
  await klik("fin-hp-cocokkan-bl1");
  expect(q("receive-payment-modal") || q("receive-payment-form") || document.body.querySelector('[role="dialog"]')).not.toBeNull();
});

test("di komputer meja tetap kartu dan setoran tidak diminta", async () => {
  lebar(false); rute();
  await mount(<FinanceDesk currentUser={USER} selectedEntity="ent_ksc" />);
  expect(q("fin-hp")).toBeNull(); expect(q("fin-desk-groups")).not.toBeNull();
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/cash-deposits"))).toBe(false);
});

test("tab Uang masuk: dua pintu di HP, tidak ada di komputer, tanpa izin titipan tidak meminta setoran", async () => {
  rute();
  await mount(<PintuUangMasukHp perms={PERMS} selectedEntity="ent_ksc" />);
  expect(teks(q("uang-masuk-hp-cocokkan"))).toContain("1 laporan bayar dan mutasi bank");
  expect(teks(q("uang-masuk-hp-setoran"))).toContain("2 setoran dari Ayu");
  mockGet.mockClear();
  await mount(<PintuUangMasukHp perms={{ ...PERMS, cash_holding: [] }} selectedEntity="ent_ksc" />);
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/cash-deposits"))).toBe(false);
  lebar(false); mockGet.mockClear();
  await mount(<PintuUangMasukHp perms={PERMS} selectedEntity="ent_ksc" />);
  expect(mockGet).not.toHaveBeenCalled();
});
