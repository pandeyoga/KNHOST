// Meja gelombang 3 · Tugas 4 — persetujuan SO/PO/retur/harga/opname diputus di tempat dari Meja Saya & Meja Gudang
// (`ApprovalDecisionModal`, kini di dalam `DetailModal`); "Lihat" sales = pop-up saja. Endpoint & izin sama dengan
// Pusat Persetujuan; tanpa izin / tanpa langkah milik pelaku → navigasi lama.
import React, { act } from "react";
import fs from "fs";
import path from "path";
import { createRoot } from "react-dom/client";
import RoleDesk from "../desks/RoleDesk";
import ApprovalInbox from "../approvals/ApprovalInbox";
import { IN_PLACE_ROLE_DESK, approvalItemOf, approvalMetaOf, inPlaceRoleDesk, roleDeskQueues } from "../desks/roleDeskActions";
import { CAN_DECIDE, KIND_META, SO_KIND_BY_TYPE } from "../approvals/approvalInboxData";
import { CAN_DECIDE as DialogCanDecide } from "../approvals/ApprovalDecisionModal";
import { loadSampleOrder } from "../documents/preview/docLoaders";
import { getSampleOrder } from "../samples/sampleApi";
import { docEntityFor, forgetDocEntities } from "../../services/docEntityRegistry";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const { aksi, pilih } = require("../../../jest/meja");
const mockGet = jest.fn();
const mockPost = jest.fn();
const mockToast = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: (...a) => mockToast(...a) }));
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../home/ReturnDeskSummaryCard", () => ({
  __esModule: true, ...jest.requireActual("../home/ReturnDeskSummaryCard"),
  default: () => <div data-testid="return-desk-stub" />,
}));
jest.mock("../approvals/MyApprovalsPanel", () => () => <div data-testid="stub-matrix" />);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const dialogs = () => document.body.querySelectorAll('[role="dialog"]').length;
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider selectedEntity="all" entities={[{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }]}>
      {el}
    </EntityScopeProvider>); });
  await act(async () => {}); await act(async () => {});
  return host;
}
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const tunggu = async () => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
const esc = async () => act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
function routeGet(peta) {
  mockGet.mockImplementation((u) => {
    const k = Object.keys(peta).sort((a, b) => b.length - a.length).find((x) => u.includes(x));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
}
const muat = (frag) => mockGet.mock.calls.filter(([u]) => String(u).includes(frag)).length;
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockToast.mockReset();
  sessionStorage.clear(); forgetDocEntities();
});

// ── Meja Saya (manajer) ──────────────────────────────────────────────────────────────────────────────────────────
const SO = { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko Andalas", value: 5000000, age_days: 2,
  entity_id: "ent_kanda", badge: "waiting_approval", action: "Putuskan", action_kind: "open", approval_id: "apr1" };
const SO_TANPA_ID = { ...SO, ref_id: "so2", number: "SO-2", title: "Toko Bunga", approval_id: undefined };
const ME = { role: "manager", queues: [
  { id: "giliran_saya", label: "Giliran saya", count: 0, rows: [] },
  { id: "so_acc", label: "Pesanan penjualan menunggu ACC", count: 2, action_label: "Putuskan", rows: [SO, SO_TANPA_ID] },
] };
const ORDER = { id: "so1", number: "SO-1", customer_name: "Toko Andalas", grand_total: 5000000, status: "waiting_approval",
  items: [], pending_approvals: [{ id: "apr1", type: "nilai", status: "pending" }] };
const PETA_ME = { "/desks/me": ME, "/sales-orders/so1": ORDER };
const MGR = { role: "manager", permissions: { order: ["view", "approve"] } };

