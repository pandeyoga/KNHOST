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
import { ChangeHistoryInline } from "../settings/config/ConfigDrawers";
// eslint-disable-next-line import/first
import { KALIMAT_TANGGAL, awalBulanIni, pesanTersimpanBertanggal, waktuBerlaku } from "../settings/config/BerlakuSejakModal";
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
      reason: "", effective_from: todayWib(), dilihat: false }, { bertanggal: true });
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
    reason: "", effective_from: "", dilihat: false }, { bertanggal: false });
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
    scope_type: "customer", scope_id: "cus_a", reason: "", dilihat: null, effective_from: todayWib() }] });
});

// ── Tinjauan akhir G3 (B-I1, B-M1) — tulisan mundur ke tanggal sebelum nilai lain yang sudah berlaku ───────────────
const nb = (s) => String(s || "").replace(/[  ]/g, " ");
const pratinjau = (tertutup, dari = false) => (url, opt) => Promise.resolve({ data: url === "/api/config/explain"
  ? { pratinjau_tulisan: { dari, tertutup_sesudah: tertutup }, _params: opt?.params } : {} });

test("B-I1 — nilai lain sudah berlaku sesudah tanggal: peringatan rentang + Simpan menunggu pilihan (isi celah)", async () => {
  mockGet.mockImplementation(pratinjau([{ id: "r1", effective_from: "2026-11-20", value: false, cleared: false,
    terjadwal: false }]));
  const onSave = jest.fn().mockResolvedValue(true);
  const item = kartu({ value: false });
  await mount(pasang(item, onSave));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  const panggil = mockGet.mock.calls.find(([u]) => u === "/api/config/explain");
  expect(panggil[1].params).toEqual({ key: item.key, at: todayWib(), scope_type: "entity", scope_id: "ent_ksc",
    entity_id: "ent_ksc" });
  const tutup = q(`cfg-berlaku-${item.key}-tertutup`);
  expect(nb(tutup.textContent)).toMatch(/Sudah ada nilai .* yang berlaku sejak 20 Nov 2026\. Nilai baru hanya berlaku .* sampai sebelum 20 Nov 2026/);
  expect(q(`cfg-berlaku-${item.key}-save`).disabled).toBe(true);          // konfirmasi tegas: pilih dulu
  await click(q(`cfg-berlaku-${item.key}-celah-input`));
  expect(q(`cfg-berlaku-${item.key}-save`).disabled).toBe(false);
  await submitForm(`cfg-berlaku-${item.key}-save`);
  expect(onSave).toHaveBeenCalledWith({ key: item.key, value: true, scope_type: "entity", scope_id: "ent_ksc",
    reason: "", effective_from: todayWib(), dilihat: false }, { bertanggal: true });
});

test("B-I1 — pilihan Berlakukan juga sejak T mengirim tanggal titik itu; jadwal masa depan hanya disebut", async () => {
  mockGet.mockImplementation(pratinjau([
    { id: "r1", effective_from: "2026-11-20T03:15:00+00:00", value: false, cleared: false, terjadwal: false },
    { id: "r2", effective_from: "2027-01-01", value: false, cleared: false, terjadwal: true }]));
  const onSave = jest.fn().mockResolvedValue(true);
  const item = kartu({ value: false });
  await mount(pasang(item, onSave));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  expect(nb(q(`cfg-berlaku-${item.key}-juga`).textContent)).toContain("juga sejak 20 Nov 2026, 10.15 WIB");
  await click(q(`cfg-berlaku-${item.key}-juga-input`));
  await submitForm(`cfg-berlaku-${item.key}-save`);
  expect(onSave.mock.calls[0][1]).toEqual({ bertanggal: true, juga_sejak: ["2026-11-20T03:15:00+00:00"] });
  // hanya jadwal masa depan (nilai lain) → kalimat saja, Simpan tidak menunggu pilihan
  await act(async () => { roots[0].unmount(); }); roots = []; document.body.innerHTML = "";
  mockGet.mockImplementation(pratinjau([{ id: "r2", effective_from: "2027-01-01", value: false, cleared: false,
    terjadwal: true }]));
  const onSave2 = jest.fn().mockResolvedValue(true);
  await mount(pasang(item, onSave2));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  expect(q(`cfg-berlaku-${item.key}-tertutup`)).toBeNull();
  expect(nb(q(`cfg-berlaku-${item.key}-terjadwal-ada`).textContent)).toContain("mulai 01 Jan 2027");
  expect(q(`cfg-berlaku-${item.key}-save`).disabled).toBe(false);
  // titik sesudahnya bernilai SAMA dengan nilai baru → tidak membatasi, tanpa peringatan
  await act(async () => { roots[0].unmount(); }); roots = []; document.body.innerHTML = "";
  mockGet.mockImplementation(pratinjau([{ id: "r3", effective_from: "2026-11-20", value: true, cleared: false,
    terjadwal: false }]));
  await mount(pasang(item, onSave2));
  await click(q(`cfg-input-${item.key}`));
  await click(q(`cfg-save-${item.key}`));
  expect(q(`cfg-berlaku-${item.key}-tertutup`)).toBeNull();
});

