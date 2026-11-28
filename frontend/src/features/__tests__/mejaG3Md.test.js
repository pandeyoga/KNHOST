// Meja gelombang 3 · Tugas 6 — Meja MD & Meja Saya desainer: permintaan desain, sample R&D (DetailModal) dan
// setujui/tolak PR (MyApprovalDecisionModal) di tempat. Tanpa izin / bukan giliran pelaku → navigasi lama.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RoleDesk from "../desks/RoleDesk";
import { docEntityFor, forgetDocEntities } from "../../services/docEntityRegistry";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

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

// ── Meja MD ──────────────────────────────────────────────────────────────────────────────────────────────────────
const DSR = { ref_type: "design_request", ref_id: "dr1", number: "DSR-1", title: "Toko Andalas", entity_id: "ent_kanda",
  badge: "belum ditugaskan", action: "Buka", action_kind: "open", age_days: 1 };
const SMP = { ref_type: "md_sample", ref_id: "sm1", number: "SMP-1", title: "Rayon Parang", entity_id: "ent_kanda",
  badge: "perlu diputuskan", action: "Buka", action_kind: "open", age_days: 1 };
const SMP_SKU = { ...SMP, ref_id: "sm2", number: "SMP-2", sku_pending: true, badge: "SKU belum lahir · lengkapi spesifikasi" };
const PR_MENUNGGU = { ref_type: "purchase_requisition", ref_id: "pr1", number: "PR-1", title: "Benang kebutuhan", value: 750000,
  entity_id: "ent_kanda", badge: "menunggu persetujuan", action: "Buka", action_kind: "open", age_days: 3,
  awaiting_approval: true, requester: "Sari Pemohon" };
const PR_BUKAN_GILIRAN = { ...PR_MENUNGGU, ref_id: "pr2", number: "PR-2", awaiting_approval: undefined, requester: undefined };
const PR_DRAF = { ...PR_BUKAN_GILIRAN, ref_id: "pr3", number: "PR-3", badge: "draf" };
const MD = { queues: [
  { id: "desain", label: "Permintaan desain", count: 1, value_kind: "count", action_label: "Buka", rows: [DSR] },
  { id: "sample", label: "Sample & labdip", count: 2, value_kind: "count", action_label: "Buka", rows: [SMP, SMP_SKU] },
  { id: "pr", label: "Permintaan pembelian bahan", count: 3, action_label: "Buka", rows: [PR_MENUNGGU, PR_BUKAN_GILIRAN, PR_DRAF] },
] };
const DOC_DSR = { id: "dr1", number: "DSR-1", status: "submitted", customer_name: "Toko Andalas", brief: "Motif parang", items: [], references: [] };
const SAMPLE = { id: "sm1", number: "SMP-1", status: "assessed", title: "Rayon Parang", rounds: [], suppliers: [] };
const PETA_MD = { "/md/desk": MD, "/design-requests/meta": { designers: [], target_types: [], sources: [], role: "md" },
  "/design-requests/dr1": DOC_DSR, "/rnd/sample-types": [{ value: "labdip", label: "Labdip" }], "/rnd/samples/sm1": SAMPLE };
const MDU = { role: "md", permissions: { design_request: ["view"], rnd: ["view"], purchase_requisition: ["view", "approve", "reject"] } };

test("Kerjakan desain membuka DesignRequestDetailPanel di DetailModal, perubahan memuat ulang meja", async () => {
  routeGet(PETA_MD);
  const open = jest.fn();
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={open} />);
  const awal = muat("/md/desk");
  await klik("md-desk-action-dr1"); await tunggu();
  expect(q("desk-design-modal")).not.toBeNull();
  expect(q("dsr-detail-panel")).not.toBeNull();
  expect(q("md-desk-detail")).toBeNull();
  expect(dialogs()).toBe(1);
  expect(mockGet).toHaveBeenCalledWith("/api/design-requests/dr1");
  expect(docEntityFor("/api/design-requests/dr1")).toBe("ent_kanda");
  await esc(); await tunggu();
  expect(q("desk-design-modal")).toBeNull();
  expect(muat("/md/desk")).toBeGreaterThan(awal);
  expect(open).not.toHaveBeenCalled();
});

