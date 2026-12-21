// KODE (22 Des, Task 3) — Profil PT: isian Kode produk (2 huruf, mis. KF) = segmen PT di kode produk; terkunci sesudah
// dipakai satu kode artikel (isian non-aktif + alasan dari server `kode_produk_kunci`; kode terkunci tidak dikirim).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import EntityDetailDrawer from "../EntityDetailDrawer";

const mockGet = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: (...a) => mockPatch(...a), put: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value ?? ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
    {(p.options || []).map((o) => <option key={String(o.value)} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../../components/LocationFields", () => ({ __esModule: true, default: () => null, locationSummary: () => "" }));
jest.mock("../../../../components/KNDatePicker", () => ({ __esModule: true, default: () => null, formatDateId: (v) => String(v || "") }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ALASAN = "Kode produk PT “KF” sudah dipakai kode artikel KF-WV26000001-L-ABC, jadi tidak bisa diubah lagi. "
  + "Kode produk tidak berubah sesudah dibuat.";
const ENT = (over = {}) => ({ id: "ent_kanda", legal_name: "PT Kanda Fabric", short_name: "Kanda", type: "PT", status: "active",
  doc_prefix: "KND", kode_produk: "KF", prefix_lock: { locked: false }, tax_status_history: [],
  kode_produk_kunci: { terkunci: false, contoh: "", alasan: "" }, ...over });

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => {}); };
let akar = [];
async function pasang(ent) {
  mockGet.mockImplementation((url) => {
    if (url === "/api/entities/ent_kanda") return Promise.resolve({ data: ent });
    if (url.endsWith("/readiness")) return Promise.resolve({ data: { items: [], percent: 0 } });
    return Promise.resolve({ data: [] });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(<EntityDetailDrawer entityId="ent_kanda" canManage onClose={() => {}} />); });
  await tunggu();
}
const ketik = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};

beforeEach(() => { mockPatch.mockImplementation(() => Promise.resolve({ data: {} })); });
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPatch.mockReset();
});

test("kode produk PT terkunci: isian non-aktif + alasan; simpan lain tidak mengirim kode_produk", async () => {
  await pasang(ENT({ kode_produk_kunci: { terkunci: true, contoh: "KF-WV26000001-L-ABC", alasan: ALASAN } }));
  const isian = q("entity-detail-kode_produk-input");
  expect(isian.value).toBe("KF");
  expect(isian.disabled).toBe(true);
  expect(q("entity-detail-kode_produk-locked").textContent).toBe(ALASAN);
  await ketik("entity-detail-phone-input", "081234567890");
  await act(async () => { q("entity-detail-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledWith("/api/entities/ent_kanda", { data: { phone: "081234567890" } });
});

test("kode produk PT belum dipakai: bisa diubah (2 huruf); 3 huruf ditolak di layar", async () => {
  await pasang(ENT({ kode_produk: "" }));
  expect(q("entity-detail-kode_produk-input").disabled).toBe(false);
  expect(q("entity-detail-kode_produk-hint").textContent).toContain("Belum diisi");
  await ketik("entity-detail-kode_produk-input", "KFX");
  await act(async () => { q("entity-detail-save").click(); });
  await tunggu();
  expect(mockPatch).not.toHaveBeenCalled();
  expect(q("entity-detail-error").textContent).toContain("tepat 2 huruf");
  await ketik("entity-detail-kode_produk-input", "kf");
  await act(async () => { q("entity-detail-save").click(); });
  await tunggu();
  expect(mockPatch).toHaveBeenCalledWith("/api/entities/ent_kanda", { data: { kode_produk: "KF" } });
});
