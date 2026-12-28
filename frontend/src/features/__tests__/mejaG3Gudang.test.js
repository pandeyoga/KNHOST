// Meja gelombang 3 · Tugas 5 — Meja Gudang mengerjakan di tempat: setujui/tolak transfer (satu sumber dengan layar
// Transfer), buat pengiriman, buka pengiriman, tugaskan SPK. Endpoint & izin sama dengan layar asal; tanpa izin →
// navigasi lama.
import React, { act } from "react";
import fs from "fs";
import path from "path";
import { createRoot } from "react-dom/client";
import RoleDesk from "../desks/RoleDesk";
import LogisticsView from "../logistics/LogisticsView";
import { IN_PLACE_ROLE_DESK, roleDeskQueues } from "../desks/roleDeskActions";
import { setujuiTransfer } from "../wms/transfer/transferDecision";
import { docEntityFor, forgetDocEntities } from "../../services/docEntityRegistry";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const { aksi, pilih } = require("../../../jest/meja");
const mockGet = jest.fn();
const mockPost = jest.fn();
const mockToast = jest.fn();
const mockConfirm = jest.fn();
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
  __esModule: true, askConfirm: (...a) => mockConfirm(...a), askReason: (...a) => mockReason(...a),
  askText: jest.fn(async () => null), askChoice: jest.fn(async () => null), default: {},
}));
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../home/ReturnDeskSummaryCard", () => ({
  __esModule: true, ...jest.requireActual("../home/ReturnDeskSummaryCard"),
  default: () => <div data-testid="return-desk-stub" />,
}));
// Dialog berat dipasang sebagai kerangka yang memantulkan props-nya (yang diuji: dipasang apa, dengan apa).
jest.mock("../logistics/DeliveryCreateModal", () => ({ __esModule: true,
  default: (p) => <div role="dialog" data-testid="stub-delivery-create" data-shipment={p.preselectShipmentId} data-entity={p.params?.entity_id}>
    <button type="button" data-testid="stub-delivery-created" onClick={() => p.onCreated("dl9")}>dibuat</button></div> }));
jest.mock("../logistics/DeliveryDetailModal", () => ({ __esModule: true,
  default: (p) => <div role="dialog" data-testid="stub-delivery-detail" data-id={p.id} data-manage={String(p.canManage)}
    data-update={String(p.canUpdate)} data-order={String(p.canOpenOrder)}>
    <button type="button" data-testid="stub-delivery-changed" onClick={() => p.onChanged()}>berubah</button></div> }));
// Perbaikan akhir G3 (I3) — Dasbor Logistik menerima `canManage`/`canUpdate` yang sama dengan rincian pengiriman.
jest.mock("../logistics/DispatchDashboard", () => ({ __esModule: true,
  default: (p) => <div data-testid="stub-dispatch" data-manage={String(p.canManage)} data-update={String(p.canUpdate)} /> }));
jest.mock("../logistics/DriverTodayPanel", () => ({ __esModule: true, default: () => <div data-testid="stub-driver-today" /> }));
jest.mock("../inspections/InspectionDetailPanel", () => ({ __esModule: true,
  default: (p) => <div data-testid="stub-spk-panel" data-doc={p.doc?.id} data-kinds={(p.meta?.kinds || []).join(",")}>
    <button type="button" data-testid="stub-spk-changed" onClick={() => p.onChanged({ id: p.doc.id, status: "assigned" })}>ditugaskan</button></div> }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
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
  mockGet.mockReset(); mockPost.mockReset(); mockToast.mockReset(); mockConfirm.mockReset(); mockReason.mockReset();
  sessionStorage.clear(); forgetDocEntities();
});

const TRF = { ref_type: "warehouse_transfer", ref_id: "t1", number: "TRF-1", title: "Gudang A → Gudang B", entity_id: "ent_kanda",
  badge: "transfer", action: "Setujui", action_kind: "open" };
const SJ = { ref_type: "shipment", ref_id: "sj1", number: "SJ-1", title: "Toko Andalas", entity_id: "ent_kanda",
  action: "Buat pengiriman", action_kind: "create_delivery" };
const DLV = { ref_type: "logistics_delivery", ref_id: "dl1", number: "DLV-1", title: "Toko Andalas", entity_id: "ent_kanda",
  action: "Buka", action_kind: "open" };