test("sample R&D membuka SampleDetailPanel di DetailModal", async () => {
  routeGet(PETA_MD);
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  await klik("md-desk-action-sm1"); await tunggu();
  expect(q("desk-sample-modal")).not.toBeNull();
  expect(q("sample-detail-panel")).not.toBeNull();
  expect(mockGet).toHaveBeenCalledWith("/api/rnd/samples/sm1");
  expect(dialogs()).toBe(1);
});

test("M3 — tautan sample saudara (labdip multi-warna) di meja membuka sample itu di dialog yang sama", async () => {
  const batch = { color_batch_id: "cb1", color_batch_size: 2 };
  routeGet({ ...PETA_MD, "/rnd/samples/sm1": { ...SAMPLE, ...batch, color_batch_index: 1 },
    "/rnd/samples/sm3": { ...SAMPLE, id: "sm3", number: "SMP-3", ...batch, color_batch_index: 2 },
    "/rnd/samples": { items: [{ id: "sm1", number: "SMP-1", color_batch_index: 1, status: "assessed" },
      { id: "sm3", number: "SMP-3", color_batch_index: 2, status: "sent" }] } });
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  await klik("md-desk-action-sm1"); await tunggu();
  expect(q("sample-batch-sm3")).not.toBeNull();
  await klik("sample-batch-sm3"); await tunggu();
  expect(mockGet).toHaveBeenCalledWith("/api/rnd/samples/sm3");
  expect(q("desk-sample-modal")).not.toBeNull();
  expect(dialogs()).toBe(1);
});

test("sample sku_pending → pindah layar", async () => {
  routeGet(PETA_MD);
  const open = jest.fn();
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={open} />);
  await klik("md-desk-action-sm2"); await tunggu();
  expect(q("desk-sample-modal")).toBeNull();
  expect(q("md-desk-detail-action-nav")).not.toBeNull();
  await klik("md-desk-detail-action");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "rnd-samples" }));
});

test("PR menunggu: Setujui lewat MyApprovalDecisionModal (POST approve)", async () => {
  routeGet(PETA_MD);
  mockPost.mockResolvedValue({ data: {} });
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  const awal = muat("/md/desk");
  await klik("md-desk-action-pr1"); await tunggu();
  expect(q("my-approvals-modal")).not.toBeNull();
  expect(teks(q("my-approvals-modal"))).toContain("Sari Pemohon");
  expect(docEntityFor("/api/purchase-requisitions/pr1/approve")).toBe("ent_kanda");
  await klik("my-approvals-modal-submit"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/purchase-requisitions/pr1/approve", { notes: "" });
  expect(mockToast).toHaveBeenCalledWith(expect.objectContaining({ title: expect.stringContaining("PR-1") }));
  expect(q("my-approvals-modal")).toBeNull();
  expect(muat("/md/desk")).toBeGreaterThan(awal);
});

test("Tolak PR alasan < 5 huruf ditolak di form", async () => {
  routeGet(PETA_MD);
  mockPost.mockResolvedValue({ data: {} });
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  await klik("md-desk-number-pr1"); await tunggu();
  await klik("md-desk-detail-action-0"); await tunggu();
  expect(q("md-desk-detail")).toBeNull();
  expect(q("my-approvals-modal")).not.toBeNull();
  expect(q("my-approvals-modal-submit").disabled).toBe(true);
  const alasan = q("my-approvals-reason");
  const isi = (v) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(alasan, v);
    alasan.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await isi("abc");
  expect(q("my-approvals-modal-submit").disabled).toBe(true);
  await isi("stok masih cukup");
  expect(q("my-approvals-modal-submit").disabled).toBe(false);
  await klik("my-approvals-modal-submit"); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/purchase-requisitions/pr1/reject", { notes: "stok masih cukup" });
});

test("PR sudah diputus orang lain: pesan server di dialog, meja dimuat ulang", async () => {
  routeGet(PETA_MD);
  mockPost.mockRejectedValue({ response: { status: 400, data: { detail: "PR sudah disetujui." } } });
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  await klik("md-desk-action-pr1"); await tunggu();
  const awal = muat("/md/desk");
  await klik("my-approvals-modal-submit"); await tunggu();
  expect(teks(q("my-approvals-modal"))).toContain("PR sudah disetujui.");
  expect(muat("/md/desk")).toBeGreaterThan(awal);
  expect(mockToast).not.toHaveBeenCalled();
});

test("tanpa purchase_requisition.approve → pindah layar", async () => {
  routeGet(PETA_MD);
  const open = jest.fn();
  await mount(<RoleDesk desk="md" currentUser={{ role: "md", permissions: { design_request: ["view"], purchase_requisition: ["view"] } }}
    onOpenDocument={open} />);
  await klik("md-desk-action-pr1"); await tunggu();
  expect(q("my-approvals-modal")).toBeNull();
  expect(q("md-desk-detail-action-nav")).not.toBeNull();
  await klik("md-desk-detail-action");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ view: "purchase-requisitions" }));
  expect(mockPost).not.toHaveBeenCalled();
});

