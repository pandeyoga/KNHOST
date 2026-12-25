// G6-D — Prospek: daftar per tahap, diam ditandai, rincian (riwayat tahap + alasan gagal), tahap Kalah selalu bertanya alasan
// (komputer & HP), dan form yang sama di komputer & HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LeadsPipeline from "../LeadsPipeline";
import MobileLeads from "../../sales/mobile/MobileLeads";

const mockGet = jest.fn(); const mockPatch = jest.fn(); const mockOffline = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), patch: (...a) => mockPatch(...a), post: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../utils/offlineQueue", () => ({ offlinePost: (...a) => mockOffline(...a) }));
jest.mock("../../../services/confirmService", () => ({ askConfirm: (...a) => mockTanya(...a), askChoice: jest.fn() }));
jest.mock("../../../utils/feedback", () => ({ __esModule: true, default: () => {}, notifySuccess: () => {} }));
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} disabled={p.disabled} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="" />{(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ENUMS = { enums: {
  lead_stage: { values: [{ value: "new", label: "Baru" }, { value: "proposal", label: "Penawaran" }, { value: "won", label: "Menang", closed: true }, { value: "lost", label: "Kalah", closed: true }] },
  lead_source: { values: [{ value: "walk_in", label: "Datang langsung" }] },
  lead_lost_reason: { values: [{ value: "harga", label: "Harga tidak cocok" }, { value: "stok", label: "Barang tidak ada" }] },
  visit_outcome: { values: [] },
} };
const LEAD = { id: "a", name: "Pak Ani", company: "Toko Ani", phone: "0811", stage: "new", source: "walk_in", est_value: 5000000, owner_id: "s1", owner_name: "Sari", silent: true, silent_days: 21, next_follow_up: null, created_at: "2099-01-01T00:00:00Z" };
const RINCIAN = { lead: { ...LEAD, stage: "proposal" }, interactions: [{ id: "i1", channel: "visit", notes: "suka katun polos", occurred_at: "2099-01-02T03:00:00Z", created_by: "Sari" }], visits: [], plans: [], follow_ups: [],
  stage_history: [{ from: "", to: "new", at: "2099-01-01T00:00:00Z", by: "Sari" }, { from: "new", to: "lost", at: "2099-01-03T00:00:00Z", by: "Sari", reason: "harga", note: "selisih 2.000" }, { from: "lost", to: "proposal", at: "2099-01-05T00:00:00Z", by: "Sari" }] };
let daftar; let roots = [];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const isi = async (id, nilai) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  }); await flush();
};
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await flush();
}
const MANAJER = { id: "m1", role: "manager", permissions: { customer: ["view", "create", "update"] } };
beforeEach(() => {
  daftar = [LEAD];
  mockGet.mockImplementation((url, o) => {
    if (url.endsWith("/enums")) return Promise.resolve({ data: ENUMS });
    if (url.endsWith("/crm/leads/a")) return Promise.resolve({ data: RINCIAN });
    if (url.endsWith("/pipeline-stats")) return Promise.resolve({ data: { by_stage: { new: { count: 1, value: 5000000 }, won: { count: 2, value: 1 } }, win_rate: 50, open_count: 1, open_value: 5000000, won_value: 1, total: 4 } });
    if (url.endsWith("/sales-users")) return Promise.resolve({ data: [{ id: "s1", name: "Sari" }] });
    if (url.endsWith("/crm/leads")) return Promise.resolve({ data: o?.params?.page ? { items: daftar, total: daftar.length, page: 1, page_size: 20, has_more: false } : daftar });
    return Promise.resolve({ data: [] });
  });
  mockPatch.mockResolvedValue({ data: {} }); mockOffline.mockResolvedValue({ queued: false, data: {} }); mockTanya.mockResolvedValue(false);
});
afterEach(async () => { await act(async () => { roots.forEach((r) => r.unmount()); }); roots = []; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("daftar per tahap: prospek diam ditandai; pilih tahap menyaring di server; kosong tetap berkepala tabel", async () => {
  await mount(<LeadsPipeline currentUser={MANAJER} selectedEntity="ent_ksc" />);
  expect(q("lead-row-a").textContent).toContain("Diam 21 hari");
  await isi("lead-tahap", "proposal");
  const akhir = mockGet.mock.calls.filter(([u, o]) => u.endsWith("/crm/leads") && o?.params?.page_size === 20).pop();
  expect(akhir[1].params).toMatchObject({ stage: "proposal", entity_id: "ent_ksc" });
  await klik("lead-kpi-diam");
  expect(mockGet.mock.calls.some(([, o]) => o?.params?.silent && o.params.page_size === 20)).toBe(true);
  daftar = [];
  await isi("lead-tahap", "");
  ["Nama", "Tahap", "Nilai perkiraan", "Tindak lanjut", "Belum ada prospek"].forEach((t) => expect(q("lead").textContent).toContain(t));
});

test("klik baris → rincian dengan riwayat tahap, alasan gagal, dan catatan; pindah ke Kalah menanyakan alasan", async () => {
  await mount(<LeadsPipeline currentUser={MANAJER} />);
  await klik("lead-row-a");
  expect(q("prospek-riwayat").textContent).toContain("Harga tidak cocok: selisih 2.000");
  expect(q("prospek-catatan").textContent).toContain("suka katun polos");
  await isi("prospek-tahap", "lost");
  expect(mockPatch).not.toHaveBeenCalled();
  expect(q("lead-gagal-simpan").disabled).toBe(true);
  await isi("lead-gagal-alasan", "stok");
  await isi("lead-gagal-catatan", "navy habis");
  await klik("lead-gagal-simpan");
  expect(mockPatch).toHaveBeenCalledWith("/api/crm/leads/a", { stage: "lost", lost_reason: "stok", lost_note: "navy habis" });
});

test("HP: tahap Kalah menanyakan alasan; prospek baru memakai form yang sama dan bertanya sebelum ditutup", async () => {
  await mount(<MobileLeads user={{ id: "s1" }} />);
  await isi("m-lead-stage-a", "lost");
  expect(mockPatch).not.toHaveBeenCalled();
  expect(q("lead-gagal")).not.toBeNull();
  await isi("lead-gagal-alasan", "harga");
  await klik("lead-gagal-simpan");
  expect(mockPatch.mock.calls[0][1]).toEqual({ stage: "lost", lost_reason: "harga", lost_note: "" });
  await klik("m-lead-new");
  await isi("lead-form-name", "Bu Baru");
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); }); await flush();
  expect(mockTanya).toHaveBeenCalled();
  await klik("lead-form-save");
  expect(mockOffline.mock.calls[0][0]).toBe("/api/crm/leads");
  expect(mockOffline.mock.calls[0][1]).toMatchObject({ name: "Bu Baru", stage: "new", source: "walk_in", est_value: 0 });
});