test("manajer dengan order.approve memutuskan SO di tempat (POST decide berisi approval_id)", async () => {
  routeGet(PETA_ME);
  mockPost.mockResolvedValue({ data: {} });
  const open = jest.fn();
  await mount(<RoleDesk desk="me" currentUser={MGR} onOpenDocument={open} />);
  const awal = muat("/desks/me");

  // Dari panel rincian: tombolnya tanpa ikon pindah layar, lalu dialog keputusan (satu jendela).
  await pilih("my-desk", "so1");
  expect(q("my-desk-kerja")).not.toBeNull();
  expect(q("my-desk-detail-action-nav")).toBeNull();
  await klik("my-desk-detail-action"); await tunggu();
  expect(q("my-desk-detail")).toBeNull();
  expect(q("decision-modal")).not.toBeNull();
  expect(dialogs()).toBe(1);
  expect(mockGet).toHaveBeenCalledWith("/api/sales-orders/so1");
  // Baris meja tidak membawa pengaju/peran pemutus: kepala dialog tidak menebak "butuh Manajer".
  expect(q("decision-modal-requested")).toBeNull();
  // Mode "Semua PT": keputusan dikirim atas nama PT dokumennya (interseptor apiClient membaca registri ini).
  expect(docEntityFor("/api/sales-orders/so1/approvals/apr1/decide")).toBe("ent_kanda");

  await klik("decision-modal-approve"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/so1/approvals/apr1/decide", { decision: "approve", notes: "" });
  expect(teks(q("my-desk-kabar"))).toContain("SO-1");
  expect(q("decision-modal")).toBeNull();
  expect(muat("/desks/me")).toBeGreaterThan(awal);
  expect(open).not.toHaveBeenCalled();

  // Tombol baris langsung membuka dialog keputusan (aksi di tempat), tanpa pop-up rincian.
  await aksi("my-desk", "so1"); await tunggu();
  expect(q("decision-modal")).not.toBeNull();
  expect(q("my-desk-detail")).toBeNull();
});

test("tanpa order.approve → tombol Putuskan pindah layar", async () => {
  routeGet(PETA_ME);
  const open = jest.fn();
  await mount(<RoleDesk desk="me" currentUser={{ role: "manager", permissions: { order: ["view"] } }} onOpenDocument={open} />);
  await pilih("my-desk", "so1"); await tunggu();
  expect(q("decision-modal")).toBeNull();
  expect(q("my-desk-kerja")).not.toBeNull();
  expect(q("my-desk-detail-action-nav")).not.toBeNull();
  await klik("my-desk-detail-action");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "orders", focus_id: "so1" }));
  expect(mockPost).not.toHaveBeenCalled();
});

test("baris so_acc tanpa approval_id → pindah layar", async () => {
  routeGet(PETA_ME);
  const open = jest.fn();
  await mount(<RoleDesk desk="me" currentUser={MGR} onOpenDocument={open} />);
  await pilih("my-desk", "so2"); await tunggu();
  expect(q("decision-modal")).toBeNull();
  expect(q("my-desk-detail-action-nav")).not.toBeNull();
  await klik("my-desk-detail-action");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "orders", focus_id: "so2" }));
});

test("server 409 → pesan tampil, meja dimuat ulang", async () => {
  routeGet(PETA_ME);
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: "Entri approval sudah diputuskan." } } });
  await mount(<RoleDesk desk="me" currentUser={MGR} onOpenDocument={() => {}} />);
  await aksi("my-desk", "so1"); await tunggu();
  const awal = muat("/desks/me");
  await klik("decision-modal-approve"); await tunggu();
  expect(teks(q("decision-modal-error"))).toContain("Entri approval sudah diputuskan.");
  expect(q("decision-modal")).not.toBeNull();
  expect(muat("/desks/me")).toBeGreaterThan(awal);
  expect(mockToast).not.toHaveBeenCalled();
  expect(mockPost).toHaveBeenCalledTimes(1);
});

test("sales: SO miliknya hanya rincian (tanpa tombol aksi)", async () => {
  const milik = { ...SO, ref_id: "so7", number: "SO-7", approval_id: undefined, action: "Lihat" };
  routeGet({ "/desks/me": { role: "sales", queues: [
    { id: "so_menunggu", label: "Pesanan saya menunggu", count: 1, action_label: "Lihat", rows: [milik] }] } });
  const open = jest.fn();
  await mount(<RoleDesk desk="me" currentUser={{ role: "sales", permissions: { order: ["view", "create"] } }} onOpenDocument={open} />);
  await pilih("my-desk", "so7"); await tunggu();
  expect(q("my-desk-kerja")).not.toBeNull();
  expect(q("my-desk-detail-action")).toBeNull();
  expect(q("my-desk-detail-open-full")).not.toBeNull();
  expect(q("decision-modal")).toBeNull();
  expect(open).not.toHaveBeenCalled();
});

