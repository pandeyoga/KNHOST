// G6-A (VB-3, MK-1) — layar Tagihan Berulang / Jurnal Berulang, label draf berulang, satuan butir tutup buku baru, dan
// panel rekonsiliasi WIP makloon. Wewenang tombol dari izin (`can`), bukan nama peran.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RecurringTemplatesView from "../recurring/RecurringTemplatesView";
import MakloonWipReconPanel, { statusCocok } from "../MakloonWipReconPanel";
import { checkValueText } from "../ClosingChecklistPanel";
import { formatCurrency } from "../../../utils/formatters";
import { labelBerulang, labelPeriode, teksDrafTerakhir, totalJurnal } from "../recurring/recurringShared";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const TEMPLAT = { id: "rtpl_1", kind: "tagihan", name: "Sewa gudang Soreang", vendor_name: "PT Sewa Jaya", total: 800000,
  nominal_mode: "perkiraan", hari_terbit: 5, berakhir: "2027-12-31", next_period: "2026-12", status: "aktif",
  status_label: "Aktif", draf_terakhir: { id: "vbill_rec_x", nomor: "VB-00012", period: "2026-11", status: "draft" } };
const REKON = { dinilai_per: "2026-11-30",
  wip: { akun: "1-1350", saldo_akun: 5350000, roll_di_mitra: 5000000, terikat_langkah: 4000000, roll_yatim: 1000000,
    jasa_murni_tertunda: 250000, buku_pembantu: 5250000, selisih: 100000, cocok: false },
  gr_ir: { akun: "2-1150", saldo_akun: 1050000, po: 0, makloon: 900000, potongan_kontrabon: 100000, tak_terhubung: 50000,
    tagihan_jasa_menunggu_faktur: 900000, selisih_makloon: 0, selisih: 50000, cocok: false },
  per_spk: [{ mko_id: "mko_1", mko_number: "MKO-001", status: "in_process", nilai_di_mitra: 4000000,
    jasa_murni_tertunda: 250000, nilai_wip: 4250000 }] };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
async function tunggu() { await act(async () => { jest.advanceTimersByTime(400); }); await flush(); }

beforeEach(() => {
  jest.useFakeTimers({ doNotFake: ["queueMicrotask", "nextTick", "setImmediate"] });
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.includes("/finance/closing/wip-makloon") ? REKON
      : url.includes("/recurring-bills/") ? { ...TEMPLAT, draf: [], riwayat: [] }
        : { items: [TEMPLAT], total: 1, page: 1, page_size: 20 } }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
  jest.useRealTimers();
});

test("teks bantu: periode, label draf berulang, total jurnal, draf terakhir", () => {
  expect(labelPeriode("2026-12")).toBe("Des 2026");
  expect(labelBerulang({ recurring_template_id: "rtpl_1", period: "2026-12" })).toBe("Berulang · Des 2026");
  expect(labelBerulang({ id: "vb_biasa" })).toBe("");
  expect(totalJurnal([{ debit: "500000" }, { credit: 500000 }])).toEqual({ debit: 500000, credit: 500000, seimbang: true });
  expect(totalJurnal([{ debit: 1 }, { credit: 2 }]).seimbang).toBe(false);
  expect(teksDrafTerakhir(TEMPLAT.draf_terakhir)).toBe("VB-00012 · Nov 2026 · draf");
  expect(teksDrafTerakhir(null)).toBe("—");
});

test("daftar Tagihan Berulang: kolom, dan tombol menurut izin", async () => {
  await mount(<RecurringTemplatesView kind="tagihan" selectedEntity="ent_ksc"
    currentUser={{ id: "u1", role: "custom", permissions: { expense_bill: ["view", "create", "update"] } }} />);
  await tunggu();
  const panggil = mockGet.mock.calls.find(([u]) => u === "/api/recurring-bills");
  expect(panggil && panggil[1].params).toMatchObject({ status: "aktif", page: 1 });
  const row = q("recurring-row-rtpl_1");
  expect(row.textContent).toContain("Sewa gudang Soreang");
  expect(row.textContent).toContain("PT Sewa Jaya");
  expect(row.textContent).toContain("perkiraan");
  expect(q("recurring-last-rtpl_1").textContent).toBe("VB-00012 · Nov 2026 · draf");
  expect(row.textContent).toContain("Des 2026");
  expect(q("recurring-add-tagihan")).toBeTruthy();
  await act(async () => { q("recurring-menu-rtpl_1").click(); });   // G7-L5: aksi baris dalam satu menu
  expect(q("recurring-pause-rtpl_1")).toBeTruthy();
});

test("tanpa izin ubah/buat: tombol tidak tampil (lihat saja)", async () => {
  await mount(<RecurringTemplatesView kind="tagihan" selectedEntity="ent_ksc"
    currentUser={{ id: "u2", role: "custom", permissions: { expense_bill: ["view"] } }} />);
  await tunggu();
  expect(q("recurring-row-rtpl_1")).toBeTruthy();
  expect(q("recurring-add-tagihan")).toBeNull();
  expect(q("recurring-menu-rtpl_1")).toBeNull();
  expect(q("recurring-edit-rtpl_1")).toBeNull();
});

test("Jurnal Berulang memakai jalur & izin akuntansi", async () => {
  await mount(<RecurringTemplatesView kind="jurnal" selectedEntity="ent_ksc"
    currentUser={{ id: "u3", role: "custom", permissions: { accounting: ["view", "create"] } }} />);
  await tunggu();
  expect(mockGet.mock.calls.some(([u]) => u === "/api/recurring-journals")).toBe(true);
  expect(q("recurring-add-jurnal")).toBeTruthy();
});

test("satuan butir tutup buku baru", () => {
  expect(checkValueText({ key: "kas_menunggu", status: "warning", value: 3 })).toBe("3 dokumen");
  // Putaran perbaikan 1 — nilai butir WIP makloon & GR/IR = jumlah selisih dalam rupiah (spesifikasi T6).
  expect(checkValueText({ key: "wip_makloon_cocok", status: "warning", value: 150000 })).toBe(formatCurrency(150000));
  expect(checkValueText({ key: "wip_makloon_cocok", status: "warning", value: "••••" })).toBe("••••");
  expect(checkValueText({ key: "draf_berulang", status: "warning", value: 4 })).toBe("4 draf");
  expect(checkValueText({ key: "hutang_cocok", status: "ok", value: 0 })).toBe("");
});

test("panel rekonsiliasi WIP makloon menampilkan selisih per akun dan nilai WIP per SPK", async () => {
  expect(statusCocok({ cocok: true })).toBe("Cocok");
  await mount(<MakloonWipReconPanel selectedEntity="ent_ksc" />);
  await flush();
  expect(mockGet.mock.calls.find(([u]) => u === "/api/finance/closing/wip-makloon")[1].params).toEqual({ entity_id: "ent_ksc" });
  expect(q("wip-recon-wip-status").textContent).toContain("Berselisih");
  expect(q("wip-recon-wip-selisih").textContent).toContain("100.000");
  expect(q("wip-recon-grir-selisih").textContent).toContain("50.000");
  expect(q("wip-recon-grir-potongan").textContent).toContain("100.000");
  expect(q("wip-recon-spk").textContent).toContain("MKO-001");
  expect(q("wip-recon-spk").textContent).toContain("4.250.000");
});

test("panel rekonsiliasi: mode Semua PT meminta pilih PT, tanpa memanggil server", async () => {
  await mount(<MakloonWipReconPanel selectedEntity="all" />);
  expect(q("wip-recon-pick-pt")).toBeTruthy();
  expect(mockGet).not.toHaveBeenCalled();
});
