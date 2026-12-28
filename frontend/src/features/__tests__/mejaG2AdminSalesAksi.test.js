// Meja gelombang 2 · Task 8 — aksi di tempat Meja Admin Sales: tetapkan sales (berizin), catat sudah diingatkan,
// tolak permintaan internal, "Lihat" = rincian saja. T-08: rincian dan formnya di panel meja, kabarnya di panel, bukan toast. Endpoint & pemeriksaan sama dengan layar asal.
import React, { act } from "react";
import fs from "fs";
import path from "path";
import { createRoot } from "react-dom/client";
import SalesAdminDesk from "../sales_admin/SalesAdminDesk";
import MobileSalesAdminDesk from "../sales/mobile/MobileSalesAdminDesk";
import { DESK_PANELS, panelFor } from "../desks/deskPanels";

const { aksi, layarSempit, pilih, tahanMuat } = require("../../../jest/meja");
const mockGet = jest.fn();
const mockPost = jest.fn();
const mockToast = jest.fn();
const mockReason = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: (...a) => mockToast(...a) }));
jest.mock("../../services/confirmService", () => ({
  __esModule: true, askConfirm: jest.fn(async () => false), askReason: (...a) => mockReason(...a),
  askText: jest.fn(async () => null), askChoice: jest.fn(async () => null), default: {},
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../sales_admin/KeepPendingPanel", () => () => null);
jest.mock("../sales_admin/CustomerGradeRulesCard", () => () => null);
jest.mock("../sales_admin/VerifyOrderDialog", () => () => null);
jest.mock("../sales_admin/FulfillmentDecisionDialog", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  return host;
}
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const tunggu = async () => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };   // eslint-disable-line no-await-in-loop
const ubah = async (id, nilai) => act(async () => {
  const el = q(id);
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
function routeGet(peta) {
  mockGet.mockImplementation((u) => {
    const k = Object.keys(peta).find((x) => u.includes(x));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockToast.mockReset(); mockReason.mockReset();
  sessionStorage.clear();
});
const jumlahMuat = () => mockGet.mock.calls.filter(([u]) => String(u).includes("/sales-admin/desk")).length;

const TANPA = { ref_type: "customer", ref_id: "c1", number: "CUS-1", title: "Toko Baru", subtitle: "Bandung", value: 1, age_days: 4,
  entity_id: "ent_ksc", badge: "tanpa sales", action: "Tetapkan sales", action_kind: "open" };
const TAGIH = { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko D", value: 700000, entity_id: "ent_ksc",
  action: "Follow-up", action_kind: "open", age_days: 9, age_kind: "overdue", badge: "lewat", customer_id: "cus1", order_id: "so1", reminded: false };
const TAGIH_SUDAH = { ...TAGIH, ref_id: "so2", number: "SO-2", order_id: "so2", reminded: true, badge: "sudah diingatkan" };
const PIN = { ref_type: "internal_request", ref_id: "ir1", number: "PIN-1", title: "Toko Kanda", value: 3, entity_id: "ent_ksc",
  action: "Tindak", action_kind: "open", age_days: 2 };
const MANAJER = { ref_type: "sales_order", ref_id: "so5", number: "SO-5", title: "Toko M", value: 900000, entity_id: "ent_ksc",
  action: "Lihat", action_kind: "open", age_days: 1 };
const DITOLAK = { ...MANAJER, ref_id: "so6", number: "SO-6", title: "Toko H" };
const RETUR = { ref_type: "sales_return", ref_id: "rt1", number: "RT-1", title: "Toko R", value: 1, entity_id: "ent_ksc",
  action: "Proses", action_kind: "open", age_days: 1 };
const DESK = { queues: [
  { id: "pelanggan_tanpa_sales", label: "Pelanggan tanpa sales", count: 1, value_kind: "qty", rows: [TANPA] },
  { id: "jatuh_tempo", label: "Jatuh tempo & pengingat", count: 2, rows: [TAGIH, TAGIH_SUDAH] },
  { id: "permintaan_internal", label: "Permintaan internal", count: 1, rows: [PIN] },
  { id: "retur", label: "Retur", count: 1, rows: [RETUR] },
  { id: "harga_ditolak", label: "Harga ditolak", count: 1, rows: [DITOLAK] },
  { id: "menunggu_manajer", label: "Menunggu manajer", count: 1, rows: [MANAJER] },
], not_my_desk: [], pemegang: { "sales_force.assign": ["Admin Sales", "Manajer"], "internal_request.convert": ["Admin Sales"] } };
const SALES = [{ id: "s1", name: "Sari" }, { id: "s2", name: "Budi" }];
const DOK_PIN = { id: "ir1", number: "PIN-1", status: "submitted", requested_by: "Budi", requested_by_id: "u9", requester_entity_name: "Kanda", reason: "Stok habis",
  items: [{ product_id: "p1", product_name: "Katun A", sku: "KT-1", quantity: 3, unit: "yard" }], timeline: [] };
const PETA = { "/internal-requests/ir1/sources": { candidates: [] }, "/internal-requests/ir1": DOK_PIN, "/sales-admin/desk": DESK, "/sales-users": SALES };
const PERMS = { sales_force: ["assign"], order: ["update", "view"], internal_request: ["reject", "convert"], customer: ["view"] };
const ADMIN = { permissions: PERMS };
const TANPA_IZIN = { permissions: { order: ["view"], customer: ["view"] } };

test("tetapkan sales: berizin → dialog; sales wajib, alasan wajib; kirim body benar; toast; kartu dimuat ulang", async () => {
  routeGet(PETA);
  mockPost.mockResolvedValue({ data: {} });
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  const awal = jumlahMuat();
  await aksi("desk", "c1"); await tunggu();
  expect(q("assign-sales-dialog")).not.toBeNull();
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/sales-users"))).toBe(true);
  // PLG-T2 — alasan wajib ≥ 5 huruf (sama dengan server & kartu pelanggan): tombol mati sampai alasannya cukup.
  expect(q("assign-sales-dialog-submit").disabled).toBe(true);
  await ubah("assign-sales-reason", "wilayah Bandung");
  await klik("assign-sales-dialog-submit");
  expect(mockPost).not.toHaveBeenCalled();
  expect(teks(q("assign-sales-dialog-error"))).toContain("Pilih sales");
  await ubah("assign-sales-select", "s2");
  const lepaskan = tahanMuat(mockGet, "/sales-admin/desk");
  await klik("assign-sales-dialog-submit"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/reassign", { assigned_sales_id: "s2", reason: "wilayah Bandung" });
  expect(q("assign-sales-dialog")).toBeNull();   // form hilang sesudah berhasil, sampai data barunya tiba
  await lepaskan();
  expect(teks(q("desk-kabar"))).toContain("Toko Baru");   // T-08: kabarnya di panel, bukan toast
  expect(jumlahMuat()).toBeGreaterThan(awal);
});

test("tetapkan sales: galat server tampil di dalam dialog; dialog tetap terbuka; tanpa toast", async () => {
  routeGet(PETA);
  mockPost.mockRejectedValue({ response: { status: 400, data: { detail: "Salesperson tujuan tidak valid" } } });
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await aksi("desk", "c1"); await tunggu();
  await ubah("assign-sales-select", "s1"); await ubah("assign-sales-reason", "alasan");
  await klik("assign-sales-dialog-submit"); await tunggu();
  expect(teks(q("assign-sales-dialog-error"))).toContain("Salesperson tujuan tidak valid");
  expect(q("assign-sales-dialog")).not.toBeNull();
  expect(mockToast).not.toHaveBeenCalled();
});

test("tetapkan sales: tanpa izin sales_force.assign → terlihat, tombolnya mati, yang berhak disebut (T-08), tanpa dialog & tanpa /sales-users", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<SalesAdminDesk currentUser={TANPA_IZIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "c1"); await tunggu();
  expect(q("assign-sales-dialog")).toBeNull();
  expect(q("desk-kerja")).not.toBeNull();
  expect(q("desk-detail-action").disabled).toBe(true);
  expect(teks(q("desk-berhak"))).toBe("Bisa dikerjakan oleh Admin Sales atau Manajer.");
  await klik("desk-detail-open-full");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "customers-crm", focus_id: "c1" }));
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/sales-users"))).toBe(false);
});

test("panel pop-up antrean pelanggan_tanpa_sales terdaftar (CustomerQueuePanel) dan memuat fakta pelanggan", async () => {
  expect(DESK_PANELS["queue:pelanggan_tanpa_sales"]).toBeTruthy();
  expect(panelFor(TANPA, { id: "pelanggan_tanpa_sales" })).toBe(DESK_PANELS["queue:pelanggan_tanpa_sales"]);
  routeGet(PETA);
  await mount(<SalesAdminDesk currentUser={TANPA_IZIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await pilih("desk", "c1");
  expect(q("desk-customer-panel")).not.toBeNull();
  expect(teks(q("desk-customer-panel"))).toContain("Bandung");
});

test("jatuh tempo: belum diingatkan + order.update → 'Catat sudah diingatkan' POST mark; toast; kartu dimuat ulang", async () => {
  routeGet(PETA);
  mockPost.mockResolvedValue({ data: {} });
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  const awal = jumlahMuat();
  await pilih("desk", "so1");
  expect(teks(q("catat-diingatkan-submit"))).toBe("Catat sudah diingatkan");
  expect(mockPost).not.toHaveBeenCalled();
  await klik("catat-diingatkan-submit"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/collection-reminders/mark",
    { customer_id: "cus1", order_id: "so1", note: "Pengingat penagihan SO-1" });
  expect(teks(q("desk-kabar"))).toContain("Toko D");
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-2");   // barisnya tetap ada (sudah diingatkan): yang berikutnya terbuka
  expect(jumlahMuat()).toBeGreaterThan(awal);
});

test("jatuh tempo: sudah diingatkan atau tanpa order.update → tetap tindak lanjut (navigasi lama)", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "so2");
  expect(teks(q("desk-detail-action"))).toBe("Tindak lanjuti");   // G7-L7: bahasa Indonesia, tujuannya sama
  await klik("desk-detail-action");
  expect(open).toHaveBeenCalled();
  expect(mockPost).not.toHaveBeenCalled();
  for (const r of roots) await act(async () => r.unmount()); roots = [];
  await mount(<SalesAdminDesk currentUser={TANPA_IZIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "so1");
  expect(teks(q("desk-detail-action"))).toBe("Tindak lanjuti");
});

test("jatuh tempo: galat catat tampil di panelnya, tanpa kabar selesai", async () => {
  routeGet(PETA);
  mockPost.mockRejectedValue({ response: { status: 500, data: { detail: "Gagal mencatat." } } });
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await pilih("desk", "so1"); await klik("catat-diingatkan-submit"); await tunggu();
  expect(teks(q("desk-kerja"))).toContain("Gagal mencatat.");
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-1");
  expect(q("desk-kabar")).toBeNull();
});

test("permintaan internal: diputus di panel; batal di askReason = tanpa panggilan; alasan → POST reject; sumber belum dipilih → tidak bisa disetujui", async () => {
  routeGet(PETA);
  mockPost.mockResolvedValue({ data: {} });
  const open = jest.fn();
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "ir1"); await tunggu();
  expect(teks(q("desk-kerja"))).toContain("Katun A");
  expect(q("pin-convert-btn").disabled).toBe(true);
  expect(teks(q("pin-reject-btn"))).toBe("Tolak");
  mockReason.mockResolvedValueOnce(null);
  await klik("pin-reject-btn"); await tunggu();
  expect(mockReason).toHaveBeenCalledWith(expect.objectContaining({ title: expect.stringContaining("PIN-1") }));
  expect(mockPost).not.toHaveBeenCalled();
  mockReason.mockResolvedValueOnce("stok dipakai pesanan sendiri");
  await klik("pin-reject-btn"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/internal-requests/ir1/reject", { reason: "stok dipakai pesanan sendiri" });
  expect(teks(q("desk-kabar"))).toContain("PIN-1 ditolak.");
  expect(open).not.toHaveBeenCalled();
});

test("permintaan internal: tanpa izin internal_request.reject tidak ada 'Tolak'", async () => {
  routeGet(PETA);
  await mount(<SalesAdminDesk currentUser={{ permissions: { internal_request: ["convert"] } }} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await aksi("desk", "ir1");
  expect(q("desk-detail-action-0")).toBeNull();
});

test("'Lihat' (menunggu manajer, harga ditolak) hanya rincian: tanpa navigasi; layar penuh hanya lewat 'Buka layar penuh'", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "so6"); await tunggu();
  expect(q("desk-kerja")).not.toBeNull();
  expect(q("desk-detail-action")).toBeNull();
  expect(open).not.toHaveBeenCalled();
  await klik("desk-detail-open-full");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "orders", focus_id: "so6" }));
});