// ── Meja Gudang (opname) ─────────────────────────────────────────────────────────────────────────────────────────
const CC = { ref_type: "cycle_count", ref_id: "cc1", number: "CC-1", title: "Opname Rak A", entity_id: "ent_kanda", age_days: 1,
  badge: "opname", action: "Setujui", action_kind: "open" };
const TR = { ref_type: "warehouse_transfer", ref_id: "tr1", number: "TRF-1", title: "Gudang A → Gudang B", entity_id: "ent_ksc",
  age_days: 1, badge: "transfer", action: "Setujui", action_kind: "open" };
const WH = { "/warehouse-admin/desk": { queues: [{ id: "persetujuan_gudang", label: "Opname & transfer menunggu persetujuan",
  count: 2, value_kind: "count", action_label: "Setujui", rows: [CC, TR] }] },
  "/cycle-count/sessions/cc1": { id: "cc1", warehouse_name: "Gudang A", items: [{}, {}], discrepancies: [] } };

test("opname disetujui di tempat; transfer di antrean sama tidak tertukar", async () => {
  routeGet(WH);
  mockPost.mockResolvedValue({ data: {} });
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={{ permissions: { wms: ["view"], inventory: ["cycle_count", "approve_count"] } }}
    onOpenDocument={open} />);
  await aksi("wh-desk", "cc1"); await tunggu();
  expect(q("decision-modal")).not.toBeNull();
  expect(mockGet).toHaveBeenCalledWith("/api/cycle-count/sessions/cc1");
  expect(docEntityFor("/api/cycle-count/sessions/cc1/approve")).toBe("ent_kanda");
  await klik("decision-modal-approve"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/cycle-count/sessions/cc1/approve", { reason: "Disetujui sesuai hasil cycle count" });
  expect(teks(q("wh-desk-kabar"))).toContain("CC-1");

  await pilih("wh-desk", "tr1"); await tunggu();
  expect(q("decision-modal")).toBeNull();
  // T-08: tanpa izin transfer.approve pekerjaannya tetap terlihat, tombolnya mati, dan yang berhak disebut.
  expect(q("wh-desk-detail-action-nav")).toBeNull(); expect(q("wh-desk-detail-action").disabled).toBe(true);
  expect(teks(q("wh-desk-berhak"))).not.toBe("");
  expect(mockPost).toHaveBeenCalledTimes(1);
});

// ── Pusat Persetujuan (RF6) ──────────────────────────────────────────────────────────────────────────────────────
test("Pusat Persetujuan: ApprovalDecisionModal satu DetailModal, Esc menutup, urutan queuePos tampil", async () => {
  routeGet({ "/approvals/queue": [
    { id: "aprA", type: "nilai", order_id: "soA", order_number: "SO-A", customer_name: "Toko A", amount: 100, requested_at: "2026-11-01T00:00:00Z", order_status: "waiting_approval" },
    { id: "aprB", type: "nilai", order_id: "soB", order_number: "SO-B", customer_name: "Toko B", amount: 200, requested_at: "2026-11-02T00:00:00Z", order_status: "waiting_approval" },
  ], "/sales-orders/soA": { id: "soA", items: [] }, "/sales-orders/soB": { id: "soB", items: [] } });
  mockPost.mockResolvedValue({ data: {} });
  await mount(<ApprovalInbox currentUser={MGR} onNavigate={() => {}} onOpenDocument={() => {}} />);
  await klik("approval-inbox-review-aprA"); await tunggu();
  expect(q("decision-modal")).not.toBeNull();
  expect(dialogs()).toBe(1);
  // Lapisan milik DetailModal (bukan overlay buatan sendiri).
  expect(q("decision-modal-overlay").className).toContain("kn-modal-overlay");
  expect(teks(q("decision-queue-pos"))).toBe("1 dari 2");
  expect(teks(q("decision-modal-requested"))).toContain("butuh");
  await esc();
  expect(q("decision-modal")).toBeNull();
  // Klik latar (tekan & lepas di latar) juga menutup.
  await klik("approval-inbox-review-aprA"); await tunggu();
  await act(async () => {
    const latar = q("decision-modal-overlay");
    latar.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
    latar.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
  });
  expect(q("decision-modal")).toBeNull();

  await klik("approval-inbox-review-aprA"); await tunggu();
  const awal = muat("/approvals/queue");
  await klik("decision-modal-approve"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/soA/approvals/aprA/decide", { decision: "approve", notes: "" });
  expect(muat("/approvals/queue")).toBeGreaterThan(awal);
  expect(teks(q("decision-modal-title"))).toContain("SO-B");
  expect(q("decision-modal-approve").disabled).toBe(false);   // I2 — keputusan beruntun tidak macet

  const src =fs.readFileSync(path.join(__dirname, "../approvals/ApprovalDecisionModal.jsx"), "utf8");
  expect(src).toMatch(/import DetailModal from "..\/..\/components\/DetailModal"/);
  expect(src).not.toMatch(/useEscapeClose|overlayDismiss|fixed inset-0/);
});

// ── Perbaikan akhir G3 ───────────────────────────────────────────────────────────────────────────────────────────
const isi = async (id, nilai) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, nilai);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

