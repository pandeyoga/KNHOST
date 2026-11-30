// G3-E2 (AT-1) — layar Aset Tetap: metode penyusutan dari kategori (bisa ditimpa per aset), pratinjau dari server,
// pop-up Jadwal dengan riwayat ubah estimasi + tombol Ubah Estimasi / Catat Pemakaian (izin fixed_asset.update),
// pop-up Ubah Estimasi, dan status penyusutan otomatis PT di kartu Jalankan Penyusutan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="">{p.placeholder || ""}</option>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />,
}));
jest.mock("../../components/KNMonthPicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />,
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: jest.fn(async () => true) }));
jest.mock("../../config/roles", () => ({ __esModule: true, canCurrent: jest.fn(() => true) }));

// eslint-disable-next-line import/first
import { AddAssetDialog, ScheduleDialog } from "../finance/FixedAssetsParts";
// eslint-disable-next-line import/first
import { EstimateDialog } from "../finance/FixedAssetMethodParts";
// eslint-disable-next-line import/first
import FixedAssetsView from "../finance/FixedAssetsView";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ENTS = [{ id: "ent_ksc", short_name: "KSC", legal_name: "PT Kain Sukacita" }];
const METHODS = [
  { value: "straight_line", label: "Garis lurus" }, { value: "declining_balance", label: "Saldo menurun" },
  { value: "double_declining", label: "Saldo menurun ganda" }, { value: "sum_of_years", label: "Jumlah angka tahun" },
  { value: "units_of_production", label: "Unit produksi" },
];
const META = {
  categories: [
    { name: "Peralatan & Mesin", method: "straight_line", life_months: 60, salvage_pct: 0, rate_pct: 0,
      unit_label: "", asset_account: "1-2100" },
    { name: "Kendaraan", method: "double_declining", life_months: 96, salvage_pct: 10, rate_pct: 0, unit_label: "",
      asset_account: "1-2200" },
  ],
  category_account: { "Peralatan & Mesin": "1-2100", Kendaraan: "1-2200" },
  asset_accounts: [{ code: "1-2100", name: "Peralatan & Mesin" }, { code: "1-2200", name: "Kendaraan" }],
  funding_sources: [{ value: "hutang", label: "Dibeli secara hutang", available: true, reason: "" }],
  methods: METHODS,
  auto: { enabled: true, day: 3 },
};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function render(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}
function ketik(el, v) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  setter.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}
function pilih(el, v) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set;
  setter.call(el, v);
  el.dispatchEvent(new Event("change", { bubbles: true }));
}
async function klik(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
const tunggu = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  require("../../config/roles").canCurrent.mockImplementation(() => true);
});
afterEach(() => {
  roots.forEach((r) => act(() => r.unmount()));
  roots = [];
  document.body.innerHTML = "";
});

test("Tambah Aset: kategori mengisi metode & umur; metode bisa ditimpa; isian tarif/kapasitas; simpan mengirim metode",
  async () => {
    mockGet.mockResolvedValue({ data: { method_label: "Saldo menurun ganda", start_period: "2026-11",
      first_amount: 500000, first_year_total: 6000000, error: "", rows: [] } });
    const onSubmit = jest.fn();
    await render(<AddAssetDialog meta={META} entities={ENTS} selectedEntity="ent_ksc" busy={false}
      onCancel={() => {}} onSubmit={onSubmit} />);
    await act(async () => { pilih(q("asset-category-select"), "Kendaraan"); });
    expect(q("asset-method-select").value).toBe("double_declining");
    expect(q("asset-life-input").value).toBe("96");
    expect(q("asset-account-select").value).toBe("1-2200");
    expect(q("asset-method-source").textContent).toBe("Bawaan kategori");
    expect(q("asset-salvage-input").getAttribute("placeholder")).toContain("10% dari harga perolehan");
    await act(async () => { ketik(q("asset-name-input"), "Truk"); });
    await act(async () => { ketik(q("asset-cost-input"), "200000000"); });
    await tunggu(350);
    // pratinjau dari server (satu mesin hitung)
    expect(mockGet).toHaveBeenCalledWith("/api/fixed-assets/schedule-preview", expect.objectContaining({
      params: expect.objectContaining({ category: "Kendaraan", method: "double_declining", entity_id: "ent_ksc" }) }));
    expect(q("asset-monthly-preview").textContent).toContain("Saldo menurun ganda");
    expect(q("asset-monthly-preview").textContent).toContain("November 2026");
    // timpa: saldo menurun → isian tarif wajib
    await act(async () => { pilih(q("asset-method-select"), "declining_balance"); });
    expect(q("asset-method-source").textContent).toBe("Khusus aset ini (bawaan kategori: Saldo menurun ganda)");
    expect(q("asset-rate-input")).not.toBeNull();
    await klik(q("asset-funding-hutang"));
    expect(q("add-asset-submit-btn").disabled).toBe(true);
    expect(q("add-asset-save-reason").textContent).toContain("Isi tarif saldo menurun");
    // unit produksi → kapasitas + satuan
    await act(async () => { pilih(q("asset-method-select"), "units_of_production"); });
    expect(q("asset-rate-input")).toBeNull();
    await act(async () => { ketik(q("asset-units-input"), "90000"); });
    await act(async () => { ketik(q("asset-unit-label-input"), "jam"); });
    expect(q("add-asset-submit-btn").disabled).toBe(false);
    await klik(q("add-asset-submit-btn"));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ category: "Kendaraan", method: "units_of_production",
      units_total: 90000, unit_label: "jam", useful_life_months: 96, salvage_value: null, funding_source: "hutang" });
  });