test("retur tetap pindah layar: rinciannya dulu, aksi bertanda ikon pindah layar", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={open} />);
  await pilih("desk", "rt1");
  expect(q("desk-detail-action-nav")).not.toBeNull();
  expect(open).not.toHaveBeenCalled();
});

// ── HP: layar yang sama, bertahap (daftar antrean → isinya → rinciannya) ──
describe("HP", () => {
  beforeEach(() => layarSempit());
  afterEach(() => layarSempit(false));

  test("tetapkan sales (berizin) → form yang sama; kirim; kabarnya tampil; antrean dimuat ulang", async () => {
    routeGet(PETA);
    mockPost.mockResolvedValue({ data: {} });
    await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={ADMIN} />);
    const awal = jumlahMuat();
    await pilih("desk", "c1"); await tunggu();
    expect(q("assign-sales-dialog")).not.toBeNull();
    await ubah("assign-sales-select", "s1"); await ubah("assign-sales-reason", "wilayah");
    const lepaskan = tahanMuat(mockGet, "/sales-admin/desk");
    await klik("assign-sales-dialog-submit"); await tunggu();
    expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/reassign", { assigned_sales_id: "s1", reason: "wilayah" });
    expect(q("assign-sales-dialog")).toBeNull();
    await lepaskan();
    expect(teks(q("desk-kabar"))).toContain("Toko Baru");
    expect(jumlahMuat()).toBeGreaterThan(awal);
  });

  test("catat sudah diingatkan; tolak PIN; 'Lihat' hanya rincian", async () => {
    routeGet(PETA);
    mockPost.mockResolvedValue({ data: {} });
    mockGet.mockClear();
    const onOpenOrder = jest.fn();
    await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={ADMIN} onOpenOrder={onOpenOrder} />);
    await pilih("desk", "so1"); await klik("catat-diingatkan-submit"); await tunggu();
    expect(mockPost).toHaveBeenCalledWith("/api/collection-reminders/mark", expect.objectContaining({ customer_id: "cus1", order_id: "so1" }));
    mockPost.mockClear();
    await pilih("desk", "ir1"); await tunggu();
    mockReason.mockResolvedValueOnce("tidak ada stok");
    await klik("pin-reject-btn"); await tunggu();
    expect(mockPost).toHaveBeenCalledWith("/api/internal-requests/ir1/reject", { reason: "tidak ada stok" });
    await pilih("desk", "so6");
    expect(q("desk-detail-action")).toBeNull();
    expect(onOpenOrder).not.toHaveBeenCalled();
    await klik("desk-detail-open-full");
    expect(onOpenOrder).toHaveBeenCalledWith("so6");
  });

  test("tanpa izin assign → rinciannya terlihat, tombolnya mati, yang berhak disebut", async () => {
    routeGet(PETA);
    await mount(<MobileSalesAdminDesk selectedEntity="ent_ksc" currentUser={TANPA_IZIN} />);
    await pilih("desk", "c1");
    expect(q("assign-sales-dialog")).toBeNull();
    expect(q("desk-detail-action").disabled).toBe(true);
    expect(teks(q("desk-berhak"))).toContain("Admin Sales");
  });
});