test("I1 — langkah SO dari meja menyebut jenisnya: baris kredit → chip 'SO · Kredit' (seperti Pusat Persetujuan)", async () => {
  const KREDIT = { ...SO, approval_id: "aprK", approval_type: "kredit" };
  routeGet({ "/desks/me": { role: "manager", queues: [
    { id: "so_acc", label: "Pesanan penjualan menunggu ACC", count: 1, action_label: "Putuskan", rows: [KREDIT] }] },
  "/sales-orders/so1": { ...ORDER, pending_approvals: [{ id: "aprK", type: "kredit", status: "pending" }] } });
  await mount(<RoleDesk desk="me" currentUser={MGR} onOpenDocument={() => {}} />);
  await aksi("my-desk", "so1"); await tunggu();
  expect(teks(q("decision-modal-title"))).toContain("SO · Kredit");
  expect(teks(q("decision-modal-title"))).not.toContain("Pesanan Penjualan");
  // Bentuk item & peta tampilan: tipe entri server → KIND_META Pusat Persetujuan; label umum hanya untuk tipe tak dikenal.
  expect(approvalItemOf(KREDIT, "so_acc")).toMatchObject({ kind: "so", id: "aprK", isSO: true, approvalType: "kredit" });
  expect(approvalMetaOf(approvalItemOf(KREDIT, "so_acc"))).toBe(KIND_META.so_kredit);
  expect(approvalMetaOf(approvalItemOf({ ...SO, approval_type: "special_price" }, "so_acc"))).toBe(KIND_META.so_special_price);
  expect(approvalMetaOf(approvalItemOf({ ...SO, approval_type: "nilai" }, "so_acc"))).toBe(KIND_META.so_nilai);
  expect(approvalMetaOf(approvalItemOf({ ...SO, approval_type: "lain" }, "so_acc")).label).toBe("Pesanan Penjualan");
  expect(approvalMetaOf(approvalItemOf(SO, "so_acc")).label).toBe("Pesanan Penjualan");
  expect(SO_KIND_BY_TYPE).toEqual({ nilai: "so_nilai", kredit: "so_kredit", special_price: "so_special_price" });
});

