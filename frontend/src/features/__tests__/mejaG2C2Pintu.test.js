// G2-C2 T2 (12-IZ-01/02, keputusan pemilik M43 b) — Meja Keuangan: pintu dari `view_actions` server (salah satu izin
// antrean) dan syarat tiap antrean dari `izin` jawaban server (tabel `backend/services/desk_queue_access.py`), bukan
// ditulis ulang di layar. Antrean tanpa `izin` (jawaban lama) tetap memakai `PERLU_TINDAKAN`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FinanceDesk, { bolehIzinServer, bolehPintuMeja, susunKelompok } from "../finance/FinanceDesk";
import { homeAllowed } from "../settings/entities/RoleTraitsPanel";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: jest.fn() }));
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear(); setAccessContext(null);
});

const PINTU = [["ar_receipt", "create"], ["payment_variance", "decide"], ["tax_invoice", "create"], ["penalty", "issue"]];
const baris = (over) => ({ ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko A", value: 1000,
  age_days: 1, entity_id: "ent_ksc", action: "Buka", action_kind: "open", ...over });
const antrean = (id, izin, rows = [baris({})]) => ({ id, label: id, count: rows.length, rows, oldest_age_days: 1,
  ...(izin ? { izin } : {}) });

test("syarat server: alternatif → semua pasangan wajib; daftar kosong = selalu", () => {
  expect(bolehIzinServer({}, [])).toBe(true);
  expect(bolehIzinServer({ ar_receipt: ["create"] }, [[["ar_receipt", "create"], ["cash", "create"]]])).toBe(false);
  expect(bolehIzinServer({ ar_receipt: ["create"], cash: ["create"] }, [[["ar_receipt", "create"], ["cash", "create"]]])).toBe(true);
  expect(bolehIzinServer({ penalty: ["issue"] }, [[["accounting", "view"]], [["penalty", "issue"]]])).toBe(true);
});

test("antrean ber-izin server dipercaya walau kelompok PERLU_TINDAKAN berizin lain; tanpa izin = aturan lama", () => {
  // Pemegang denda saja (tanpa accounting.view): kelompok "Piutang lewat jatuh tempo" berizin [accounting.view, penalty.issue]
  // di PERLU_TINDAKAN → tampil keduanya. Uji yang membedakan: syarat server menyatakan antrean uang masuk boleh bagi
  // pemegang `penalty.issue` (contoh buatan) — layar mengikuti server, bukan `queueIzin` (ar_receipt.create).
  const perms = { penalty: ["issue"] };
  const desk = { queues: [antrean("uang_masuk", [[["penalty", "issue"]]], [baris({ ref_type: "customer", order_id: "so1" })])] };
  expect(susunKelompok(perms, { desk }).map((g) => g.id)).toEqual(["uang_masuk"]);
  // Server menyatakan TIDAK boleh (syarat tak dipegang) → tidak tampil walau PERLU_TINDAKAN mengizinkan.
  const desk2 = { queues: [antrean("denda_draft", [[["penalty", "approve"]]])] };
  expect(susunKelompok(perms, { desk: desk2 }).map((g) => g.id)).toEqual([]);
  // Jawaban lama tanpa `izin`: aturan PERLU_TINDAKAN (uang masuk butuh ar_receipt.create) tetap berlaku.
  const lama = { queues: [antrean("uang_masuk", null, [baris({ ref_type: "customer", order_id: "so1" })])] };
  expect(susunKelompok(perms, { desk: lama }).map((g) => g.id)).toEqual([]);
});

test("pintu meja dari view_actions server; cadangan = pintu lama bila konteks belum dimuat", () => {
  expect(bolehPintuMeja({ tax_invoice: ["create"] })).toBe(false);          // konteks belum dimuat → payment_variance.decide
  expect(bolehPintuMeja({ payment_variance: ["decide"] })).toBe(true);
  setAccessContext({ role: "pajak_kustom", permissions: { tax_invoice: ["create"] }, view_resources: {},
    view_actions: { "finance-desk": PINTU }, hidden_views: [] });
  expect(bolehPintuMeja({ tax_invoice: ["create"] })).toBe(true);
  expect(bolehPintuMeja({ customer: ["view"] })).toBe(false);
});

test("FinanceDesk: peran Pajak (tanpa memutus selisih) memuat antreannya sendiri", async () => {
  setAccessContext({ role: "pajak_kustom", permissions: { tax_invoice: ["create"] }, view_resources: {},
    view_actions: { "finance-desk": PINTU }, hidden_views: [] });
  mockGet.mockImplementation((u) => Promise.resolve({ data: String(u).includes("/finance/desk")
    ? { queues: [antrean("siap_faktur_pajak", [[["tax_invoice", "create"]]], [baris({ action: "Terbitkan", action_kind: "issue_tax" })])], not_my_desk: [] }
    : {} }));
  await mount(<FinanceDesk currentUser={{ role: "pajak_kustom", permissions: { tax_invoice: ["create"] } }} selectedEntity="ent_ksc" />);
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/finance/desk"))).toBe(true);
  expect(document.body.querySelector('[data-testid="fin-desk-faktur_pajak-row-so1"]')).not.toBeNull();
});

test("FinanceDesk: tanpa satu pun izin antrean tidak memanggil meja", async () => {
  setAccessContext({ role: "pelanggan_kustom", permissions: { customer: ["view"] }, view_resources: {},
    view_actions: { "finance-desk": PINTU }, hidden_views: [] });
  mockGet.mockImplementation(() => Promise.resolve({ data: {} }));
  await mount(<FinanceDesk currentUser={{ role: "pelanggan_kustom", permissions: { customer: ["view"] } }} selectedEntity="ent_ksc" />);
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/finance/desk"))).toBe(false);
});

test("halaman awal: requires_any (pintu meja) = salah satu pasangan", () => {
  const c = { view: "finance-desk", requires: null, requires_any: PINTU };
  expect(homeAllowed(c, { penalty: ["issue"] }, "")).toBe(true);
  expect(homeAllowed(c, { customer: ["view"] }, "")).toBe(false);
  expect(homeAllowed({ view: "md-desk", requires: ["design_request", "view"] }, { design_request: ["view"] }, "")).toBe(true);
});
