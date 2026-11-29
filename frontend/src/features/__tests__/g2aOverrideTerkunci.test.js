// G2-A T3 (keputusan pemilik M4 "tidak bisa") — Koreksi Pesanan: bila server menyebut harga/jumlah/termin terkunci
// (`override-context.value_locked_reason`: instruksi bayar berlaku atau laporan bayar menunggu), dialog menampilkan
// alasannya; isian lain (alamat, tanggal, catatan) tetap tampil.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(() => Promise.resolve({ data: {} })), patch: jest.fn(),
    delete: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const Sel = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value || ""} onChange={(e) => onValueChange?.(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={`${o.value}`} value={o.value} disabled={!!o.disabled}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: Sel, KNSelect: Sel };
});
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../orders/OverrideLinesEditor", () => ({ OverrideLinesEditor: () => null }));

// eslint-disable-next-line import/first
import SalesOrderOverrideDialog from "../orders/SalesOrderOverrideDialog";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});

const ORDER = { id: "so_1", number: "SO-1", customer_name: "Toko", payment_term_code: "CBD", items: [] };
const ALASAN = "Instruksi bayar pesanan SO-1 sudah dikirim ke pelanggan (kode KN-7F3K2 Rp 1.000.000). Harga, jumlah, "
  + "dan termin tidak bisa diubah selama instruksi itu belum dibayar.";

function stubApi(ctx) {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/override-context")) return Promise.resolve({ data: ctx });
    if (url.endsWith("/payment-terms")) return Promise.resolve({ data: [] });
    return Promise.resolve({ data: {} });
  });
}

describe("G2-A — Koreksi Pesanan saat instruksi bayar berlaku", () => {
  test("alasan terkunci tampil, isian alamat tetap ada", async () => {
    stubApi({ locked_reason: "", value_locked_reason: ALASAN, addresses: [], can_loosen_term: true,
      current_term: { code: "CBD", dp_percent: 100, net_days: 0 } });
    await mount(<SalesOrderOverrideDialog order={ORDER} onClose={() => {}} onDone={() => {}} />);
    expect(q("so-override-value-locked").textContent).toBe(ALASAN);
    expect(q("override-address")).not.toBeNull();
    expect(q("override-notes")).not.toBeNull();
  });

  test("tanpa alasan dari server: tidak ada catatan terkunci", async () => {
    stubApi({ locked_reason: "", value_locked_reason: "", addresses: [], can_loosen_term: true,
      current_term: { code: "CBD", dp_percent: 100, net_days: 0 } });
    await mount(<SalesOrderOverrideDialog order={ORDER} onClose={() => {}} onDone={() => {}} />);
    expect(q("so-override-value-locked")).toBeNull();
  });
});