test("berkas baru: tanpa text-[Npx], hex mentah, <button> bergaya sendiri, DetailPopup", () => {
  for (const f of ["../sales_admin/AssignSalesDialog.jsx", "../desks/CustomerQueuePanel.jsx"]) {
    const src = fs.readFileSync(path.join(__dirname, f), "utf8");
    expect(src).not.toMatch(/text-\[\d+px\]/);
    expect(src).not.toMatch(/#[0-9a-fA-F]{6}\b/);
    expect(src).not.toMatch(/DetailPopup|window\.(alert|confirm|prompt)/);
    expect(src).not.toMatch(/<button[^>]*className="(?!(primary|secondary|link|icon)-button)/);
  }
});

test("tetapkan sales: alasan kosong → tombol mati + petunjuk, tanpa kirim (PLG-T2 alasan wajib)", async () => {
  routeGet(PETA);
  mockPost.mockResolvedValue({ data: {} });
  await mount(<SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await aksi("desk", "c1"); await tunggu();
  await ubah("assign-sales-select", "s2");
  expect(q("assign-sales-dialog-submit").disabled).toBe(true);
  expect(teks(q("assign-sales-reason-hint"))).toBe("Tulis alasan pindah (minimal 5 huruf).");
  await klik("assign-sales-dialog-submit"); await tunggu();
  expect(mockPost).not.toHaveBeenCalled();
});
