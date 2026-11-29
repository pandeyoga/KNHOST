// G2-C1 Fase 0 layar (audit 06 P7/F7/H5/S6) — tombol dan tampilan mengikuti IZIN, jawaban server, atau SIFAT peran
// (`data_scope`, `kategori_kerja`), bukan nama peran. Prinsip pemilik 29 Nov: "stop asumsi ini role siapa".
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), put: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));

// eslint-disable-next-line import/first
import { canActOn } from "../../components/NotificationCenter";
// eslint-disable-next-line import/first
import POCompactPanel from "../admin/po/POCompactPanel";
// eslint-disable-next-line import/first
import { ownBlocked, poDecideParams } from "../admin/po/poDecide";
// eslint-disable-next-line import/first
import { fetchCanDecide } from "../../hooks/useCanDecide";
// eslint-disable-next-line import/first
import { categoryOf, dataScopeOf, registerDynamicRoles } from "../../config/roles";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}

let jawab = {};
beforeEach(() => {
  jawab = { allowed: true, message: "", kontrol: { ditolak: false, sendiri: false } };
  mockGet.mockImplementation((url) => {
    if (url === "/api/approval-policies/can-decide/me") return Promise.resolve({ data: jawab });
    return Promise.resolve({ data: { entities: [], modes: {} } });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});

const PO = { id: "po1", po_number: "PO-1", status: "waiting_approval", entity_id: "ent_ksc", total_amount: 1_000_000,
  grand_total: 1_110_000, created_by_id: "usr_pembuat", items: [],
  approval_chain: [{ level: 1, status: "pending", policy_kind: "purchase_order" }] };

test("P7 lonceng: Setujui langsung = izin pintu endpoint, bukan peringkat peran", () => {
  expect(canActOn({ purchase_order: ["view", "approve"] }, "po_approve")).toBe(true);
  expect(canActOn({ purchase_order: ["view"] }, "po_approve")).toBe(false);
  expect(canActOn({ vendor_bill: ["approve"] }, "vendor_bill_approve")).toBe(true);
  expect(canActOn({ accounting: ["view"] }, "vendor_bill_approve")).toBe(false);
  expect(canActOn({ purchase_order: ["approve"] }, "jenis_lain")).toBe(false);
});

test("P7 PO: pertanyaan ke server memuat kontrol dua orang pembuat PO", async () => {
  expect(poDecideParams(PO)).toEqual({ docKind: "purchase_order", entityId: "ent_ksc", amount: 1_000_000, level: 1,
    kontrol: "setujui_po", pengajuId: "usr_pembuat", nominal: 1_110_000 });
  expect(poDecideParams({ ...PO, status: "pending" })).toBeNull();
  await fetchCanDecide(poDecideParams(PO));
  expect(mockGet).toHaveBeenCalledWith("/api/approval-policies/can-decide/me", { params: {
    doc_kind: "purchase_order", entity_id: "ent_ksc", amount: 1_000_000, level: 1, action: "approve",
    kontrol: "setujui_po", pengaju_id: "usr_pembuat", nominal: 1_110_000 } });
});

test("P7 PO kompak: tombol Setujui dari jawaban server (peran apa pun), bukan peringkat", async () => {
  const a = await mount(<POCompactPanel po={PO} currentUser={{ id: "usr_lain", role: "peran_kustom_x", permissions: {} }} />);
  expect(a.querySelector('[data-testid="approve-po-button"]')).not.toBeNull();
  jawab = { allowed: false, message: "Bukan jenjang Anda.", kontrol: { ditolak: false } };
  const b = await mount(<POCompactPanel po={{ ...PO, id: "po2" }}
    currentUser={{ id: "usr_lain", role: "admin", permissions: {} }} />);
  expect(b.querySelector('[data-testid="approve-po-button"]')).toBeNull();   // Admin pun mengikuti jawaban server
});

test("P7 pembuat PO: boleh menyetujui sendiri hanya bila server bilang tidak ditolak (izin putus sendiri)", () => {
  const pembuat = { id: "usr_pembuat", role: "manager" };
  expect(ownBlocked(PO, pembuat, { kontrol: { ditolak: true } })).toBe(true);
  expect(ownBlocked(PO, pembuat, { kontrol: { ditolak: false, alasan_sendiri: "izin_putus_sendiri" } })).toBe(false);
  expect(ownBlocked(PO, pembuat, undefined)).toBe(true);                    // belum ada jawaban → tertahan
  expect(ownBlocked(PO, { id: "usr_lain", role: "sales" }, undefined)).toBe(false);
  expect(ownBlocked(PO, { id: "usr_pembuat", role: "admin" }, { kontrol: { ditolak: true } })).toBe(true);   // bukan nama
});

test("S6/H5 sifat peran: cakupan data & kategori kerja dari /api/roles, bukan nama peran", () => {
  expect(dataScopeOf("sales")).toBe("milik_sendiri");                       // cadangan tertulis = bawaan server
  expect(dataScopeOf("manager")).toBe("semua");
  registerDynamicRoles([
    { id: "sales", custom: false, data_scope: "semua", kategori_kerja: "sales" },
    { id: "kasir_lapangan", custom: true, label: "Kasir Lapangan", base_role: "", data_scope: "milik_sendiri",
      kategori_kerja: "sales" },
  ]);
  expect(dataScopeOf("sales")).toBe("semua");                               // Admin mengubah sifat peran Sales
  expect(dataScopeOf("kasir_lapangan")).toBe("milik_sendiri");              // peran kustom tanpa acuan
  expect(categoryOf("kasir_lapangan")).toBe("sales");
  registerDynamicRoles([{ id: "sales", custom: false, data_scope: "milik_sendiri", kategori_kerja: "sales" }]);
});
