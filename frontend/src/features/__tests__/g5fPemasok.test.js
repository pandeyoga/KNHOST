// G5 perbaikan akhir — wilayah PEMASOK (layar): bagian Jaminan rekening koran pemasok (C-1); posisi bersih kartu pemasok
// bagi pemegang `expense_bill.view` saja (M-3).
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
import SupplierStatementTab from "../purchasing/SupplierStatementTab";
import Supplier360Panel from "../purchasing/Supplier360Panel";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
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
function routeGet(map) {
  mockGet.mockImplementation((url, cfg) => {
    const key = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    const v = key ? map[key] : [];
    return Promise.resolve({ data: typeof v === "function" ? v(cfg, url) : v });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost].forEach((m) => m.mockReset());
  document.body.innerHTML = "";
});

const RK = (jaminan) => ({ supplier: { id: "v1" }, entity: { id: "ent_ksc", legal_name: "PT Kain Suka Cita" },
  from: "2026-01-01", to: "2026-11-30", opening: { hutang: 0, uang_muka: 0, bersih: 0 },
  closing: { hutang: 777000, uang_muka: 600000, bersih: 177000 }, rows: [], note: "Posisi bersih = hutang − uang muka", jaminan });

test("rekening koran pemasok: bagian Jaminan tersendiri (tidak ikut posisi bersih) bila ada gerak", async () => {
  routeGet({ "/suppliers/v1/statement": RK({ opening_balance: 0, closing_balance: 1500000, rows: [
    { date: "2026-11-30", doc_type: "jaminan", doc_label: "Jaminan", doc_number: "KSC/UMP-00001", doc_id: "je1",
      trace_type: "journal_entry", description: "Jaminan sewa", debit: 3000000, credit: 0, balance: 3000000, je_id: "je1" },
    { date: "2026-11-30", doc_type: "jaminan", doc_label: "Jaminan", doc_number: "KSC/UMP-00001", doc_id: "je2",
      trace_type: "journal_entry", description: "Hangus", debit: 0, credit: 1500000, balance: 1500000, je_id: "je2" }] }) });
  await mount(<SupplierStatementTab supplier={{ id: "v1", name: "Sewa" }} selectedEntity="ent_ksc"
    currentUser={{ permissions: { vendor_bill: ["view"] } }} />);
  const t = q("supplier-statement-jaminan");
  expect(t).not.toBeNull();
  expect([...t.querySelectorAll("thead th")].map((x) => x.textContent))
    .toEqual(["Tanggal", "Dokumen", "Keterangan", "Diserahkan", "Kembali / hangus", "Saldo"]);
  expect(norm(q("supplier-statement-jaminan-closing").textContent)).toMatch(/Saldo akhir\s?Rp\s?1\.500\.000/);
  expect(norm(document.body.textContent)).toContain("tidak ikut posisi bersih");
});

test("rekening koran pemasok tanpa jaminan: bagian Jaminan tidak tampil", async () => {
  routeGet({ "/suppliers/v1/statement": RK({ opening_balance: 0, closing_balance: 0, rows: [] }) });
  await mount(<SupplierStatementTab supplier={{ id: "v1", name: "Sewa" }} selectedEntity="ent_ksc"
    currentUser={{ permissions: { vendor_bill: ["view"] } }} />);
  expect(q("supplier-statement-table")).not.toBeNull();
  expect(q("supplier-statement-jaminan")).toBeNull();
});

// ── M-3: kepala kartu pemasok bagi Keuangan biaya (expense_bill.view tanpa vendor_bill.view) ──────────────────────────
const SUPV = { id: "v1", name: "Kurir V", code: "V1", entity_id: "ent_ksc", status: "active", vendor_kind: "non_produk",
  sections_allowed: ["ringkasan", "tagihan", "pembayaran", "rekening_koran"], counts: {}, documents: [], price_history: [],
  purchase_orders: [], returns: [], payables: { single_entity: true, entity_id: "ent_ksc", outstanding: 777000, due_soon: 0,
    advance: 0, due_soon_days: 7, by_entity: [] } };
const NETV = { single_entity: true, entity_id: "ent_ksc", by_entity: [{ entity_id: "ent_ksc", label: "Sukacita", hutang: 777000,
  nota_debit: 0, uang_muka: 0, potongan: 0, bersih: 777000, jaminan: 0, overdue: 0, kalimat: "Kita masih harus membayar Rp 777.000." }] };

test("kartu pemasok: pemegang expense_bill.view saja tetap melihat Posisi bersih (M-3)", async () => {
  routeGet({ "/suppliers/v1/360": SUPV, "/suppliers/v1/net-position": NETV, "/card/": { items: [], total: 0 } });
  await mount(<Supplier360Panel variant="card" supplierId="v1" selectedEntity="ent_ksc"
    currentUser={{ permissions: { expense_bill: ["view"], vendor_biaya: ["view"], supplier: ["view"] } }} />);
  expect(mockGet.mock.calls.filter(([u]) => u.includes("/suppliers/v1/net-position"))).toHaveLength(1);
  expect(norm(q("supplier-card-net").textContent)).toContain("Kita masih harus membayar Rp 777.000.");
});
