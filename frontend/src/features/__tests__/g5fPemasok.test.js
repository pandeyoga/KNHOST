// G5 perbaikan akhir — wilayah PEMASOK (layar): bagian Jaminan rekening koran pemasok (C-1); posisi bersih kartu pemasok
// bagi pemegang `expense_bill.view` saja (M-3); Hutang per Pemasok memuat pemasok ber-UMP tanpa tagihan + "Beri uang muka"
// dengan pemilih pemasok (I-3); Uang muka terbuka menampilkan kolam vendor biaya berlabel (T4 M1); rincian kasus dengan
// penyelesaian tertunda tanpa jurnal gagal punya tombol Lanjutkan/Batalkan (NB-R6).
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
import APBySupplierView from "../finance/ap/APBySupplierView";
import UangMukaTerbukaView, { isiAkun } from "../pettycash/UangMukaTerbukaView";
import CaseDetailPanel from "../finance/cases/CaseDetailPanel";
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

// ── I-3: pintu layar Uang Muka Pemasok untuk pemasok tanpa tagihan ──────────────────────────────────────────────────────
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pick(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
const BARIS_UMP = { supplier_id: "sa", supplier_name: "Pemasok A", entity_id: "ent_ksc", entity_label: "Sukacita",
  vendor_kind: "produk", bill_count: 0, outstanding: 0, overdue: 0, aging: {}, nearest_due: "", max_days_past_due: 0,
  held_count: 0, held_outstanding: 0, advance: 0, advance_count: 0, debit_notes: 0, debit_note_count: 0, ump_proses: 1 };
const DAFTAR = { rows: [BARIS_UMP], aging_labels: [], aging_batas: [30, 60, 90], combined: false,
  totals: { outstanding: 0, aging: {}, overdue: 0, bill_count: 0, supplier_count: 0, row_count: 1, advance: 0, debit_notes: 0 } };

test("Hutang per Pemasok: baris pemasok ber-UMP tanpa tagihan + Beri uang muka memilih pemasok mana pun", async () => {
  routeGet({ "/vendor-bills/payables/by-supplier/": (cfg, url) => ({ supplier: { id: url.split("/").pop(), name: "Pabrik Baru" },
    bills: [], contra_bons: [], credits: { items: [] }, totals: {} }),
  "/vendor-bills/payables/by-supplier": DAFTAR,
  "/suppliers": [{ id: "sb", name: "Pabrik Baru", vendor_kind: "produk", status: "active" },
    { id: "sx", name: "Pemasok Nonaktif", status: "inactive" }],
  "/supplier-prepayments": { items: [], total: 0 } });
  await mount(<APBySupplierView selectedEntity="ent_ksc"
    currentUser={{ permissions: { vendor_bill: ["view"], supplier_prepayment: ["view", "create"], supplier: ["view"] } }} />);
  expect(norm(q("ap-party-row-sa").textContent)).toContain("tanpa tagihan terbuka · 1 uang muka dalam proses");
  await click(q("ap-party-ump-new"));
  const sel = q("ap-party-ump-supplier");
  expect([...sel.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["", "Pabrik Baru"]);
  await pick(sel, "sb");
  await click(q("ap-party-ump-pick-submit"));
  expect(mockGet.mock.calls.some(([u]) => u.endsWith("/vendor-bills/payables/by-supplier/sb"))).toBe(true);
  expect(q("ap-party-detail-modal")).not.toBeNull();
});

test("Hutang per Pemasok: tanpa izin buat UMP, tombol Beri uang muka tidak ada", async () => {
  routeGet({ "/vendor-bills/payables/by-supplier": DAFTAR });
  await mount(<APBySupplierView selectedEntity="ent_ksc" currentUser={{ permissions: { vendor_bill: ["view"] } }} />);
  expect(q("ap-party-table")).not.toBeNull();
  expect(q("ap-party-ump-new")).toBeNull();
});

// ── T4 M1: Uang muka terbuka — kolam vendor biaya (1-1420) berlabel + daftar pembantunya ─────────────────────────────────
test("Uang muka terbuka: baris 1-1420 berlabel vendor biaya + bagian daftar pembantu vendor biaya", async () => {
  expect(isiAkun(["vendor_biaya"])).toBe("uang muka & jaminan vendor biaya");
  routeGet({ "/uang-muka/terbuka": { entity_id: "ent_ksc", pt: "Sukacita", pemasok_pindah: false, aktif_sejak: "",
    karyawan: { akun: "1-1400", total: 0, pemegang: [] }, pemasok: { akun: "1-1400", baris: [], total: 0, advance_balance_info: [] },
    vendor_biaya: { akun: "1-1420", total: 600000, baris: [{ supplier_id: "v1", nama: "Sewa Gudang", dari_ump: 1000000,
      kembali_hangus: 400000, sisa: 600000 }] },
    akun: [{ akun: "1-1400", nama: "Uang Muka", saldo: 0, daftar: 0, selisih: 0, isi: ["karyawan", "pemasok"], keterangan: "" },
      { akun: "1-1420", nama: "Uang Muka & Jaminan Vendor Biaya", saldo: 600000, daftar: 600000, selisih: 0,
        isi: ["vendor_biaya"], keterangan: "" }] } });
  await mount(<UangMukaTerbukaView currentUser={{ permissions: { cash: ["view"] } }} selectedEntity="ent_ksc" />);
  expect(norm(q("umt-account-1-1420").textContent)).toContain("uang muka & jaminan vendor biaya");
  expect(norm(q("umt-account-1-1420").textContent)).not.toContain("vendor_biaya");
  expect(q("umt-sec-vendor-biaya")).not.toBeNull();
  expect(norm(q("umt-vendor-biaya-row-v1").textContent)).toContain("Sewa Gudang");
});

// ── NB-R6: penyelesaian kasus tertunda (tanpa jurnal gagal) diputus dari rincian kasus ──────────────────────────────────
const KASUS = { id: "fcs_1", number: "KSC/CASE-00001", status: "in_progress", case_type: "lebih_bayar_supplier",
  case_type_label: "Lebih bayar pemasok", title: "", amount: 200000, sla_hours: 24, age_hours: 1, playbook: [], documents: [],
  attachments: [], timeline: [], refs: [], reason_codes: [],
  resolution_intent: { status: "pending", action: "terima_refund_supplier", op_id: "op1" } };
const PROPS_KASUS = { reasons: [], canResolve: true, onClose() {}, onChanged() {}, onOpenWizard: jest.fn(), onError() {},
  onNotify() {} };
async function ketikInput(el, v) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}

test("rincian kasus: niat tertunda tanpa jurnal gagal → Lanjutkan / Batalkan (bukan menyuruh ke Posting Gagal)", async () => {
  mockPost.mockImplementation(() => Promise.resolve({ data: KASUS }));
  await mount(<CaseDetailPanel caseData={KASUS} {...PROPS_KASUS} />);
  expect(q("case-intent-pending")).not.toBeNull();
  expect(q("case-journal-failed")).toBeNull();
  expect(q("case-resolve-locked").textContent).toBe("Penyelesaian sebelumnya belum tuntas — lanjutkan atau batalkan di atas.");
  await click(q("case-intent-resume"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/finance-cases/fcs_1/intent/resume");
  await click(q("case-intent-cancel-toggle"));
  expect(q("case-intent-cancel").disabled).toBe(true);
  await ketikInput(q("case-intent-cancel-reason"), "salah pilih kasus");
  await click(q("case-intent-cancel"));
  const [url, body] = mockPost.mock.calls[1];
  expect([url, body]).toEqual(["/api/finance-cases/fcs_1/intent/cancel", { reason: "salah pilih kasus" }]);
});

test("rincian kasus: jurnal gagal tetap diarahkan ke Posting Gagal (tanpa tombol niat)", async () => {
  await mount(<CaseDetailPanel caseData={{ ...KASUS, gl_status: "failed", gl_error: "akun nonaktif" }} {...PROPS_KASUS} />);
  expect(q("case-journal-failed")).not.toBeNull();
  expect(q("case-intent-resume")).toBeNull();
});
