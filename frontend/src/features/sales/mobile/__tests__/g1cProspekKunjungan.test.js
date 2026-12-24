// G1-C — HP: tahap prospek dari server (bukan daftar sendiri), "Jadi pelanggan" membuka dialog isian, dan selesai kunjungan
// menanyakan hasil + pesanan (dulu selalu "Lainnya").
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileLeads from "../MobileLeads";
import { MobileVisits } from "../MobileFieldViews";
import { VisitOutcomePill } from "../../../hr/VisitResultFields";

const mockGet = jest.fn();
const mockPatch = jest.fn();
const mockOffline = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), patch: (...a) => mockPatch(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../../utils/offlineQueue", () => ({ offlinePost: (...a) => mockOffline(...a) }));
jest.mock("../../../pricing/SpecialPriceRequestForm", () => () => null);
jest.mock("../../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} disabled={p.disabled} onChange={(e) => p.onValueChange(e.target.value)}>
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ENUMS = { enums: {
  lead_stage: { values: [{ value: "new", label: "Baru" }, { value: "qualified", label: "Kualifikasi" }, { value: "won", label: "Menang", closed: true }] },
  lead_source: { values: [{ value: "walk_in", label: "Datang langsung" }] },
  visit_outcome: { values: [{ value: "order", label: "Pesanan", asks_order: true }, { value: "no_order", label: "Tanpa pesanan", lama: ["no_order_lama"] }] },
} };
let jawab = {};
let root;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
async function buka(el) {
  mockGet.mockImplementation((url) => {
    const k = Object.keys(jawab).find((x) => url.includes(x));
    return k ? Promise.resolve({ data: jawab[k] }) : Promise.resolve({ data: url.endsWith("/enums") ? ENUMS : [] });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
}
async function pilih(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
beforeEach(() => { mockPatch.mockResolvedValue({ data: {} }); mockOffline.mockResolvedValue({ data: {} }); });
afterEach(async () => { await act(async () => root?.unmount()); document.body.innerHTML = ""; jawab = {}; jest.clearAllMocks(); });

test("tahap prospek = daftar server; tahap lama tetap tampil; yang selesai disembunyikan sampai diminta", async () => {
  jawab = { "/crm/leads": [{ id: "a", name: "Ani", stage: "new" }, { id: "b", name: "Budi", stage: "contacted" },
    { id: "c", name: "Cici", stage: "won", customer_id: "cus" }] };
  await buka(<MobileLeads />);
  expect([...q("m-lead-stage-a").options].map((o) => o.value)).toEqual(["new", "qualified", "won"]);
  expect(q("m-leads-stage-new").textContent).toContain("Budi");
  expect(q("m-lead-c")).toBeNull();
  await klik(q("m-leads-toggle-closed"));
  expect(q("m-lead-done-c")).not.toBeNull();
  await pilih(q("m-lead-stage-a"), "qualified");
  expect(mockPatch).toHaveBeenCalledWith("/api/crm/leads/a", { stage: "qualified" });
});

test("Jadi pelanggan membuka dialog isian (tidak lagi mengirim data kosong)", async () => {
  jawab = { "/crm/leads": [{ id: "a", name: "Ani", company: "Toko Ani", phone: "0811", stage: "new" }] };
  await buka(<MobileLeads />);
  await klik(q("m-lead-convert-a"));
  expect(q("lead-convert-name").value).toBe("Toko Ani");
  expect(q("lead-convert-pic").value).toBe("Ani");
  expect(q("lead-convert-confirm").disabled).toBe(true);
});

test("selesai kunjungan: hasil wajib dipilih; hasil pesanan menautkan pesanan pelanggan itu", async () => {
  jawab = { "/hr/visits/me": { ongoing: { id: "v1", customer_id: "c1", customer_name: "Toko Ani", check_in: { ts: "2026-12-23T09:00:00" } }, today: [], count_today: 1 },
    "/sales-orders": { items: [{ id: "so1", number: "KSC/SO-1", created_at: "2026-12-23T02:00:00Z", grand_total: 1000 }] } };
  await buka(<MobileVisits />);
  expect(q("m-visit-checkout").disabled).toBe(true);
  await klik(q("m-visit-outcome-order"));
  expect(mockGet).toHaveBeenCalledWith("/api/sales-orders", { params: { customer_id: "c1", page: 1, page_size: 50 } });
  await pilih(q("m-visit-linked-so"), "so1");
  await klik(q("m-visit-checkout"));
  expect(mockOffline.mock.calls[0].slice(0, 2)).toEqual(["/api/hr/visits/v1/check-out", { outcome: "order", notes: "", linked_so_id: "so1" }]);
});

test("ganti hasil menjadi tanpa pesanan → tautan pesanan tidak ikut terkirim; galat tidak menghapus isian", async () => {
  jawab = { "/hr/visits/me": { ongoing: { id: "v1", customer_id: "c1", customer_name: "Toko Ani", check_in: {} }, today: [] },
    "/sales-orders": { items: [{ id: "so1", number: "SO-1" }] } };
  mockOffline.mockRejectedValueOnce({ response: { data: { detail: "Kunjungan sudah selesai." } } });
  await buka(<MobileVisits />);
  await klik(q("m-visit-outcome-order"));
  await pilih(q("m-visit-linked-so"), "so1");
  await klik(q("m-visit-outcome-no_order"));
  await klik(q("m-visit-checkout"));
  expect(mockOffline.mock.calls[0][1]).toEqual({ outcome: "no_order", notes: "", linked_so_id: "" });
  expect(q("m-visits-msg").textContent).toContain("Kunjungan sudah selesai.");
  expect(q("m-visit-outcome-no_order").getAttribute("aria-pressed")).toBe("true");
});

test("hasil kunjungan yang tersimpan dengan kode lama tetap tampil dengan namanya", async () => {
  await buka(<VisitOutcomePill visit={{ outcome: "no_order_lama" }} />);
  expect(document.body.textContent).toBe("Tanpa pesanan");
});
