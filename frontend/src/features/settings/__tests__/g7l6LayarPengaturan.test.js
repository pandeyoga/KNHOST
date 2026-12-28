// G7-L6 — kebiasaan yang sama di setiap layar Pengaturan: kepala tabel tetap terbaca saat belum ada isi, klik baris membuka
// rincian, dan form yang sudah diisi bertanya dulu sebelum ditutup. Berikut isi khas tiap layar yang dulu tidak ada.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockKirim = jest.fn();
const mockTanya = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", BACKEND_URL: "",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockKirim("post", ...a), put: (...a) => mockKirim("put", ...a),
    patch: (...a) => mockKirim("patch", ...a), delete: (...a) => mockKirim("delete", ...a), defaults: { headers: { common: {} } } },
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../services/confirmService", () => ({
  askConfirm: (...a) => mockTanya(...a), askReason: (...a) => mockTanya(...a),
}));
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value ?? ""} disabled={p.disabled} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../rfid/useRfidLive", () => ({ ...jest.requireActual("../../rfid/useRfidLive"), useRfidLive: () => {} }));

/* eslint-disable import/first */
import EntityList from "../entities/EntityList";
import AccountFormDrawer from "../entities/AccountFormDrawer";
import EntityWizard from "../entities/EntityWizard";
import EntityMasterKindPanel from "../masters/EntityMasterKindPanel";
import GradeMasterView, { akibatGrade } from "../masters/GradeMasterView";
import DivisionsView from "../../designer/DivisionsView";
import ReturnPoliciesView from "../../sales/ReturnPoliciesView";
import AmendmentReasonsPanel from "../../finance/amendments/AmendmentReasonsPanel";
import ReconRulesPanel from "../../finance/bank/ReconRulesPanel";
import GLAccountMappingView, { urutkanPemetaan } from "../../finance/GLAccountMappingView";
import AttendanceSetupView, { hariKerja } from "../../hr/AttendanceSetupView";
import HolidaysView, { gabungLibur, namaHari } from "../../hr/HolidaysView";
import RfidDevicesView from "../../rfid/RfidDevicesView";
import AppNavContext from "../../../context/AppNavContext";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";
import { setAccessContext } from "../../../config/roles";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 8) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const click = async (id) => { const el = q(id); if (!el) throw new Error(`tidak ada: ${id}`); await act(async () => { el.click(); }); await flush(); };
const ketik = async (id, nilai) => {
  const el = q(id);
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : el.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(2);
};

const PT = [{ id: "ent_ksc", short_name: "KSC", legal_name: "PT Kain Sejahtera Cemerlang", status: "active" },
  { id: "ent_kanda", short_name: "KANDA", legal_name: "PT Kanda Tekstil", status: "active" }];
const IZIN = { entity: ["view", "create", "update"], user: ["view", "create", "update"], rnd: ["view", "manage_org"],
  sales_return: ["view", "policy"], finance_amendment: ["view", "admin"], gl_mapping: ["view", "update"], hr: ["view", "manage_attendance"],
  rfid_device: ["view", "configure"], quality: ["view", "configure"], product: ["view", "create", "update"], settings: ["view", "update"],
  grade_master: ["view", "create", "update", "activate"] };
