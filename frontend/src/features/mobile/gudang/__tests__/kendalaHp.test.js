// P1-E butir 3 (G-9) — barang tidak sesuai diputuskan di HP: Meja Gudang dan rincian barang masuk; roll yang sudah datang terlihat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileWarehouseApp from "../../MobileWarehouseApp";
import { setAccessContext } from "../../../../config/roles";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../sales/mobile/MobilePwa", () => ({ MobilePushBanner: () => null, MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: async () => "sudah dicek", askConfirm: async () => true, askChoice: async () => "" }));
jest.mock("../../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../../../components/ProductSelect", () => ({ onSelect, triggerTestId }) => <button data-testid={triggerTestId} onClick={() => onSelect({ id: "p1" })} />);
jest.mock("../../pindai/tanda", () => ({ tandaPindai: () => {} }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const IZIN = { wms: ["*"], goods_receipt: ["view", "create", "count"], transfer: ["view", "create"], inventory: ["view", "cycle_count"], logistics: ["view"], sales_return: ["view"], task: ["view"], bs: ["view"], order: ["view"] };
const staf = { id: "u1", name: "Sari", role: "warehouse", permissions: IZIN, allowed_entity_ids: ["ent_ksc"], view_resources: null };
const admin = { ...staf, id: "u2", name: "Hendra", role: "warehouse_admin", permissions: { ...IZIN, transfer: ["*"], inventory: ["*"], inspection: ["*"], approval: ["view"] } };
const TUGAS = { id: "t1", flow_type: "inbound", task_type: "inbound", status: "escalated", product_name: "FINE COTTON", po_number: "PO-39", expected_qty: 150, received_qty: 99.75, unit: "yard",
  escalation: { status: "pending_review", reason: "satu roll belum datang", escalated_by: "Sari", escalated_at: "2026-12-24T02:00:00Z" } };
const MASUK = [TUGAS];
const KELUAR = [];
let jawab;
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/"); Element.prototype.scrollTo = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  jawab = { "/api/inbound/tasks/t1/scanned-rolls": { rolls: [{ id: "r1", roll_no: "RL-1", declared_task_qty: 49.75, grade: "A" }, { id: "r2", roll_no: "RL-2", declared_task_qty: 50, grade: "A" }] },
    "/api/home/warehouse": { waiting_boards: [{ key: "wms_escalation", rows: [{ id: "t1", number: "PO-39", title: "FINE COTTON", note: "Kurang 50,25 yard", tugas: TUGAS }] }] }, "/api/wms/hp/ringkas": { jumlah: { inbound: 2, outbound: 1, transfer: 3, opname: 1 } } };
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url, c) => {
    if (url === "/api/wms/tasks") return Promise.resolve({ data: c?.params?.jenis === "inbound" ? MASUK : c?.params?.jenis === "keluar" ? KELUAR : [], headers: {} });
    return Promise.resolve({ data: jawab[url] ?? [], headers: {} });
  });
});
let host; let root;
const pasang = async (user, props = {}) => {
  setAccessContext(user); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<EntityScopeProvider entities={props.entities}><MobileWarehouseApp user={user} entities={[]} {...props} /></EntityScopeProvider>); }); await tunggu();
};
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ") || "";

const isi = async (id, v) => { const el = q(id); await act(async () => {
  Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };

test("Meja Gudang: barang kurang tampil dan diputuskan di kartunya; bawaannya terima yang datang", async () => {
  mockPost.mockResolvedValue({ data: {} });
  await pasang(admin);
  expect(teks("hp-meja-t1")).toContain("Kurang 50,25 yard"); expect(q("hp-meja-tolak-t1")).toBeNull();
  await klik("hp-meja-setujui-t1");
  expect(teks("esc-pilihan")).toContain("Terima yang datang saja, 99,75 yard");
  await klik("escalation-resolve-submit"); expect(mockPost).not.toHaveBeenCalled(); expect(teks("escalation-resolve-modal")).toContain("Tulis dulu catatan");   // catatan wajib
  await isi("esc-resolution-notes", "pemasok kurang kirim"); await klik("escalation-resolve-submit");
  expect(mockPost).toHaveBeenCalledWith("/api/inbound/tasks/t1/resolve-escalation", null, { params: { adjusted_qty: 99.75, resolution_notes: "pemasok kurang kirim" } });
  expect(q("escalation-resolve-modal")).toBeNull();
});

test("sisanya masih datang = jumlah tidak dikirim; jumlah lain memakai koma Indonesia", async () => {
  mockPost.mockResolvedValue({ data: {} });
  await pasang(admin); await klik("hp-meja-setujui-t1"); await klik("esc-pilih-lanjut"); await isi("esc-resolution-notes", "besok menyusul"); await klik("escalation-resolve-submit");
  expect(mockPost.mock.calls[0][2].params).toEqual({ resolution_notes: "besok menyusul" });
  await klik("hp-meja-setujui-t1"); await klik("esc-pilih-lain"); await isi("esc-resolution-notes", "sesuai surat jalan"); await isi("esc-adjusted-qty", "120,5"); await klik("escalation-resolve-submit");
  expect(mockPost.mock.calls[1][2].params).toEqual({ adjusted_qty: 120.5, resolution_notes: "sesuai surat jalan" });
});

test("rincian barang masuk: roll yang sudah datang terlihat; tombol Putuskan hanya untuk yang berhak", async () => {
  await pasang(admin, { initialTab: "inbound" }); await klik("mw-task-t1-buka");
  expect(teks("hp-terima-kemajuan")).toContain("2 roll"); expect(q("hp-terima-roll-r1")).not.toBeNull(); expect(q("hp-terima-roll-r1").disabled).toBe(true);
  expect(teks("hp-terima-kendala")).toContain("satu roll belum datang"); expect(q("hp-terima-putuskan")).not.toBeNull();
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  await pasang({ ...staf, permissions: { ...IZIN, wms: ["view", "update"] } }, { initialTab: "inbound" }); await klik("mw-task-t1-buka");
  expect(teks("hp-terima-kemajuan")).toContain("2 roll"); expect(q("hp-terima-putuskan")).toBeNull();
});

test("sudah diputus tetapi jumlahnya belum penuh: bisa selesai, dan roll susulan tetap bisa ditambah", async () => {
  MASUK[0] = { ...TUGAS, status: "qc_check" };
  await pasang(staf, { initialTab: "inbound" }); await klik("mw-task-t1-buka");
  expect(q("hp-terima-tutup")).not.toBeNull(); expect(q("hp-terima-ketik")).not.toBeNull();
  MASUK[0] = TUGAS;
});