test("B-I1 — aturan khusus: Berlakukan juga sejak T = dua baris dalam satu simpan", async () => {
  const item = kartu({ key: "hr.overtime.uji3", scopes: ["global", "entity", "customer"], can_edit: true,
    layer_value: null, inherited_value: false });
  mockGet.mockImplementation((url, opt) => (url === "/api/config/explain"
    ? pratinjau([{ id: "r1", effective_from: "2026-11-20", value: false, cleared: false, terjadwal: false }])(url, opt)
    : Promise.resolve({ data: { items: [item], total: 1 } })));
  mockPut.mockResolvedValue({ data: { count: 2 } });
  await mount(<ScopedRulesSection scopeType="customer" scopeId="cus_a" scopeLabel="Toko Abadi" entityId="ent_ksc" />);
  await click(q(`scoped-${item.key}-edit`));
  await click(q(`scoped-${item.key}-input`));
  await click(q(`scoped-${item.key}-save`));
  await click(q(`scoped-${item.key}-berlaku-juga-input`));
  await submitForm(`scoped-${item.key}-berlaku-save`);
  const isi = { key: item.key, value: true, scope_type: "customer", scope_id: "cus_a", reason: "", dilihat: null };
  expect(mockPut).toHaveBeenCalledWith("/api/config/values", { items: [{ ...isi, effective_from: todayWib() },
    { ...isi, effective_from: "2026-11-20" }] });
});

test("B-I1 / B-M1 — pesan simpan menyebut rentang; waktu berlaku tanggal saja = 00.00 WIB (bukan 07.00)", () => {
  expect(nb(pesanTersimpanBertanggal("2026-11-10", { berlaku_sampai: { effective_from: "2026-11-20", value: 2,
    cleared: false } }, (v) => `${v} %`))).toBe("Tersimpan. Berlaku untuk dokumen bertanggal 10 Nov 2026 sampai sebelum "
    + "20 Nov 2026; dokumen sebelum 10 Nov 2026 tetap memakai nilai lama, sejak 20 Nov 2026 tetap 2 %.");
  expect(nb(pesanTersimpanBertanggal("2026-11-10", { berlaku_sampai: null }))).toBe("Tersimpan. Berlaku untuk dokumen "
    + "bertanggal mulai 10 Nov 2026; dokumen sebelum tanggal itu tetap memakai nilai lama.");
  expect(nb(waktuBerlaku("2027-01-01"))).toBe("01 Jan 2027");
  expect(nb(waktuBerlaku("2027-01-01T00:00"))).toBe("01 Jan 2027");
  expect(nb(waktuBerlaku("2027-01-01T08:30"))).toBe("01 Jan 2027, 08.30 WIB");
  expect(nb(waktuBerlaku("2026-12-31T17:00:00+00:00"))).toBe("01 Jan 2027");
});

test("B-M1 — kartu: jadwal bertanggal tertulis tanpa jam 07.00; nilai bertanggal menyebut sejak kapan", async () => {
  const item = kartu({ value: true, effective_from: "2026-11-20",
    scheduled: [{ id: "s1", scope_type: "entity", scope_id: "ent_ksc", value: false, effective_from: "2027-01-01" }] });
  await mount(pasang(item, jest.fn()));
  const jadwal = nb(q(`cfg-sched-row-${item.key}-0`).textContent);
  expect(jadwal).toContain("mulai 01 Jan 2027");
  expect(jadwal).not.toContain("07.00");
  expect(nb(q(`cfg-value-sejak-${item.key}`).textContent)).toBe("Berlaku sejak 20 Nov 2026");   // G7-L6 — kalimat utuh
});

test("B-I1 — riwayat kunci bertanggal: dari = nilai pada tanggal berlaku, rentang sampai titik ubah berikutnya", async () => {
  const dasar = { key: "hr.bpjs.kes_uji", label: "Iuran kesehatan karyawan", type: "decimal", unit: "", options: [],
    scope_type: "global", scope_id: "", changed_by: "SDM", changed_at: "2026-11-30T03:00:00+00:00", reason: "koreksi",
    bertanggal: true, tertimpa: false };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/config/history" ? { total: 3, rows: [
    { ...dasar, id: "h1", value: 2.5, prev_value: 2, nilai_pada_tanggal: 1, effective_from: "2026-11-10",
      berlaku_sampai: { effective_from: "2026-11-20", value: 2, cleared: false } },
    { ...dasar, id: "h2", value: 2, prev_value: 1, nilai_pada_tanggal: 1, effective_from: "2026-11-20", berlaku_sampai: null },
    { ...dasar, id: "h3", value: 3, prev_value: 1, effective_from: "2026-11-20", berlaku_sampai: null, tertimpa: true },
  ] } : {} }));
  await mount(<ChangeHistoryInline entities={[]} groups={[]} />);
  const baris = (id) => nb(q(`cfg-history-row-${id}`).textContent);
  const dari = (id) => nb(q(`cfg-history-row-${id}`).querySelector(".cfg-from").textContent);
  expect(dari("h1")).toBe("1");                                            // nilai pada 10 Nov, bukan 2 (prev_value)
  expect(dari("h3")).toBe("1");                                            // baris lama tanpa isian → prev_value
  expect(baris("h1")).toContain("1 → 2,5");
  expect(nb(q("cfg-history-rentang-h1").textContent)).toBe("Berlaku 10 Nov 2026 sampai sebelum 20 Nov 2026 (sejak itu 2)");
  expect(nb(q("cfg-history-rentang-h2").textContent)).toBe("Berlaku 20 Nov 2026 dan sesudahnya");
  expect(nb(q("cfg-history-rentang-h3").textContent)).toContain("Tidak pernah berlaku");
});
