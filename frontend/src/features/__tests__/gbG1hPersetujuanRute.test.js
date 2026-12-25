// G1-H (tinjauan 5) — persetujuan PR per tingkat terbaca di rincian PR dan kabar sesudah menyetujui, dan rute makloon yang belum
// ada dibuat langsung dari panel pesanan khusus.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
const mockTanya = jest.fn();
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askConfirm: async (o) => { mockTanya(o); return true; } }));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true, default: ({ valueName }) => <span data-testid="bahan">{valueName}</span> }));

import DetailPanel from "../purchasing/PurchaseRequisitionDetailPanel";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import SpecialOrderFulfillmentPanel from "../sales/SpecialOrderFulfillmentPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
const tunggu = async () => { for (let i = 0; i < 12; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const RANTAI = [{ level: 1, label: "Manajer", status: "approved", approved_by: "Dewi" }, { level: 2, label: "Keuangan", status: "pending" }];
const pr = (lain = {}) => ({ id: "pr1", number: "PR-1", status: "pending_approval", source: "manual", total_est_amount: 72000000, approval_required: true,
  required_approval_role: "finance", approval_chain: RANTAI, decision: { can_approve: true, can_reject: true, waiting_for: "Keuangan", message: "" }, items: [{ line_no: 1, product_id: "p1", sku: "K-1", product_name: "Kain", quantity: 1, unit: "yard" }], ...lain });

beforeEach(() => { mockApi.get.mockReset(); mockApi.post.mockReset(); mockApi.get.mockResolvedValue({ data: {} }); });
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; });

describe("persetujuan PR per tingkat", () => {
  const buka = async (p, jawab) => {
    const kabar = jest.fn();
    mockApi.post.mockResolvedValue({ data: jawab });
    await mount(<DetailPanel pr={p} suppliers={[]} warehouses={[]} currentUser={{ role: "admin" }} onBack={() => {}} onChanged={kabar} reload={() => {}} />);
    return kabar;
  };

  test("rincian menyebut tingkat yang sudah dan belum diputus", async () => {
    await buka(pr(), pr());
    expect(q("pr-approval-levels").textContent).toBe("Manajer: disetujui Dewi. Keuangan: menunggu");
  });

  test("PR satu tingkat tetap seperti dulu", async () => {
    await buka(pr({ approval_chain: [{ level: 1, label: "Persetujuan", status: "pending" }], required_approval_role: "manager" }), pr());
    expect(q("pr-approval-levels").textContent).toMatch(/^Perlu /);
  });

  test("sesudah tingkat pertama, kabarnya menyebut yang masih menunggu", async () => {
    const awal = pr({ approval_chain: RANTAI.map((x) => ({ ...x, status: "pending" })) });
    const kabar = await buka(awal, pr());
    await klik("pr-action-approve");
    expect(mockTanya.mock.calls[0][0].message).toContain("sesudah semua tingkat menyetujui: Manajer, lalu Keuangan.");
    expect(mockApi.post).toHaveBeenCalledWith("/api/purchase-requisitions/pr1/approve", {});
    expect(kabar).toHaveBeenCalledWith("PR-1 disetujui di tingkat 1 dari 2. Masih menunggu Keuangan.");
  });

  test("yang bukan gilirannya melihat siapa yang ditunggu, bukan tombolnya", async () => {
    await buka(pr({ decision: { can_approve: false, can_reject: false, waiting_for: "Keuangan", message: "Jenjang ini harus disetujui orang lain." } }), pr());
    expect([q("pr-action-approve"), q("pr-action-reject")]).toEqual([null, null]);
    expect(q("pr-action-waiting").textContent).toBe("Menunggu Keuangan. Jenjang ini harus disetujui orang lain.");
  });

  test("sedang gilirannya: tombolnya tampil tanpa kalimat menunggu", async () => {
    await buka(pr(), pr());
    expect(q("pr-action-approve")).not.toBeNull();
    expect([q("pr-action-reject") === null, q("pr-action-waiting")]).toEqual([false, null]);
  });

  test.each([[pr(), "PR-1 disetujui di tingkat 1 dari 2. Masih menunggu Keuangan."], [pr({ status: "approved" }), "PR-1 — disetujui."]])(
    "dialog Persetujuan Saya memakai kabar yang sama (%#)", async (jawab, harap) => {
      const kabar = jest.fn();
      mockApi.post.mockResolvedValue({ data: jawab });
      await mount(<MyApprovalDecisionModal modal={{ item: { id: "pr1", number: "PR-1", stage: "purchase_request", title: "Kain" }, action: "approve" }} onClose={() => {}} onDone={kabar} />);
      await klik("my-approvals-modal-submit");
      expect(kabar).toHaveBeenCalledWith(harap);
    });
});

