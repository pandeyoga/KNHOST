// G3-B (perbaikan putaran 1, I3; keputusan lead) — menyimpan pengaturan BERTANGGAL (berisiko apa pun) selalu lewat
// dialog "Berlaku sejak": bawaan hari ini (WIB), tombol cepat "Awal bulan ini", dan kalimat "Dokumen bertanggal sebelum
// tanggal ini tetap memakai nilai lama". Kunci tidak bertanggal tetap seperti sebelumnya (tanpa dialog bila risiko
// rendah). Berlaku di kartu Pusat Pengaturan (`SettingCard`) dan kartu aturan khusus (`ScopedRuleCard`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";

const mockPut = jest.fn();
const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), put: (...a) => mockPut(...a), post: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => () => null);
jest.mock("@/components/KNDateTimePicker", () => () => null);
jest.mock("@/components/KNDatePicker", () => (p) => (
  <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />
));

// eslint-disable-next-line import/first
import SettingCard from "../settings/config/SettingCard";
// eslint-disable-next-line import/first
import ScopedRulesSection from "../settings/config/ScopedRulesSection";
// eslint-disable-next-line import/first
import { KALIMAT_TANGGAL, awalBulanIni } from "../settings/config/BerlakuSejakModal";
// eslint-disable-next-line import/first
import { todayWib } from "../../utils/formatters";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<>{el}<ConfirmHost /></>); });
  await flush();
  return host;
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
async function submitForm(id) {
  const btn = q(id);
  await act(async () => {
    const form = btn.closest("form");
    if (form) form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    else btn.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
  await flush();
}

const kartu = (over) => ({
  label: "Pengali upah lembur", help: "", impact: "Mengubah nominal lembur.", example: "", type: "bool", value: false,
  default: false, scopes: ["global", "entity"], status: "active", source_layer: "code_default",
  source_label: "Bawaan sistem", requires_reason: false, risk: "medium", consumers: [], scheduled: [],
  key: "hr.overtime.uji", bertanggal: true, ...over,
});
const noop = () => {};
const pasang = (item, onSave) => (
  <SettingCard item={item} scopeType="entity" scopeId="ent_ksc" scopeLabel="PT KSC" canEdit onSave={onSave}
    onReset={noop} onClearEntity={noop} onWhy={noop} onSimulate={noop} onHistory={noop} />
);

afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockPut.mockReset(); mockGet.mockReset();
  document.body.innerHTML = "";
});

test("kunci bertanggal (risiko sedang): Simpan membuka dialog Berlaku sejak (bawaan hari ini) → tersimpan bertanggal",
  async () => {
    const onSave = jest.fn().mockResolvedValue(true);
    const item = kartu();
    await mount(pasang(item, onSave));
    expect(q(`cfg-sched-toggle-${item.key}`)).toBeNull();                 // tanggal dipilih di dialog, bukan kotak
    await click(q(`cfg-input-${item.key}`));
    expect(q(`cfg-efffrom-bertanggal-${item.key}`).textContent).toContain("Tanggal berlaku dipilih saat menyimpan.");
    await click(q(`cfg-save-${item.key}`));
    expect(onSave).not.toHaveBeenCalled();
    expect(q(`cfg-berlaku-${item.key}`)).not.toBeNull();
    expect(q(`cfg-berlaku-${item.key}-date`).value).toBe(todayWib());
    expect(q(`cfg-berlaku-${item.key}-note`).textContent).toBe(KALIMAT_TANGGAL);
    expect(KALIMAT_TANGGAL).toBe("Dokumen bertanggal sebelum tanggal ini tetap memakai nilai lama.");
    expect(q(`cfg-berlaku-${item.key}-change`).textContent).toContain("untuk PT KSC");
    await submitForm(`cfg-berlaku-${item.key}-save`);
    expect(onSave).toHaveBeenCalledWith({ key: item.key, value: true, scope_type: "entity", scope_id: "ent_ksc",
      reason: "", effective_from: todayWib() }, { bertanggal: true });
  });

test("tombol cepat Awal bulan ini → tanggal mundur ke tanggal 1 bulan berjalan", async () => {
  const onSave = jest.fn().mockResolvedValue(true);
  const item = kartu();
  await mount(pasang(item, onSave));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  await click(q(`cfg-berlaku-${item.key}-month`));
  expect(q(`cfg-berlaku-${item.key}-date`).value).toBe(awalBulanIni());
  expect(awalBulanIni()).toBe(`${todayWib().slice(0, 7)}-01`);
  if (awalBulanIni() < todayWib()) expect(q(`cfg-berlaku-${item.key}-mundur`)).not.toBeNull();
  await submitForm(`cfg-berlaku-${item.key}-save`);
  expect(onSave.mock.calls[0][0].effective_from).toBe(awalBulanIni());
});

test("kunci bertanggal berisiko tinggi: dampak tampil di dialog yang sama (tanpa konfirmasi kedua)", async () => {
  const onSave = jest.fn().mockResolvedValue(true);
  const item = kartu({ key: "tax.ppn_uji", label: "Tarif PPN", risk: "high", requires_reason: false,
    impact: "Mengubah PPN dokumen yang bertanggal sejak tanggal berlaku." });
  await mount(pasang(item, onSave));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  expect(q(`cfg-confirm-save-${item.key}`)).toBeNull();
  expect(q(`cfg-berlaku-${item.key}-impact`).textContent).toContain("bertanggal sejak tanggal berlaku");
  await click(q(`cfg-berlaku-${item.key}-cancel`));
  expect(onSave).not.toHaveBeenCalled();
  expect(q(`cfg-berlaku-${item.key}`)).toBeNull();
});

test("kunci tidak bertanggal berisiko rendah: langsung tersimpan tanpa dialog", async () => {
  const onSave = jest.fn().mockResolvedValue(true);
  const item = kartu({ key: "sales.uji", bertanggal: false, risk: "low" });
  await mount(pasang(item, onSave));
  await click(q(`cfg-input-${item.key}`));
  expect(q(`cfg-sched-toggle-${item.key}`)).not.toBeNull();
  await click(q(`cfg-save-${item.key}`));
  expect(q(`cfg-berlaku-${item.key}`)).toBeNull();
  expect(onSave).toHaveBeenCalledWith({ key: "sales.uji", value: true, scope_type: "entity", scope_id: "ent_ksc",
    reason: "", effective_from: "" }, { bertanggal: false });
});

test("kartu aturan khusus (lapisan per pelanggan/barang/lokasi): kunci bertanggal juga lewat dialog", async () => {
  const item = kartu({ key: "hr.overtime.uji2", scopes: ["global", "entity", "location"], can_edit: true,
    layer_value: null, inherited_value: false });
  mockGet.mockResolvedValue({ data: { items: [item], total: 1 } });
  mockPut.mockResolvedValue({ data: { count: 1 } });
  await mount(<ScopedRulesSection scopeType="customer" scopeId="cus_a" scopeLabel="Toko Abadi" entityId="ent_ksc" />);
  await click(q(`scoped-${item.key}-edit`));
  await click(q(`scoped-${item.key}-input`));
  await click(q(`scoped-${item.key}-save`));
  expect(mockPut).not.toHaveBeenCalled();
  expect(q(`scoped-${item.key}-berlaku-note`).textContent).toBe(KALIMAT_TANGGAL);
  await submitForm(`scoped-${item.key}-berlaku-save`);
  expect(mockPut).toHaveBeenCalledWith("/api/config/values", { items: [{ key: item.key, value: true,
    scope_type: "customer", scope_id: "cus_a", reason: "", effective_from: todayWib() }] });
});