const SPK = { ref_type: "inspection", ref_id: "i1", number: "SPK-1", title: "Penerimaan PO", entity_id: "ent_kanda",
  action: "Tugaskan", action_kind: "open" };
const DESK = { role: "warehouse_admin", queues: [
  { id: "persetujuan_gudang", label: "Opname & transfer menunggu persetujuan", count: 1, action_label: "Setujui", rows: [TRF] },
  { id: "sj_belum_diangkut", label: "SJ belum diangkut", count: 1, action_label: "Buat pengiriman", rows: [SJ] },
  { id: "logistik", label: "Pengiriman", count: 1, action_label: "Buka", rows: [DLV] },
  { id: "spk", label: "SPK belum ditugaskan", count: 1, action_label: "Tugaskan", rows: [SPK] },
] };
const TRANSFER = { id: "t1", code: "TRF-1", transfer_kind: "inter_warehouse", status: "waiting_approval",
  source_warehouse_name: "Gudang A", dest_warehouse_name: "Gudang B", items: [{ product_name: "Katun", qty: 10, unit: "meter" }] };
const TRANSFER_PT = { ...TRANSFER, transfer_kind: "inter_entity",
  dest_rule_check: [{ roll_id: "r1", roll_no: "R-1", warehouse: "Gudang B", violations: ["Gudang tidak menerima produk ini."] }] };
const PETA = { "/warehouse-admin/desk": DESK, "/transfers/t1": TRANSFER, "/inspections/meta": { kinds: ["po_receipt"] },
  "/inspections/i1": { id: "i1", number: "SPK-1", status: "draft" } };
const WH = { name: "Gudang Satu", role: "warehouse_admin", permissions: {
  wms: ["view"], transfer: ["approve", "reject"], logistics: ["view", "manage", "update"], inspection: ["view", "assign"], order: ["view"] } };
const tanpa = (perms) => ({ ...WH, permissions: { ...WH.permissions, ...perms } });

test("transfer disetujui di tempat — konfirmasi teks layar Transfer, POST approve atas nama PT dokumen", async () => {
  routeGet(PETA); mockConfirm.mockResolvedValue(true); mockPost.mockResolvedValue({ data: {} });
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={jest.fn()} />);
  const awal = muat("/warehouse-admin/desk");
  await aksi("wh-desk", "t1"); await tunggu();
  expect(mockGet).toHaveBeenCalledWith("/api/transfers/t1");
  expect(mockConfirm).toHaveBeenCalledWith(expect.objectContaining({
    title: "Setujui transfer TRF-1?",
    message: expect.stringContaining("Gudang A → Gudang B: Katun"),
    confirmLabel: "Setujui",
  }));
  expect(mockReason).not.toHaveBeenCalled();   // tanpa pelanggaran aturan: tak ada isian alasan pengecualian
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/t1/approve", { approved_by: "Gudang Satu", rule_exception_reason: "" });
  expect(docEntityFor("/api/transfers/t1/approve")).toBe("ent_kanda");
  expect(q("wh-desk-kabar").textContent).toContain("TRF-1 disetujui.");
  expect(muat("/warehouse-admin/desk")).toBeGreaterThan(awal);
});

test("transfer antar-PT yang melanggar aturan gudang: alasan pengecualian diminta, ikut ke POST", async () => {
  routeGet({ ...PETA, "/transfers/t1": TRANSFER_PT });
  mockReason.mockResolvedValue("Pengecualian supervisor"); mockConfirm.mockResolvedValue(true); mockPost.mockResolvedValue({ data: {} });
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={jest.fn()} />);
  await aksi("wh-desk", "t1"); await tunggu();
  expect(mockReason).toHaveBeenCalledWith(expect.objectContaining({ reasonMinLength: 5, testId: "transfer-approve-rule-reason" }));
  expect(mockConfirm).toHaveBeenCalledWith(expect.objectContaining({ confirmLabel: "Setujui & pindahkan kepemilikan" }));
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/t1/approve", { approved_by: "Gudang Satu", rule_exception_reason: "Pengecualian supervisor" });
  // Alasan pengecualian dibatalkan → tanpa konfirmasi dan tanpa POST.
  mockPost.mockClear(); mockConfirm.mockClear(); mockReason.mockResolvedValue(null);
  await aksi("wh-desk", "t1"); await tunggu();
  expect(mockConfirm).not.toHaveBeenCalled();
  expect(mockPost).not.toHaveBeenCalled();
});

