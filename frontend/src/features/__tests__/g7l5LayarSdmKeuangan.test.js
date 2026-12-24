// G7-L5 — layar SDM dan keuangan bertata letak baku, sisi layar tanpa peramban:
//  · klik baris membuka rincian; alasan dan sisa cuti terlihat sebelum menyetujui; gaji yang disembunyikan tetap "•••";
//  · kartu "Belum absen" = jumlah dari server, membuka daftarnya, dan menyebut hari libur;
//  · KPI "makin kecil makin baik" punya arah sendiri, baris lama yang arahnya belum dipilih diberi tanda;
//  · Posting Gagal: "Buka dokumen" membuka dokumennya;
//  · komponen bersama baru: menu baris, daftar bertingkat, daftar langkah, baris aturan, rentang tanggal.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AttendanceView from "../hr/AttendanceView";
import EmployeesView from "../hr/EmployeesView";
import KpiView from "../hr/KpiView";
import LeaveView from "../hr/LeaveView";
import PostingFailuresView from "../finance/PostingFailuresView";
import AturanList, { AturanBaris } from "../../components/AturanList";
import LangkahList from "../../components/LangkahList";
import RowMenu from "../../components/RowMenu";
import TreeCell, { useTreeRows } from "../../components/TreeCell";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
const mockConfirm = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }), put: (...a) => mockPatch(...a),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockConfirm(...a),
  askReason: () => Promise.resolve("alasan uji"), default: {} }));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (<select data-testid={p["data-testid"]} value={p.value} onChange={(e) => p.onValueChange(e.target.value)}>
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>);
  return { __esModule: true, default: S, KNSelect: S };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const IZIN = { hr: ["view", "view_pii", "create", "update", "manage_attendance"], accounting: ["view", "manage"] };
const ORANG = { role: "manager", id: "u1", permissions: IZIN };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const txt = (el) => (el?.textContent || "").replace(/\u00a0/g, " ");
async function settle() { for (let i = 0; i < 8; i += 1) await act(async () => { await new Promise((r) => { setTimeout(r, 1); }); }); }
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await settle(); };
const dibuka = [];
async function mount(node) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => {
    createRoot(host).render(
      <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", legal_name: "PT Sukacita", short_name: "Sukacita" }]} canSwitch>
        <AppNavProvider role="manager" onOpenDocument={(d) => dibuka.push(d)} onNavigateTo={() => {}}>{node}</AppNavProvider>
      </EntityScopeProvider>);
  });
  await settle();
  return host;
}
/** Jawaban server menurut alamat; daftar berhalaman dibungkus bila diminta `page`. */
function server(peta) {
  mockGet.mockImplementation((url, opt) => {
    const kunci = Object.keys(peta).find((k) => url === `/api${k}`);
    const v = kunci ? peta[kunci] : [];
    return Promise.resolve({ data: typeof v === "function" ? v(opt?.params || {}) : v });
  });
}
const halaman = (items, lain = {}) => ({ items, total: items.length, page: 1, page_size: 20, has_more: false, ...lain });

beforeEach(() => {
  document.body.innerHTML = ""; dibuka.length = 0;
  [mockGet, mockPost, mockPatch, mockConfirm].forEach((m) => m.mockReset());
  mockPost.mockResolvedValue({ data: {} }); mockPatch.mockResolvedValue({ data: {} }); mockConfirm.mockResolvedValue(true);
  setAccessContext({ role: "manager", permissions: IZIN, view_resources: {}, hidden_views: [], view_actions: {} });
});