test("PR bukan giliran pelaku atau draf → pindah layar meski berizin approve", async () => {
  routeGet(PETA_MD);
  await mount(<RoleDesk desk="md" currentUser={MDU} onOpenDocument={() => {}} />);
  for (const id of ["pr2", "pr3"]) {
    await klik(`md-desk-action-${id}`); await tunggu();
    expect(q("my-approvals-modal")).toBeNull();
    expect(q("md-desk-detail-action-nav")).not.toBeNull();
    await esc(); await tunggu();
  }
  expect(mockPost).not.toHaveBeenCalled();
});

// ── Meja Saya desainer ───────────────────────────────────────────────────────────────────────────────────────────
test("Meja Saya desainer: Kerjakan (desain_saya) di tempat; Ambil (desain_bebas) tetap pindah layar", async () => {
  // Tangkapan gelombang 3: pelaku bercakupan sendiri hanya boleh membuka permintaan yang ditugaskan kepadanya
  // (`GET /design-requests/{id}` → 403 "…yang ditugaskan kepada Anda."), jadi permintaan BEBAS tidak dibuka di tempat.
  const saya = { ...DSR, action: "Kerjakan" };
  const bebas = { ...DSR, ref_id: "dr2", number: "DR-2", action: "Ambil" };
  routeGet({ ...PETA_MD, "/desks/me": { role: "designer", queues: [
    { id: "giliran_saya", label: "Giliran saya", count: 0, rows: [] },
    { id: "desain_saya", label: "Desain saya", count: 1, value_kind: "count", action_label: "Kerjakan", rows: [saya] },
    { id: "desain_bebas", label: "Permintaan desain bebas", count: 1, value_kind: "count", action_label: "Ambil", rows: [bebas] }] } });
  const open = jest.fn();
  await mount(<RoleDesk desk="me" currentUser={{ role: "designer", permissions: { design_request: ["view"] } }} onOpenDocument={open} />);
  await klik("my-desk-action-dr1"); await tunggu();
  expect(q("desk-design-modal")).not.toBeNull();
  expect(q("dsr-detail-panel")).not.toBeNull();
  expect(open).not.toHaveBeenCalled();
  await esc(); await tunggu();
  mockGet.mockClear();
  await klik("my-desk-action-dr2"); await tunggu();
  // Bukan aksi di tempat → pop-up baris (panel umum, tanpa GET pratinjau yang pasti 403), lalu tombol kaki pindah layar.
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/design-requests/dr2"))).toBe(false);
  expect(q("desk-design-modal")).toBeNull();
});