test("Tambah Aset: meta lama (daftar nama kategori) tetap jalan dengan garis lurus", async () => {
  mockGet.mockResolvedValue({ data: [] });
  await render(<AddAssetDialog meta={{ categories: ["Peralatan & Mesin"] }} entities={ENTS} selectedEntity="ent_ksc"
    busy={false} onCancel={() => {}} onSubmit={jest.fn()} />);
  expect(q("asset-method-select").value).toBe("straight_line");
  expect(q("asset-monthly-preview").textContent).toContain("Isi harga perolehan");
});

const ASET = (o) => ({ id: "fa1", number: "KSC/FA-00001", name: "Mesin Tenun", status: "active",
  method: "double_declining", method_label: "Saldo menurun ganda", method_source: "kategori",
  depreciation_start_period: "2024-01", useful_life_months: 60, depreciated_months: 12, acquisition_cost: 12000000,
  salvage_value: 0, book_value: 6000000, next_depreciation: { period: "2025-01", amount: 200000 },
  estimate_changes: [{ rev: 1, effective_period: "2025-01", book_value: 6000000, by: "Budi", reason: "umur dikaji",
    before: { method: "double_declining", useful_life_months: 48, salvage_value: 0 },
    after: { method: "double_declining", useful_life_months: 60, salvage_value: 0 } }],
  schedule: [{ period: "2024-01", amount: 500000, accumulated: 500000, book_value: 11500000, posted: true,
    gl_status: "posted" },
  { period: "2025-01", amount: 200000, accumulated: 6200000, book_value: 5800000, posted: false, gl_status: "",
    estimated: true }],
  depreciation_entries: [], ...o });

test("Jadwal: metode, riwayat ubah estimasi, baris perkiraan, tombol Ubah Estimasi / Catat Pemakaian berizin",
  async () => {
    const onEstimate = jest.fn();
    await render(<ScheduleDialog asset={ASET()} loading={false} onClose={() => {}} canEdit methods={METHODS}
      onEstimate={onEstimate} onUsage={jest.fn()} />);
    expect(q("schedule-method").textContent).toContain("Saldo menurun ganda");
    expect(q("schedule-method").textContent).toContain("bawaan kategori");
    expect(q("schedule-estimate-1").textContent).toContain("Januari 2025");
    expect(q("schedule-estimate-1").textContent).toContain("umur dikaji");
    expect(q("schedule-row-2025-01").textContent).toContain("Perkiraan");
    expect(q("schedule-usage-btn")).toBeNull();   // bukan unit produksi
    await klik(q("schedule-estimate-btn"));
    expect(onEstimate).toHaveBeenCalledTimes(1);
  });

test("Jadwal: unit produksi → Catat Pemakaian; tanpa izin ubah → tanpa tombol", async () => {
  await render(<ScheduleDialog asset={ASET({ method: "units_of_production", estimate_changes: [] })} loading={false}
    onClose={() => {}} canEdit methods={METHODS} onEstimate={jest.fn()} onUsage={jest.fn()} />);
  expect(q("schedule-usage-btn")).not.toBeNull();
  act(() => roots.pop().unmount());
  document.body.innerHTML = "";
  await render(<ScheduleDialog asset={ASET()} loading={false} onClose={() => {}} canEdit={false} methods={METHODS}
    onEstimate={jest.fn()} onUsage={jest.fn()} />);
  expect(q("schedule-estimate-btn")).toBeNull();
  expect(q("schedule-usage-btn")).toBeNull();
});

test("Ubah Estimasi: alasan wajib; kirim umur total, nilai sisa, metode", async () => {
  const onSubmit = jest.fn();
  await render(<EstimateDialog asset={ASET()} methods={METHODS} busy={false} onCancel={() => {}}
    onSubmit={onSubmit} />);
  expect(q("asset-estimate-submit").disabled).toBe(true);
  expect(q("asset-estimate-submit-reason").textContent).toContain("alasan");
  await act(async () => { ketik(q("asset-estimate-life"), "72"); });
  await act(async () => { pilih(q("asset-estimate-method"), "straight_line"); });
  await act(async () => { ketik(q("asset-estimate-reason"), "mesin diperbaiki besar"); });
  expect(q("asset-estimate-submit").disabled).toBe(false);
  await klik(q("asset-estimate-submit"));
  expect(onSubmit.mock.calls[0][0]).toMatchObject({ useful_life_months: 72, method: "straight_line",
    reason: "mesin diperbaiki besar", declining_rate_pct: null, units_total: null });
});

test("Kartu Jalankan Penyusutan: status otomatis PT dan perkiraan dari server", async () => {
  mockGet.mockImplementation((url) => {
    const map = { "/fixed-assets": [ASET({ estimate_changes: [] })], "/fixed-assets/summary": { count: 1 },
      "/fixed-assets/meta": META };
    const hit = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.endsWith(k));
    return Promise.resolve({ data: hit ? map[hit] : [] });
  });
  await render(<FixedAssetsView selectedEntity="ent_ksc" entities={ENTS} />);
  expect(q("fa-auto-status").textContent).toContain("menyala");
  expect(q("fa-auto-status").textContent).toContain("tanggal 3");
  const { askConfirm } = require("../../services/confirmService");
  askConfirm.mockResolvedValue(false);
  await klik(q("run-depreciation-btn"));
  expect(askConfirm.mock.calls[0][0].message).toContain("200.000");
  expect(askConfirm.mock.calls[0][0].message).toContain("metode tiap aset");
});