describe("Cuti", () => {
  const CUTI = { id: "c1", employee_name: "Andi", leave_type: "cuti_tahunan", days: 3, reason: "Pulang kampung", status: "pending",
    date_from: "2026-12-01", date_to: "2026-12-03", memotong_cuti: true, saldo: { remaining: 10, sesudah: 7 } };
  test("alasan dan sisa cuti ada di baris, dan disebut lagi di pertanyaan sebelum menyetujui", async () => {
    server({ "/hr/leave-requests": halaman([CUTI], { counts: { pending: 1 } }) });
    await mount(<LeaveView currentUser={ORANG} selectedEntity="ent_ksc" />);
    expect(txt(q("leave-row-c1"))).toContain("Pulang kampung");
    expect(txt(q("leave-row-c1"))).toContain("10 hari");
    await klik(q("leave-row-c1"));
    expect(q("leave-detail")).not.toBeNull();
    await klik(q("leave-detail-approve"));
    expect(mockConfirm.mock.calls[0][0].message).toContain("Sisa cuti 10 hari, menjadi 7 hari setelah disetujui.");
    expect(mockPost.mock.calls[0][0]).toBe("/api/hr/leave-requests/c1/approve");
    expect(q("leave-detail")).toBeNull();
  });
  test("tanpa izin mengelola kehadiran: tidak ada tombol setujui", async () => {
    server({ "/hr/leave-requests": halaman([CUTI]) });
    await mount(<LeaveView currentUser={{ ...ORANG, permissions: { hr: ["view"] } }} selectedEntity="ent_ksc" />);
    await klik(q("leave-row-c1"));
    expect(q("leave-detail")).not.toBeNull();
    expect(q("leave-detail-approve")).toBeNull();
    expect(q("leave-create-button")).toBeNull();
  });
});

describe("Kehadiran", () => {
  test("kartu Belum absen = jumlah server dan membuka daftarnya", async () => {
    server({ "/hr/attendance": halaman([], { counts: {}, belum_absen: { total: 2, cuti: 1, libur: "",
      items: [{ employee_id: "e1", employee_name: "Andi" }, { employee_id: "e2", employee_name: "Budi" }] } }) });
    await mount(<AttendanceView currentUser={ORANG} selectedEntity="ent_ksc" />);
    expect(txt(q("attendance-stat-belum"))).toContain("2");
    await klik(q("attendance-stat-belum"));
    expect(q("attendance-belum-e1")).not.toBeNull();
    expect(q("attendance-belum-e2")).not.toBeNull();
    expect(txt(q("attendance-belum-daftar"))).toContain("1 karyawan yang sedang cuti atau izin tidak dihitung");
  });
  test("hari libur disebut, supaya nol tidak dibaca sebagai semua sudah absen", async () => {
    server({ "/hr/attendance": halaman([], { counts: {}, belum_absen: { total: 0, cuti: 0, libur: "Cuti bersama Natal", items: [] } }) });
    await mount(<AttendanceView currentUser={ORANG} selectedEntity="ent_ksc" />);
    expect(txt(q("attendance-stat-belum"))).toContain("Libur: Cuti bersama Natal");
    expect(txt(q("attendance-empty"))).toContain("Hari itu libur: Cuti bersama Natal.");
  });
});

test("Karyawan: gaji yang disembunyikan server tetap •••, pencarian dikirim ke server", async () => {
  server({ "/hr/employees": halaman([{ id: "e1", code: "EMP-1", name: "Andi", status: "active", base_salary: null, pii_redacted: true }],
    { counts: { active: 1 } }) });
  await mount(<EmployeesView currentUser={{ ...ORANG, permissions: { hr: ["view"] } }} selectedEntity="ent_ksc" />);
  expect(txt(q("employee-row-e1"))).toContain("•••");
  expect(txt(q("employee-row-e1"))).not.toContain("Rp");
  const panggil = mockGet.mock.calls.find((c) => c[0] === "/api/hr/employees" && c[1]?.params?.page);
  expect(panggil[1].params).toMatchObject({ page: 1, page_size: 50 });
});