describe("rute makloon dari panel pesanan khusus", () => {
  const barang = (lain = {}) => ({
    key: "i1", line_no: 1, description: "Kain", quantity: 100, unit: "yard", quantity_base: 100, base_unit: "yard", source_mode: "supplier", route: "makloon",
    effective_route: "makloon", default_route: "purchase", status: "needs_data", error: "Artikel K-1 belum punya rute makloon.", data_kurang: "Artikel K-1 belum punya rute makloon.",
    tawarkan_rute: true, blockers: [], warnings: [], docs: [], active_docs: [], history_docs: [], prs: [], state: {}, ...lain,
  });
  const IZIN = { realize: true, makloon_route: true, choose_route: true, release: true };
  const ISIAN = { family: { id: "t1", name: "PARISIAN", stage: "finished", variants: [] },
    initial: { name: "Celup di Mitra A", steps: [{ kind: "makloon", stage_code: "celup", partner_id: "m1", contract_id: "", input_product_id: "b1", input_product_label: "PFD · Kain dasar" }] },
    opts: { stages: [{ stage_code: "celup", label: "Celup", from_stage: "pfd", to_stage: "finished", process_type: "celup", partners: [{ id: "m1", name: "Mitra A" }] }], suppliers: [], contracts: [], boms: [], stage_labels: {} } };
  const panel = async (n, can = IZIN, lain = {}) => {
    mockApi.get.mockImplementation(async (url) => ({ data: url.endsWith("/makloon-route") ? ISIAN : { items: [n], can } }));
    await mount(<SpecialOrderFulfillmentPanel order={{ id: "o1", status: "confirmed", pricing: { locked: true } }} onUpdated={() => {}} {...lain} />);
  };

  test("tombol Realisasi diganti tawaran membuat rute, isian terisi, lalu panel ikut berubah", async () => {
    await panel(barang());
    expect(q("od-ful-status-i1").textContent).toBe("Data master kurang");
    expect(q("od-ful-realize-i1")).toBeNull();
    mockApi.post.mockResolvedValue({ data: { route: { id: "r1" }, fulfillment: { items: [barang({ status: "ready", error: "", data_kurang: "", tawarkan_rute: false })] } } });
    await klik("od-ful-make-route-i1");
    expect([q("route-name").value, q("route-step-1-stage").value, q("route-step-1-partner").value, q("bahan").textContent]).toEqual(["Celup di Mitra A", "celup", "m1", "PFD · Kain dasar"]);
    await act(async () => { q("route-form").querySelector("form, [type=submit]")?.closest("form")?.requestSubmit?.(); });
    await tunggu();
    const [alamat, isi] = mockApi.post.mock.calls[0];
    expect(alamat).toBe("/api/special-orders/o1/fulfillment/i1/makloon-route");
    expect(isi.steps[0]).toMatchObject({ kind: "makloon", stage_code: "celup", partner_id: "m1", input_product_id: "b1" });
    expect(q("route-form")).toBeNull();
    expect(q("od-ful-make-route-i1")).toBeNull();
    expect(q("od-ful-realize-i1").textContent).toContain("Realisasi pengadaan");
  });

  test("tanpa akses mengubah rute: petunjuk siapa yang diminta, bukan tombol", async () => {
    await panel(barang(), { ...IZIN, makloon_route: false });
    expect(q("od-ful-make-route-i1")).toBeNull();
    expect(q("od-ful-route-ask-i1").textContent).toContain("mengubah rute produk");
  });

  test("selama rutenya belum ada, Buat PR tidak ditawarkan dan Buat rute menjadi langkah utamanya", async () => {
    const kurang = jest.fn();
    await panel(barang({ can_create_pr: false, belum_diminta: 100 }), { ...IZIN, create_pr: true }, { onKurang: kurang });
    expect(kurang).toHaveBeenLastCalledWith(true);   // menahan "Buat PR Pengadaan" di kepala pesanan
    expect(q("od-ful-create-pr-i1")).toBeNull();
    expect(q("od-ful-make-route-i1").className).toContain("primary-button");
  });

  test("galat Realisasi tampil di barangnya dan hilang sesudah dimuat ulang", async () => {
    await panel(barang({ status: "ready", error: "", data_kurang: "", tawarkan_rute: false }));
    mockApi.post.mockRejectedValue({ response: { status: 403, data: { detail: "PR-1 menunggu persetujuan Manajer." } } });
    await klik("od-ful-realize-i1");
    expect(q("od-ful-error-i1").textContent).toBe("PR-1 menunggu persetujuan Manajer.");
    expect(q("od-ful-error")).toBeNull();
    await klik("od-ful-refresh");
    expect(q("od-ful-error-i1")).toBeNull();
  });

  test("yang kurang bukan rutenya: hanya sebabnya yang disebut", async () => {
    await panel(barang({ tawarkan_rute: false, error: "Gramasi belum diisi.", data_kurang: "Gramasi belum diisi." }));
    expect(q("od-ful-error-i1").textContent).toBe("Gramasi belum diisi.");
    expect([q("od-ful-make-route-i1"), q("od-ful-route-ask-i1"), q("od-ful-realize-i1")]).toEqual([null, null, null]);
  });
});