test("transfer ditolak dengan alasan; batal → tanpa POST", async () => {
  routeGet(PETA); mockPost.mockResolvedValue({ data: {} });
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={jest.fn()} />);
  mockReason.mockResolvedValue(null);
  await pilih("wh-desk", "t1"); await klik("wh-desk-detail-action-0"); await tunggu();
  expect(mockReason).toHaveBeenCalledWith(expect.objectContaining({ title: "Tolak transfer ini?", reasonMinLength: 5, testId: "transfer-reject-confirm" }));
  expect(mockPost).not.toHaveBeenCalled();

  mockReason.mockResolvedValue("Stok masih dipakai SO-7");
  await pilih("wh-desk", "t1"); await klik("wh-desk-detail-action-0"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/t1/reject", { rejected_by: "Gudang Satu", reason: "Stok masih dipakai SO-7" });
  expect(q("wh-desk-kabar").textContent).toContain("TRF-1 ditolak.");
});

test("transfer sudah diputuskan orang lain (409) → pesan server tampil + meja dimuat ulang", async () => {
  routeGet(PETA); mockConfirm.mockResolvedValue(true);
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: "Transfer sudah diputuskan oleh Budi." } } });
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={jest.fn()} />);
  const awal = muat("/warehouse-admin/desk");
  await aksi("wh-desk", "t1"); await tunggu();
  expect(q("wh-desk-error").textContent).toContain("Transfer sudah diputuskan oleh Budi.");
  expect(muat("/warehouse-admin/desk")).toBeGreaterThan(awal);
  expect(mockToast).not.toHaveBeenCalled();
});

test("M2 — klik ganda Setujui transfer: klik kedua diabaikan selama yang pertama berjalan (satu GET, satu konfirmasi, satu POST)", async () => {
  routeGet(PETA); mockPost.mockResolvedValue({ data: {} });
  let jawab;
  mockConfirm.mockImplementation(() => new Promise((r) => { jawab = r; }));
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={jest.fn()} />);
  await aksi("wh-desk", "t1"); await tunggu();
  await aksi("wh-desk", "t1"); await tunggu();
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/transfers/t1")).toHaveLength(1);
  expect(mockConfirm).toHaveBeenCalledTimes(1);
  await act(async () => { jawab(true); }); await tunggu();
  expect(mockPost).toHaveBeenCalledTimes(1);
  // Sesudah selesai penjaga dilepas: aksi berikutnya pada baris itu berjalan lagi.
  mockConfirm.mockResolvedValue(false);
  await aksi("wh-desk", "t1"); await tunggu();
  expect(mockConfirm).toHaveBeenCalledTimes(2);
  expect(mockPost).toHaveBeenCalledTimes(1);
});

test("M9 — TransferManagement: galat lama dihapus SESUDAH konfirmasi (batal konfirmasi tidak menghapusnya)", () => {
  const src = fs.readFileSync(path.join(__dirname, "../wms/TransferManagement.jsx"), "utf8");
  for (const fn of ["handleApprove", "handleReject"]) {
    const awal = src.indexOf(`const ${fn} = async`);
    const badan = src.slice(awal, src.indexOf("\n  };", awal));
    const batal = badan.indexOf("if (msg === null) return;");
    const hapus = badan.indexOf('setActionError("")');
    expect(batal).toBeGreaterThan(0);
    expect(hapus).toBeGreaterThan(batal);
  }
});

test("izin transfer: hanya tolak → 'Tolak' jadi aksi utama; tanpa keduanya → pindah layar", () => {
  const baris = (perms) => roleDeskQueues(DESK.queues, "warehouse_admin", perms)[0].rows[0];
  expect(baris({ transfer: ["approve", "reject"] })).toMatchObject({ action_kind: "approve_transfer", _moreActions: [{ label: "Tolak", row: { action_kind: "reject_transfer" } }] });
  expect(baris({ transfer: ["approve"] })._moreActions).toBeUndefined();
  expect(baris({ transfer: ["reject"] })).toMatchObject({ action_kind: "reject_transfer", action: "Tolak" });
  expect(baris({})).toMatchObject({ action_kind: "open" });
  ["approve_transfer", "reject_transfer", "create_delivery", "open_delivery", "assign_inspection"].forEach((k) => expect(IN_PLACE_ROLE_DESK).toContain(k));
});