test("KPI: arah ukuran belum dipilih diberi tanda; rincian memuat catatan; arah ikut tersimpan", async () => {
  const LAMA = { id: "k1", employee_id: "e1", employee_name: "Eko", metric: "Selisih opname (%)", target: 1, actual: 0.4, score: 40, weight: 1,
    period: "2026-12", note: "Hitung ulang gudang B" };
  server({ "/hr/kpi": [LAMA, { ...LAMA, id: "k2", direction: "down", score: 150 }], "/hr/employees": [{ id: "e1", name: "Eko" }] });
  await mount(<KpiView currentUser={ORANG} selectedEntity="ent_ksc" />);
  expect(txt(q("kpi-hasil-k1"))).toBe("Pilih arah ukuran");
  expect(txt(q("kpi-hasil-k2"))).toBe("Tercapai");
  expect(q("kpi-arah-notice")).not.toBeNull();
  await klik(q("kpi-row-k1"));
  expect(txt(q("kpi-detail-note"))).toBe("Hitung ulang gudang B");
  await klik(q("kpi-detail-edit"));
  const arah = q("kpi-form-direction");
  await act(async () => { arah.value = "down"; arah.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { q("kpi-form-submit").closest("form")?.requestSubmit?.() ?? q("kpi-form-submit").click(); });
  await settle();
  const kirim = [...mockPatch.mock.calls, ...mockPost.mock.calls].find((c) => c[0].includes("/hr/kpi"));
  expect(JSON.stringify(kirim[1])).toContain('"direction":"down"');
});

test("Posting Gagal: Buka dokumen membuka dokumennya, klik baris memuat galat lengkap", async () => {
  server({ "/finance/posting-failures": { total: 1, counts: { cash: 1 }, labels: { cash: "Transaksi Kas" }, items: [
    { kind: "cash", kind_label: "Transaksi Kas", id: "x1", number: "KSC/PKK-1", amount: 5000, error: "Akun beban belum dipetakan",
      link: { view: "cash-transactions", focus_type: "cash", focus_id: "x1" } }] } });
  await mount(<PostingFailuresView currentUser={ORANG} selectedEntity="ent_ksc" />);
  await klik(q("pf-open-x1"));
  expect(dibuka[0]).toMatchObject({ view: "cash-transactions", focus_id: "x1" });
  expect(q("pf-detail")).toBeNull();                 // tombol di baris tidak ikut membuka rincian
  await klik(q("pf-row-x1"));
  expect(txt(q("pf-detail"))).toContain("Akun beban belum dipetakan");
});

describe("Komponen bersama", () => {
  test("RowMenu: butir baru ada sesudah dibuka; butir mati menulis alasannya; tanpa butir tidak tampil", async () => {
    const klikA = jest.fn();
    const host = await mount(<><RowMenu testId="m" items={[{ key: "a", label: "Cetak", onClick: klikA, testId: "m-a" },
      { key: "b", label: "Batalkan", disabled: true, title: "Sudah dibayar", testId: "m-b" }]} /><RowMenu testId="kosong" items={[false, null]} /></>);
    expect(q("m-a")).toBeNull();
    expect(host.querySelector('[data-testid="kosong"]')).toBeNull();
    await klik(q("m"));
    expect(q("m-b").disabled).toBe(true);
    expect(txt(q("m-b-alasan"))).toBe("Sudah dibayar");
    await klik(q("m-a"));
    expect(klikA).toHaveBeenCalledTimes(1);
  });
  test("daftar bertingkat: melipat induk menyembunyikan turunannya", async () => {
    const AKUN = [{ code: "1", p: "" }, { code: "1-1", p: "1" }, { code: "1-1-1", p: "1-1" }, { code: "2", p: "" }];
    function Uji() {
      const pohon = useTreeRows(AKUN, { idOf: (a) => a.code, parentOf: (a) => a.p });
      return <ul>{pohon.rows.map((a) => <li key={a.code} className="baris"><TreeCell pohon={pohon} row={a} testId={`lipat-${a.code}`}>{a.code}</TreeCell></li>)}</ul>;
    }
    const host = await mount(<Uji />);
    const isi = () => [...host.querySelectorAll(".baris")].map((x) => txt(x));
    expect(isi()).toEqual(["1", "1-1", "1-1-1", "2"]);
    await klik(q("lipat-1"));
    expect(isi()).toEqual(["1", "2"]);
    await klik(q("lipat-1"));
    expect(isi()).toEqual(["1", "1-1", "1-1-1", "2"]);
  });
  test("LangkahList berurut; AturanBaris menyimpan isian selama tertutup", async () => {
    const host = await mount(<>
      <LangkahList testId="lk" langkah={[{ key: "a", judul: "Periksa", ringkas: "2 perlu dilihat", keadaan: "warning" }, false, { key: "b", judul: "Tutup" }]} />
      <AturanList testId="at"><AturanBaris testId="br" judul="Sumber" nilai="Otomatis" help="Penjelasan"><input data-testid="isian" /></AturanBaris></AturanList>
    </>);
    expect(host.querySelectorAll('[data-testid="lk"] > li')).toHaveLength(2);
    expect(txt(q("br"))).toContain("Otomatis");
    await klik(q("br-toggle"));
    await act(async () => { q("isian").value = "baru"; });
    await klik(q("br-toggle"));
    expect(q("isian").value).toBe("baru");
    await klik(q("br-help"));
    expect(txt(q("br-help-text"))).toBe("Penjelasan");
  });
});