test("I2 — keputusan beruntun Pusat Persetujuan: dokumen berikutnya mulai bersih (tombol aktif, catatan kosong, rincian baru)", async () => {
  let lepasB;
  const rincianB = new Promise((r) => { lepasB = r; });
  mockGet.mockImplementation((u) => {
    if (u.includes("/approvals/queue")) {
      return Promise.resolve({ data: [
        { id: "aprA", type: "nilai", order_id: "soA", order_number: "SO-A", customer_name: "Toko A", amount: 100, requested_at: "2026-11-01T00:00:00Z", order_status: "waiting_approval" },
        { id: "aprB", type: "nilai", order_id: "soB", order_number: "SO-B", customer_name: "Toko B", amount: 200, requested_at: "2026-11-02T00:00:00Z", order_status: "waiting_approval" },
      ] });
    }
    if (u.includes("/sales-orders/soA")) return Promise.resolve({ data: { id: "soA", customer_name: "Pelanggan Rincian A", items: [] } });
    if (u.includes("/sales-orders/soB")) return rincianB;
    return Promise.resolve({ data: [] });
  });
  mockPost.mockResolvedValue({ data: {} });
  await mount(<ApprovalInbox currentUser={MGR} onNavigate={() => {}} onOpenDocument={() => {}} />);
  await klik("approval-inbox-review-aprA"); await tunggu();
  expect(teks(q("decision-modal-body"))).toContain("Pelanggan Rincian A");
  await isi("decision-modal-notes", "catatan untuk SO-A");
  await klik("decision-modal-approve"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/soA/approvals/aprA/decide", { decision: "approve", notes: "catatan untuk SO-A" });

  // Dokumen berikutnya (SO-B) — rinciannya belum tiba.
  expect(teks(q("decision-modal-title"))).toContain("SO-B");
  expect(q("decision-modal-approve").disabled).toBe(false);
  expect(q("decision-modal-notes").value).toBe("");
  expect(teks(q("decision-modal-body"))).not.toContain("Pelanggan Rincian A");
  expect(teks(q("decision-modal-body"))).toContain("Memuat detail dokumen");
  await act(async () => { lepasB({ data: { id: "soB", customer_name: "Pelanggan Rincian B", items: [] } }); });
  await tunggu();
  expect(teks(q("decision-modal-body"))).toContain("Pelanggan Rincian B");
  expect(teks(q("decision-modal-body"))).not.toContain("Pelanggan Rincian A");
  // Keputusan kedua berjalan (tidak macet): POST untuk SO-B.
  await klik("decision-modal-approve"); await tunggu();
  expect(mockPost).toHaveBeenLastCalledWith("/api/sales-orders/soB/approvals/aprB/decide", { decision: "approve", notes: "" });
});

test("M6 — arah ketergantungan: modul murni tidak mengimpor komponen dialog; API fitur tidak mengimpor pratinjau", () => {
  const baca = (rel) => fs.readFileSync(path.join(__dirname, rel), "utf8");
  expect(baca("../desks/roleDeskActions.js")).not.toMatch(/from "\.\.\/approvals\/ApprovalDecisionModal"/);
  expect(baca("../samples/sampleApi.js")).not.toMatch(/from "[^"]*documents\/preview/);
  // Impor lama tetap berlaku: dialog mengekspor ulang peta yang sama.
  expect(DialogCanDecide).toBe(CAN_DECIDE);
  expect(CAN_DECIDE.so).toEqual(["order", "approve"]);
  expect(loadSampleOrder).toBe(getSampleOrder);
});