test("TransferManagement tetap memakai teks & endpoint yang sama (lewat transferDecision)", async () => {
  const src = fs.readFileSync(path.join(__dirname, "../wms/TransferManagement.jsx"), "utf8");
  expect(src).toContain("transfer/transferDecision");
  expect(src).not.toContain("/approve`");
  expect(src).not.toContain("/reject`");
  // Teks & isian ada di satu sumber; antar-gudang vs antar-PT.
  mockConfirm.mockResolvedValue(true); mockPost.mockResolvedValue({ data: {} });
  expect(await setujuiTransfer(TRANSFER_PT, { name: "Mgr" }, "alasan")).toBe("Kepemilikan barang pindah ke badan usaha tujuan; jurnal antar-PT dibuat.");
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/t1/approve", { approved_by: "Mgr", rule_exception_reason: "alasan" });
  mockConfirm.mockResolvedValue(false); mockPost.mockClear();
  expect(await setujuiTransfer(TRANSFER, { name: "Mgr" })).toBeNull();
  expect(mockPost).not.toHaveBeenCalled();
});

test("Buat pengiriman membuka DeliveryCreateModal dengan shipment terpilih, tanpa navigasi", async () => {
  routeGet({ ...PETA, "/logistics/deliveries": {} });
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={open} />);
  await aksi("wh-desk", "sj1"); await tunggu();
  expect(q("wh-desk-detail")).toBeNull();
  const dlg = q("stub-delivery-create");
  expect(dlg.dataset.shipment).toBe("sj1");
  expect(dlg.dataset.entity).toBe("ent_kanda");
  expect(dialogs()).toBe(1);
  expect(open).not.toHaveBeenCalled();
  // Sesudah dibuat: rincian pengiriman dibuka bergantian (tidak bertumpuk), meja dimuat ulang.
  const awal = muat("/warehouse-admin/desk");
  await klik("stub-delivery-created"); await tunggu();
  expect(q("stub-delivery-create")).toBeNull();
  expect(q("stub-delivery-detail").dataset.id).toBe("dl9");
  expect(dialogs()).toBe(1);
  expect(muat("/warehouse-admin/desk")).toBeGreaterThan(awal);
});

test("tanpa logistics.manage → pekerjaannya terlihat, tombolnya mati, yang berhak disebut (T-08); layar Logistik tetap terbuka", async () => {
  routeGet({ ...PETA, "/warehouse-admin/desk": { ...DESK, pemegang: { "logistics.manage": ["Admin Gudang", "Manajer"] } } });
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={tanpa({ logistics: ["view"] })} onOpenDocument={open} />);
  await pilih("wh-desk", "sj1");
  expect(q("wh-desk-detail-action").disabled).toBe(true);
  expect(q("wh-desk-berhak").textContent).toBe("Bisa dikerjakan oleh Admin Gudang atau Manajer.");
  await klik("wh-desk-detail-open-full"); await tunggu();
  expect(q("stub-delivery-create")).toBeNull();
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "logistics" }));
});

test("Buka pengiriman: DeliveryDetailModal dengan canManage/canUpdate/canOpenOrder dari izin", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={open} />);
  const awal = muat("/warehouse-admin/desk");
  await aksi("wh-desk", "dl1"); await tunggu();
  let d = q("stub-delivery-detail");
  expect(d.dataset).toMatchObject({ id: "dl1", manage: "true", update: "true", order: "true" });
  expect(open).not.toHaveBeenCalled();
  await klik("stub-delivery-changed"); await tunggu();
  expect(muat("/warehouse-admin/desk")).toBeGreaterThan(awal);
});

test("Buka pengiriman tanpa logistics.manage: hanya-lihat; tanpa logistics.view → pindah layar", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={tanpa({ logistics: ["view"], order: [] })} onOpenDocument={open} />);
  await aksi("wh-desk", "dl1"); await tunggu();
  expect(q("stub-delivery-detail").dataset).toMatchObject({ manage: "false", update: "false", order: "false" });
  expect(roleDeskQueues(DESK.queues, "warehouse_admin", { wms: ["view"] })[2].rows[0].action_kind).toBe("open");
});