const USER = { role: "admin", permissions: IZIN };
let akar = null;
async function pasang(el, { peta = {}, pt = "ent_ksc" } = {}) {
  mockGet.mockImplementation((url) => {
    const k = Object.keys(peta).sort((a, b) => b.length - a.length).find((x) => String(url).startsWith(`/api${x}`));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
  setAccessContext({ role: "admin", permissions: IZIN });
  const host = document.createElement("div");
  document.body.appendChild(host);
  akar = createRoot(host);
  await act(async () => {
    akar.render(
      <AppNavContext.Provider value={{ role: "admin", go: jest.fn(), openDocument: () => {}, canOpen: () => true }}>
        <EntityScopeProvider selectedEntity={pt} entities={PT} canSwitch>{el}</EntityScopeProvider>
      </AppNavContext.Provider>);
  });
  await flush();
}
const lepas = async () => { if (akar) await act(async () => { akar.unmount(); }); akar = null; document.body.innerHTML = ""; };
beforeEach(() => { mockTanya.mockResolvedValue(false); mockKirim.mockResolvedValue({ data: {} }); });
afterEach(async () => { await lepas(); mockGet.mockReset(); mockKirim.mockReset(); mockTanya.mockReset(); });

const kepala = (id) => [...(q(id)?.querySelectorAll("th") || document.querySelectorAll(`[data-testid^="${id}"] th`))].map((t) => t.textContent);
const SHIFT = { id: "s1", name: "Shift Pagi", jam_in: "08:00", jam_out: "16:00", work_days: [1, 2, 3, 4, 5], grace_late_min: 5, break_min: 60, status: "active" };

// [layar, elemen, data kosong, data berisi, id tabel, kolom yang harus terbaca, id baris, id rincian, id tombol tambah, id isian, id tutup]
const LAYAR = [
  ["Kebijakan Retur", () => <ReturnPoliciesView currentUser={USER} entities={PT} />, {},
    { "/sales-return-policies": [{ id: "p1", name: "Retur umum", scope: "global", window_days: 21, restocking_fee_pct: 0, allowed_types: [], outcomes: [], active: true }] },
    "policy", "Kebijakan", "policy-row-p1", "policy-rincian", "create-policy-button", "policy-name-input", "policy-form-close"],
  ["Alasan Koreksi", () => <AmendmentReasonsPanel currentUser={USER} />, {},
    { "/amendment-reasons": [{ code: "salah_harga", label: "Salah harga", status: "active" }] },
    "amd-reasons", "Alasan", "amd-reason-row-salah_harga", "amd-reason-rincian", "amd-reason-new", "amd-reason-label", "amd-reason-form-close"],
  ["Grade Mutu", () => <GradeMasterView currentUser={USER} />, {},
    { "/master/grades": [{ code: "A", name: "A, terbaik", rank: 1, active: true, rolls_using: 1200, customers_minimum: 2 }] },
    "grade-master-table", "Urutan mutu", "grade-row-A", "grade-rincian", "grade-new", "grade-new-name", "grade-form-close"],
  ["Shift", () => <AttendanceSetupView currentUser={USER} selectedEntity="ent_ksc" />, {}, { "/hr/shifts": [SHIFT] },
    "setup", "Hari kerja", "setup-row-s1", "setup-rincian", "setup-create-button", "setup-name", "setup-drawer-close"],
  ["Kalender Libur", () => <HolidaysView />, { "/hr/holidays": { rows: [], total: 0 } },
    { "/hr/holidays": { rows: [{ id: "h1", entity_id: "ent_ksc", date: "2026-12-25", name: "Natal", kind: "nasional" }] } },
    "hr-holidays-table", "Tanggal", "hr-holidays-row-h1", "hr-holidays-rincian", "hr-holidays-add", "hr-holidays-form-name", "hr-holidays-form-close"],
];

describe("setiap layar daftar", () => {
  test.each(LAYAR)("%s: kepala tabel ada saat kosong; baris → rincian; form terisi bertanya sebelum ditutup",
    async (_, el, kosong, isi, tabel, kolom, baris, rincian, tambah, isian, tutup) => {
      await pasang(el(), { peta: kosong });
      expect(kepala(tabel).join("|")).toContain(kolom);
      await lepas();
      await pasang(el(), { peta: isi });
      await click(baris);
      expect(q(rincian)).not.toBeNull();
      await lepas();
      await pasang(el(), { peta: isi });
      await click(tambah);
      await click(tutup);                                   // belum diisi → langsung tertutup, tidak ditanya
      expect(mockTanya).not.toHaveBeenCalled();
      expect(q(isian)).toBeNull();
      await click(tambah);
      await ketik(isian, "Uji coba");
      await click(tutup);
      expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
      expect(q(isian)).not.toBeNull();                      // "Lanjut mengisi" → isian tetap
    });
});

describe("Perusahaan & pengguna", () => {
  const ROWS = [{ ...PT[0], doc_prefix: "KSC", type: "PT", is_pkp: true, user_count: 9, readiness: { percent: 100, missing: [], warehouse_count: 3 } },
    { ...PT[1], doc_prefix: "KND", type: "CV", user_count: 1, readiness: { percent: 80, missing: ["alamat", "kop"], warehouse_count: 0 } }];
  test("Profil PT: kepala tabel saat kosong, kesiapan jadi satu lencana, jenis dicari lewat kotak cari, klik baris = buka", async () => {
    await pasang(<EntityList entities={[]} canManage />);
    expect(kepala("entity-list-table")).toEqual(expect.arrayContaining(["Nama", "Kode dokumen", "Kesiapan", "Status"]));
    await lepas();
    const buka = jest.fn();
    await pasang(<EntityList entities={ROWS} canManage onOpen={buka} />);
    expect(q("entity-readiness-ent_ksc").textContent).toBe("Siap");
    expect(q("entity-readiness-ent_kanda").textContent).toBe("Kurang 2 hal");
    await ketik("entity-search-input", "cv");
    expect(q("entity-row-ent_ksc")).toBeNull();
    await click("entity-row-ent_kanda");
    expect(buka).toHaveBeenCalledWith("ent_kanda");
  });

  test("Tambah akun & Tambah PT: isian yang belum disimpan ditanya dulu; form kosong langsung tertutup", async () => {
    const tutup = jest.fn();
    await pasang(<AccountFormDrawer entities={PT} selectedEntity="ent_ksc" onClose={tutup} />);
    await click("account-form-cancel");
    expect(tutup).toHaveBeenCalledTimes(1);
    await ketik("account-form-name", "Rina");
    await click("account-form-close");
    expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
    expect(tutup).toHaveBeenCalledTimes(1);
    mockTanya.mockResolvedValue(true);
    await click("account-form-cancel");
    expect(tutup).toHaveBeenCalledTimes(2);
    await lepas();
    mockTanya.mockReset(); mockTanya.mockResolvedValue(false);
    const batal = jest.fn();
    await pasang(<EntityWizard entities={PT} onClose={batal} />, { peta: { "/enums": { values: [] }, "/config": { items: [] } } });
    await ketik("entity-wizard-short-input", "BARU");
    await click("entity-wizard-cancel");
    expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
    expect(batal).not.toHaveBeenCalled();
  });

  test("Tim R&D: satu daftar orang; klik orang = pilih divisinya; tabel tetap berkepala saat kosong", async () => {
    const peta = (members) => ({ "/rnd/divisions/members": members, "/rnd/divisions": { divisions: [{ id: "d1", name: "Desain Motif" }] } });
    await pasang(<DivisionsView currentUser={USER} selectedEntity="ent_ksc" />, { peta: peta([]) });
    expect(kepala("rnd-divisions-members").length).toBeGreaterThan(1);
    await lepas();
    await pasang(<DivisionsView currentUser={USER} selectedEntity="ent_ksc" />,
      { peta: peta([{ name: "Sari", role: "designer", division: "" }, { name: "Bima", role: "rnd", division: "d1", division_name: "Desain Motif" }]) });
    await click("rnd-member-row-Sari");
    await ketik("rnd-member-division-Sari", "d1");
    await click("rnd-member-form-submit");
    expect(mockKirim).toHaveBeenCalledWith("put", "/api/rnd/divisions/members", { name: "Sari", division: "d1" }, expect.anything());
    expect(q("rnd-divisions-msg").textContent).toContain("Sari ditempatkan di Desain Motif");
  });

  test("Master per PT: kepala tabel ada saat belum ada baris; form baris baru yang terisi ditanya dulu", async () => {
    await pasang(<EntityMasterKindPanel kind="payment-terms" entities={PT} selectedEntity="ent_ksc" />,
      { peta: { "/entity-masters/payment-terms": { label: "Syarat Bayar", rows: [], can: { create: true, update: true }, manage: true } } });
    expect(kepala("em").length).toBeGreaterThan(1);
    await click("em-toggle-create");
    await ketik("em-form-name", "Tempo 45 hari");
    await click("em-create-form-close");
    expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
  });

  test("Master per PT: hanya isian yang diubah yang dikirim; simpanan rekan yang lebih dulu tidak tertimpa", async () => {
    const baris = { id: "pt1", code: "NET30", name: "Tempo 30", net_days: 30, dp_percent: 0, active: true, notes: "",
      entity_id: "ent_ksc", entity_scope: "entity", owner_label: "KSC", is_active: true, can_edit_here: true };
    await pasang(<EntityMasterKindPanel kind="payment-terms" entities={PT} selectedEntity="ent_ksc" />,
      { peta: { "/entity-masters/payment-terms": { label: "Syarat Bayar", rows: [baris], can: { update: true }, manage: true } } });
    await click("em-edit-pt1");
    await click("em-form-save");
    expect(mockKirim).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain("Belum ada isian yang diubah.");
    mockKirim.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: "Jatuh tempo (hari) sudah diubah Budi.",
      isian: [{ field: "net_days", label: "Jatuh tempo (hari)", oleh: "Budi", pada: "" }], terkini: { net_days: 45 } } } } });
    await ketik("em-form-net_days", "60");
    await click("em-form-save");
    expect(mockKirim).toHaveBeenLastCalledWith("patch", "/api/entity-masters/payment-terms/pt1", { data: { net_days: 60 }, dilihat: { net_days: 30 } });
    expect(q("em-create-form-isian").textContent).toContain("sudah diubah Budi");
    await click("em-create-form-tetap");
    await click("em-form-save");
    expect(mockKirim).toHaveBeenLastCalledWith("patch", "/api/entity-masters/payment-terms/pt1", { data: { net_days: 60 }, dilihat: { net_days: 45 } });
  });
});

