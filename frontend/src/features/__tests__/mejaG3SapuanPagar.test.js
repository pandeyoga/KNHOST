// Meja gelombang 3 (gate pohon akhir) — sapuan peran `audit_sales_roles_ux.py` membaca impor statis layar `my-desk`:
// `RoleDesk` → `roleDeskActions` → `approvalInboxData` (pemuat kotak masuk: /amendments, /approvals/backlog) dan
// `MyApprovalDecisionModal` → `approvalsMatrixApi` (/approvals/matrix, /approvals/matrix-log, /approvals/my-queue).
// Meja hanya memakai KONSTANTA (`KIND_META`, `SO_KIND_BY_TYPE`, `CAN_DECIDE`) dan fungsi setujui/tolak PR dari modul itu;
// pemuat kotak masuk & matriks TIDAK PERNAH dipanggil dari Meja Saya — uji ini mengunci itu untuk peran tanpa izin
// persetujuan (sales, desainer, gudang) maupun manajer yang membuka dialog keputusan di tempat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RoleDesk from "../desks/RoleDesk";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { forgetDocEntities } from "../../services/docEntityRegistry";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../home/ReturnDeskSummaryCard", () => ({
  __esModule: true, ...jest.requireActual("../home/ReturnDeskSummaryCard"),
  default: () => <div data-testid="return-desk-stub" />,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>{el}</EntityScopeProvider>); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const klikSemua = async (sel) => {
  for (const el of Array.from(document.body.querySelectorAll(sel))) {
    await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  }
};
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear(); forgetDocEntities();
});

// `/approvals/matrix` juga awalan `/approvals/matrix-log` — dicocokkan per segmen path, bukan substring.
const kena = (u, t) => { const p = u.replace(/^\/api/, "").split("?")[0]; return p === t || p.startsWith(`${t}/`); };
const dipanggil = (terlarang) => mockGet.mock.calls.map(([u]) => String(u)).filter((u) => terlarang.some((t) => kena(u, t)));

const baris = (over) => ({ ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko Andalas", value: 1000,
  age_days: 1, entity_id: "ent_ksc", action: "Lihat", action_kind: "open", ...over });
const DASAR = ["/amendments", "/approvals/backlog", "/approvals/matrix", "/approvals/matrix-log", "/approvals/my-queue"];
const INBOX = ["/approvals/queue", "/credit-overrides", "/cycle-count/sessions", "/price-approvals", "/purchase-orders",
  "/purchase-returns", "/sales-orders/cancel-requests", "/sales-returns"];
const LAIN = ["/design-requests/meta", "/design/reports/by-designer", "/design/reports/mine", "/rnd/revalidation/partners",
  "/rnd/revalidation/pic-queue", "/pdf/doc-types"];
// Per peran: alamat yang ditandai sapuan untuk peran itu (403) — harus NOL panggilan. Manajer memegang izin baca kotak
// masuk; untuknya cukup pemuat kotak masuk/matriks (DASAR) — dialog keputusan sah memanggil `GET /sales-orders/{id}`.
const KASUS = [
  ["sales", { order: ["view", "create"] }, [{ id: "so_menunggu", label: "Pesanan saya", count: 1, rows: [baris({})] }],
    [...DASAR, ...INBOX, ...LAIN]],
  ["designer", { design_request: ["view"] }, [{ id: "desain_saya", label: "Desain saya", count: 1,
    rows: [baris({ ref_type: "design_request", ref_id: "dr1", number: "DR-1", action: "Kerjakan" })] }],
    [...DASAR, ...INBOX, ...LAIN.filter((x) => x !== "/design-requests/meta")]],
  ["warehouse", { wms: ["view"], purchase_order: ["view"] }, [{ id: "po_terima", label: "PO siap terima", count: 1,
    rows: [baris({ ref_type: "purchase_order", ref_id: "po1", number: "PO-1", action: "Terima" })] }],
    [...DASAR, ...INBOX.filter((x) => x !== "/purchase-orders"), ...LAIN]],
  ["manager", { order: ["view", "approve"] }, [{ id: "so_acc", label: "SO menunggu ACC", count: 1,
    rows: [baris({ action: "Putuskan", approval_id: "apr1", approval_type: "kredit" })] }], DASAR],
];

test.each(KASUS)("Meja Saya %s: pemuat kotak masuk & matriks persetujuan tidak pernah dipanggil", async (role, permissions, queues, terlarang) => {
  mockGet.mockImplementation((u) => Promise.resolve({ data: String(u).includes("/desks/me") ? { role, queues } : {} }));
  await mount(<RoleDesk desk="me" currentUser={{ role, permissions }} onOpenDocument={() => {}} />);
  expect(mockGet.mock.calls.some(([u]) => String(u).includes("/desks/me"))).toBe(true);
  // Buka setiap pop-up baris dan tekan setiap tombol baris yang ada (aksi di tempat / pop-up).
  await klikSemua('[data-testid*="-row-"] button');
  await klikSemua('[data-testid*="-row-"]');
  await klikSemua('[role="dialog"] button');
  expect(dipanggil(terlarang)).toEqual([]);
});