test("I3 — logistics.manage tanpa logistics.update: kelola ya, ubah status/foto tidak (server memeriksa logistics.update)", async () => {
  routeGet(PETA);
  await mount(<RoleDesk desk="warehouse_admin" currentUser={tanpa({ logistics: ["view", "manage"] })} onOpenDocument={jest.fn()} />);
  await aksi("wh-desk", "dl1"); await tunggu();
  expect(q("stub-delivery-detail").dataset).toMatchObject({ manage: "true", update: "false" });
});

test("I3 — logistics.update tanpa manage (peran kustom, bukan sopir): ubah status boleh; kategori sopir tanpa izin: tidak", async () => {
  routeGet(PETA);
  await mount(<RoleDesk desk="warehouse_admin" currentUser={{ ...tanpa({ logistics: ["view", "update"] }), role: "kurir_kustom" }}
    onOpenDocument={jest.fn()} />);
  await aksi("wh-desk", "dl1"); await tunggu();
  expect(q("stub-delivery-detail").dataset).toMatchObject({ manage: "false", update: "true" });
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  // Wewenang dari izin, bukan nama/kategori peran: peran "driver" tanpa `logistics.update` tidak mendapat tombol ubah.
  await mount(<RoleDesk desk="warehouse_admin" currentUser={{ ...tanpa({ logistics: ["view"] }), role: "driver" }} onOpenDocument={jest.fn()} />);
  await aksi("wh-desk", "dl1"); await tunggu();
  expect(q("stub-delivery-detail").dataset).toMatchObject({ manage: "false", update: "false" });
});

test("I3 — LogisticsView memakai rumus izin yang sama (canUpdate = logistics.update)", async () => {
  routeGet({});
  const lihat = async (user) => {
    await mount(<LogisticsView currentUser={user} selectedEntity="all" />);
    const d = q("stub-dispatch").dataset;
    const hasil = { manage: d.manage, update: d.update, hanyaLihat: Boolean(q("logistics-readonly")) };
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    return hasil;
  };
  expect(await lihat({ role: "staf_kustom", permissions: { logistics: ["view", "manage"] } }))
    .toEqual({ manage: "true", update: "false", hanyaLihat: false });
  expect(await lihat({ role: "staf_kustom", permissions: { logistics: ["view", "update"] } }))
    .toEqual({ manage: "false", update: "true", hanyaLihat: false });
  expect(await lihat({ role: "staf_kustom", permissions: { logistics: ["view"] } }))
    .toEqual({ manage: "false", update: "false", hanyaLihat: true });
  const src = fs.readFileSync(path.join(__dirname, "../logistics/LogisticsView.jsx"), "utf8");
  expect(src).not.toMatch(/canManage \|\| isDriver/);
});

test("Tugaskan SPK membuka InspectionDetailPanel di DetailModal", async () => {
  routeGet(PETA);
  const open = jest.fn();
  await mount(<RoleDesk desk="warehouse_admin" currentUser={WH} onOpenDocument={open} />);
  const awal = muat("/warehouse-admin/desk");
  await aksi("wh-desk", "i1"); await tunggu();
  expect(mockGet).toHaveBeenCalledWith("/api/inspections/i1");
  expect(mockGet).toHaveBeenCalledWith("/api/inspections/meta", expect.objectContaining({ params: { entity_id: "ent_kanda" } }));
  const modal = q("desk-spk-assign-modal");
  expect(modal).not.toBeNull();
  expect(modal.contains(q("stub-spk-panel"))).toBe(true);
  expect(q("stub-spk-panel").dataset).toMatchObject({ doc: "i1", kinds: "po_receipt" });
  expect(dialogs()).toBe(1);
  expect(open).not.toHaveBeenCalled();
  await klik("stub-spk-changed"); await tunggu();
  expect(muat("/warehouse-admin/desk")).toBeGreaterThan(awal);
  expect(q("stub-spk-panel")).not.toBeNull();   // dialog tetap terbuka (panel yang menutup dirinya)
});

test("tanpa inspection.assign → baris SPK tetap pindah layar", () => {
  const baris = (perms) => roleDeskQueues(DESK.queues, "warehouse_admin", perms)[3].rows[0].action_kind;
  expect(baris({ inspection: ["view"] })).toBe("open");
  expect(baris({ inspection: ["assign"] })).toBe("open");   // tanpa izin baca SPK server menolak GET
  expect(baris({ inspection: ["assign", "view"] })).toBe("assign_inspection");
});