// ── Satu sumber penukaran aksi ───────────────────────────────────────────────────────────────────────────────────
test("roleDeskActions: penukaran aksi per izin & bentuk item keputusan", () => {
  expect(IN_PLACE_ROLE_DESK).toEqual(expect.arrayContaining(["create_qc_spk", "decide_approval"]));
  expect(inPlaceRoleDesk({ action_kind: "decide_approval" })).toBe(true);
  expect(inPlaceRoleDesk({ action_kind: "open" })).toBe(false);
  const PO = { ref_type: "purchase_order", ref_id: "po1", number: "PO-1", title: "PT Benang" };
  const SR = { ref_type: "sales_return", ref_id: "sr1", number: "RT-1", title: "Toko R" };
  const PR = { ref_type: "purchase_return", ref_id: "pr1", number: "RB-1", title: "PT Benang" };
  const PA = { ref_type: "price_approval", ref_id: "pa1", number: "SO-9", title: "Toko H · Katun" };
  expect(approvalItemOf(SO, "so_acc")).toMatchObject({ kind: "so", id: "apr1", orderId: "so1", isSO: true, title: "SO-1" });
  expect(approvalItemOf(SO_TANPA_ID, "so_acc")).toBeNull();
  expect(approvalItemOf(PO, "po_acc")).toMatchObject({ kind: "po", id: "po1" });
  expect(approvalItemOf(SR, "retur_acc")).toMatchObject({ kind: "sales_return", id: "sr1" });
  expect(approvalItemOf(PR, "retur_acc")).toMatchObject({ kind: "purchase_return", id: "pr1" });
  expect(approvalItemOf(PA, "harga_khusus")).toMatchObject({ kind: "price", id: "pa1", title: "Toko H · Katun", subtitle: "SO-9" });
  expect(approvalItemOf(CC, "persetujuan_gudang")).toMatchObject({ kind: "cycle", id: "cc1" });
  expect(approvalItemOf(TR, "persetujuan_gudang")).toBeNull();

  const antrean = [{ id: "po_acc", rows: [PO] }, { id: "retur_acc", rows: [SR, PR] }, { id: "harga_khusus", rows: [PA] }];
  const jenis = (qs) => qs.flatMap((x) => x.rows.map((r) => `${r.ref_id}:${r.action_kind || ""}`));
  // Izin sama dengan pemeriksaan server per jenis; yang tidak dipegang tidak berubah.
  expect(jenis(roleDeskQueues(antrean, "me", { purchase_order: ["approve"], sales_return: ["approve"] })))
    .toEqual(["po1:decide_approval", "sr1:decide_approval", "pr1:", "pa1:"]);
  expect(jenis(roleDeskQueues(antrean, "me", { purchase_return: ["approve"], price_approval: ["approve"] })))
    .toEqual(["po1:", "sr1:", "pr1:decide_approval", "pa1:decide_approval"]);
  // Opname: hanya `inventory.approve_count` (bukan `inventory.cycle_count`); hanya di Meja Gudang.
  const gudang = [{ id: "persetujuan_gudang", rows: [CC, TR] }];
  expect(jenis(roleDeskQueues(gudang, "warehouse_admin", { inventory: ["cycle_count"] }))).toEqual(["cc1:open", "tr1:open"]);
  expect(jenis(roleDeskQueues(gudang, "warehouse_admin", { inventory: ["approve_count"] }))).toEqual(["cc1:decide_approval", "tr1:open"]);
  // Buat SPK QC: di tempat hanya Meja Gudang + `inspection.create`; selain itu pindah layar.
  const qc = [{ id: "qc_pesanan", rows: [{ ref_type: "sales_order", ref_id: "so5", action_kind: "create_qc_spk" }] }];
  expect(jenis(roleDeskQueues(qc, "warehouse_admin", { inspection: ["create"] }))).toEqual(["so5:create_qc_spk"]);
  expect(jenis(roleDeskQueues(qc, "warehouse_admin", {}))).toEqual(["so5:open"]);
});

// ── Temuan tangkapan gelombang 3: dialog keputusan (dipakai meja & Pusat Persetujuan) ─────────────────────────────
test("opname: kolom Sistem/Fisik membaca expected_qty/actual_qty sesi (bukan 0)", async () => {
  routeGet({ ...WH, "/cycle-count/sessions/cc1": { id: "cc1", warehouse_name: "Gudang A", items: [{}, {}],
    discrepancies: [{ product_name: "Katun A", expected_qty: 20, actual_qty: 7.5, difference: -12.5 }] } });
  await mount(<RoleDesk desk="warehouse_admin" currentUser={{ permissions: { wms: ["view"], inventory: ["cycle_count", "approve_count"] } }}
    onOpenDocument={() => {}} />);
  await aksi("wh-desk", "cc1"); await tunggu();
  const t = teks(q("decision-items"));
  expect(t).toContain("Katun A");
  expect(t).toMatch(/20/);
  expect(t).toMatch(/7,5/);
});

test("SO: status & pembayaran berlabel Indonesia, bukan kode mentah", async () => {
  routeGet({ ...PETA_ME, "/sales-orders/so1": { ...ORDER, payment_status: "pending" } });
  await mount(<RoleDesk desk="me" currentUser={MGR} onOpenDocument={() => {}} />);
  await aksi("my-desk", "so1"); await tunggu();
  const t = teks(q("decision-modal"));
  expect(t).toContain("Menunggu persetujuan");
  expect(t).not.toContain("waiting_approval");
  expect(t).not.toMatch(/Pembayaran ?pending/);
});