describe("Keuangan", () => {
  const baris = (key, status) => ({ key, label: `Kebutuhan ${key}`, module: "sales", status, source: "default", account_code: status === "unset" ? "" : "4100",
    account_name: "Penjualan", used_by: ["Faktur"], used_when: "Faktur terbit",
    allowed_type_labels: ["Pendapatan"], example: { debit: "Piutang Usaha", credit: "Penjualan" } });
  test("Pemetaan Akun: yang belum diatur paling atas, dan bisa langsung dipilih akunnya", async () => {
    expect(urutkanPemetaan([baris("a", "ok"), baris("b", "inactive"), baris("c", "unset"), baris("d", "ok")]).map((r) => r.key))
      .toEqual(["c", "b", "a", "d"]);
    const data = { rows: [baris("a", "ok"), baris("c", "unset")], summary: { total: 2, unset: 1 }, modules: [] };
    await pasang(<GLAccountMappingView currentUser={USER} />, { peta: { "/gl/account-mappings": data } });
    const urut = [...document.querySelectorAll('[data-testid^="glmap-row-"]')].map((r) => r.getAttribute("data-testid"));
    expect(urut).toEqual(["glmap-row-c", "glmap-row-a"]);
    expect(q("glmap-edit-c").textContent).toBe("Pilih akun");
    await click("glmap-row-a");
    expect(q("glmap-rincian")).not.toBeNull();
  });

  test("Aturan pencocokan bank: tidak ada tombol Setujui di daftar; contoh mutasi dulu, baru Setujui di rincian", async () => {
    const aturan = [{ id: "r1", status: "suggested", direction: "in", counterparty: "Toko Wijaya", desc_key: "TRF WIJAYA", hits: 3 }];
    await pasang(<ReconRulesPanel rules={aturan} onReload={jest.fn()} onError={jest.fn()} onNotify={jest.fn()} />,
      { peta: { "/bank-reconciliation/rules/r1/matches": { waiting: 2, matched: 3, account_name: "BCA KSC",
        rows: [{ id: "m1", stmt_date: "2026-12-01", description: "TRF WIJAYA 01", amount: 500000 }] } } });
    expect(q("recon-rule-activate-r1")).toBeNull();
    await click("recon-rule-r1");
    expect(q("recon-rule-contoh-jumlah").textContent).toContain("2 mutasi menunggu dicocokkan di BCA KSC");
    expect(q("recon-rule-contoh-tabel").textContent).toContain("TRF WIJAYA 01");
    await click("recon-rule-activate-r1");
    expect(mockKirim).toHaveBeenCalledWith("post", "/api/bank-reconciliation/rules/r1/decide", { action: "activate", dari: "suggested" });
  });
});

describe("Gudang, mutu, SDM", () => {
  test("menonaktifkan grade menyebut akibatnya dengan angka", () => {
    const t = akibatGrade({ code: "B", active: true, rolls_using: 1200, customers_minimum: 2 });
    expect(t).toContain("1.200 roll yang sudah ber-grade B tidak berubah");
    expect(t).toContain("2 pelanggan mensyaratkan mutu terendah B");
    expect(akibatGrade({ code: "C", active: true, rolls_using: 0 })).toContain("Belum ada roll yang memakainya.");
    expect(akibatGrade({ code: "C", active: false })).toContain("kembali bisa dipilih");
  });

  test("hari kerja dibaca sebagai kalimat", () => {
    expect(hariKerja([5, 1, 2, 3, 4])).toBe("Sen sampai Jum");
    expect(hariKerja([1, 3, 5])).toBe("Sen, Rab, Jum");
    expect(hariKerja([])).toBe("Belum dipilih");
  });

  test("hari libur: nama hari, dan libur yang sama di beberapa PT digabung satu baris", () => {
    expect(namaHari("2026-12-25")).toBe("Jumat");
    const g = gabungLibur([{ id: "1", entity_id: "ent_ksc", date: "2026-12-25", name: "Natal", kind: "nasional" },
      { id: "2", entity_id: "ent_kanda", date: "2026-12-25", name: "Natal", kind: "nasional" },
      { id: "3", entity_id: "ent_ksc", date: "2026-12-26", name: "Cuti bersama", kind: "cuti_bersama" }]);
    expect(g).toHaveLength(2);
  });

  test("satu hari libur ditambahkan untuk beberapa PT sekaligus", async () => {
    await pasang(<HolidaysView />, { peta: { "/hr/holidays": { rows: [], total: 0 } } });
    await click("hr-holidays-add");
    expect(q("hr-holidays-form-pt-ent_ksc").checked).toBe(true);
    expect(q("hr-holidays-form-pt-ent_kanda").checked).toBe(false);
    await click("hr-holidays-form-pt-ent_kanda");
    expect(q("hr-holidays-form-pt-ent_kanda").checked).toBe(true);
  });

  test("Perangkat RFID: keadaan ditulis apa adanya; aksi berat hanya di rincian", async () => {
    const alat = { id: "d1", name: "Gerbang 1", code: "GT-01", type: "gate", enabled: true, status: "offline", has_api_key: true, warehouse_id: "w1" };
    await pasang(<RfidDevicesView currentUser={USER} />, { peta: { "/rfid/devices": { devices: [], total: 0 }, "/warehouses": [] } });
    expect(kepala("rfid-device").length).toBeGreaterThan(1);
    await lepas();
    await pasang(<RfidDevicesView currentUser={USER} />, { peta: { "/rfid/devices": { devices: [alat], total: 1 }, "/warehouses": [] } });
    expect(q("rfid-device-status-d1").textContent).not.toBe("Menyala");
    expect(q("rfid-del-device-d1")).toBeNull();
    await click("rfid-device-d1");
    expect(q("rfid-device-rincian")).not.toBeNull();
    expect(q("rfid-del-device-d1")).not.toBeNull();
    expect(q("rfid-apikey-d1").textContent).toBe("Ganti kunci");
  });
});
