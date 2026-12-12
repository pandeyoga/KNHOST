// PLG-T4 — dialog "mungkin kembar" (409 KEMUNGKINAN_KEMBAR) + body POST/PATCH form pelanggan:
// * dialog menampilkan toko yang mirip ("Terdaftar di {PT}, dipegang {sales}") dan menuntut alasan ≥ 5 huruf;
// * simpan ulang mengirim `alasan_kembar`; KEMBAR_DITOLAK tampil sebagai galat biasa (tanpa dialog);
// * POST tanpa `type`; sales pembuat tidak mengirim tim ber-PIC orang lain;
// * PATCH hanya isian `CustomerPatch` yang berubah (tanpa lokasi/kota, HP/tim yang tidak disentuh tidak dikirim).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerDuplicateDialog, { bacaKembar } from "../CustomerDuplicateDialog";
import CustomerFormModal from "../CustomerFormModal";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: jest.fn(), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../components/LocationFields", () => ({
  __esModule: true, default: () => <div data-testid="stub-location" />, locationIncomplete: () => "",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const flush = async (n = 4) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push({ root, host });
  await act(async () => { root.render(el); });
  await flush();
}
async function type(el, value) {
  const proto = { SELECT: HTMLSelectElement, TEXTAREA: HTMLTextAreaElement }[el.tagName] || HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
}
async function click(el) { await act(async () => { el.click(); }); await flush(); }
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = [];
  [mockGet, mockPost, mockPatch].forEach((m) => m.mockReset());
});

const KEMBAR = [{ id: "cus_a", code: "CUST-0007", name: "Toko Michi", city: "Kota Bandung", entity_id: "ent_ksc",
  entity_name: "Sukacita Textile", assigned_sales_name: "Ayu", sebab: ["hp"] }];
const PESAN = "Mungkin toko ini sudah terdaftar. Periksa daftar di bawah; bila memang toko berbeda, tulis alasannya lalu "
  + "simpan lagi.";
const galat = (code, extra = {}) => Object.assign(new Error("409"), {
  response: { status: 409, data: { detail: { code, message: code === "KEMBAR_DITOLAK"
    ? "HP atau NPWP ini sudah dipakai pelanggan lain, dan pengaturan menolak pelanggan kembar." : PESAN, ...extra } } },
});

test("PLG-T4: dialog menampilkan toko mirip + alasan ≥ 5 huruf sebelum simpan", async () => {
  const onConfirm = jest.fn();
  await mount(<CustomerDuplicateDialog open message={PESAN} kembar={KEMBAR} onCancel={() => {}} onConfirm={onConfirm} />);
  expect(teks(q("customer-duplicate-message"))).toBe(PESAN);
  expect(teks(q("customer-duplicate-row-cus_a"))).toMatch(/Toko Michi/);
  expect(teks(q("customer-duplicate-row-cus_a"))).toMatch(/Kota Bandung/);
  expect(teks(q("customer-duplicate-owner-cus_a"))).toBe("Terdaftar di Sukacita Textile, dipegang Ayu");
  expect(q("customer-duplicate-submit").disabled).toBe(true);
  await type(q("customer-duplicate-reason"), "ok 1234");          // 2 huruf
  expect(q("customer-duplicate-submit").disabled).toBe(true);
  await type(q("customer-duplicate-reason"), "  cabang lain  ");
  expect(q("customer-duplicate-submit").disabled).toBe(false);
  await click(q("customer-duplicate-submit"));
  expect(onConfirm).toHaveBeenCalledWith("cabang lain");
});

test("PLG-T4: bacaKembar hanya untuk 409 KEMUNGKINAN_KEMBAR", () => {
  expect(bacaKembar(galat("KEMUNGKINAN_KEMBAR", { kembar: KEMBAR }))).toEqual({ message: PESAN, kembar: KEMBAR });
  expect(bacaKembar(galat("KEMBAR_DITOLAK", { kembar: KEMBAR }))).toBeNull();
  expect(bacaKembar(new Error("jaringan"))).toBeNull();
});

const MGR = { id: "u_mgr", name: "Mira", role: "manager", permissions: { customer: ["view", "create", "update"] } };
const SLS = { id: "u_sls", name: "Ayu", role: "sales", permissions: { customer: ["view", "create", "update"] } };
const baru = (user, onSaved = jest.fn()) => <CustomerFormModal open editTarget={null} currentUser={user}
  salesUsers={[{ id: "u_sls", name: "Ayu" }, { id: "u_sls2", name: "Budi" }]} selectedEntity="ent_ksc"
  onClose={() => {}} onSaved={onSaved} />;
async function isiBaru() {
  await type(q("customer-name"), "Toko Michi");
  await type(q("customer-pic"), "Christine");
  await type(q("customer-phone"), "081234567890");
  await type(q("customer-address"), "Jl. Braga 1");
}

test("PLG-T4 (form baru): 409 KEMUNGKINAN_KEMBAR → dialog → simpan ulang dengan alasan_kembar; tanpa `type`", async () => {
  mockPost.mockRejectedValueOnce(galat("KEMUNGKINAN_KEMBAR", { kembar: KEMBAR }))
    .mockResolvedValueOnce({ data: { id: "cust_baru", name: "Toko Michi" } });
  const onSaved = jest.fn();
  await mount(baru(MGR, onSaved));
  await isiBaru();
  await type(q("customer-assigned-sales"), "u_sls");
  await click(q("customer-form-submit"));
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/customers");
  expect(body).not.toHaveProperty("type");
  expect(body).not.toHaveProperty("alasan_kembar");
  expect(body.assigned_sales_id).toBe("u_sls");
  expect(q("customer-duplicate-dialog")).not.toBeNull();
  expect(q("customer-form-modal-error")).toBeNull();               // bukan galat biasa
  await type(q("customer-duplicate-reason"), "cabang lain, beda pemilik");
  await click(q("customer-duplicate-submit"));
  expect(mockPost).toHaveBeenCalledTimes(2);
  expect(mockPost.mock.calls[1][1].alasan_kembar).toBe("cabang lain, beda pemilik");
  expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: "cust_baru" }), false);
  expect(q("customer-duplicate-dialog")).toBeNull();
});

test("PLG-T4 (form baru): KEMBAR_DITOLAK tampil sebagai galat biasa (tanpa dialog)", async () => {
  mockPost.mockRejectedValueOnce(galat("KEMBAR_DITOLAK", { kembar: KEMBAR }));
  await mount(baru(SLS));
  await isiBaru();
  await click(q("customer-form-submit"));
  expect(q("customer-duplicate-dialog")).toBeNull();
  expect(teks(q("customer-form-modal-error"))).toBe(
    "HP atau NPWP ini sudah dipakai pelanggan lain, dan pengaturan menolak pelanggan kembar.");
  const body = mockPost.mock.calls[0][1];
  expect(body.assigned_sales_id).toBe("u_sls");                     // sales pembuat = pemegang
  expect(body.sales_team.every((m) => m.role !== "pic" || m.sales_id === "u_sls")).toBe(true);
});

const LAMA = {
  id: "cus_lama", name: "Toko Lama", segment: "Retailer", pic_name: "Rina", phone: "081211112222", status: "active",
  assigned_sales_id: "u_sls", entity_id: "ent_ksc", city: "Kota Bandung", province_code: "32", city_code: "3273",
  postal_code: "40111", tags: ["lama"],
  sales_team: [{ sales_id: "u_sls", name: "Ayu", role: "pic", split_pct: 100 }],
  addresses: [{ id: "a1", address: "Jl. Uji No. 1", is_primary: true, city: "Kota Bandung", province_code: "32",
    city_code: "3273", postal_code: "40111" }],
};

test("PLG-T4 (form ubah): PATCH hanya isian CustomerPatch yang berubah; 409 kembar → dialog → PATCH ulang", async () => {
  mockPatch.mockRejectedValueOnce(galat("KEMUNGKINAN_KEMBAR", { kembar: KEMBAR }))
    .mockResolvedValueOnce({ data: { ...LAMA, tags: ["lama", "vip"] } });
  const onSaved = jest.fn();
  await mount(<CustomerFormModal open editTarget={LAMA} currentUser={MGR} salesUsers={[{ id: "u_sls", name: "Ayu" }]}
    selectedEntity="ent_ksc" onClose={() => {}} onSaved={onSaved} />);
  await type(q("customer-tags"), "lama, vip");
  await click(q("customer-form-submit"));
  expect(mockPatch).toHaveBeenCalledTimes(1);
  const [url, body] = mockPatch.mock.calls[0];
  expect(url).toBe("/api/customers/cus_lama");
  // Hanya tag yang berubah: HP 08… lama, segmen lama, tim, kota & lokasi TIDAK dikirim (server menolak kunci alamat).
  expect(body.data).toEqual({ tags: ["lama", "vip"] });
  expect(q("customer-duplicate-dialog")).not.toBeNull();
  await type(q("customer-duplicate-reason"), "pemilik sama, dua toko");
  await click(q("customer-duplicate-submit"));
  expect(mockPatch.mock.calls[1][1].data).toEqual({ tags: ["lama", "vip"], alasan_kembar: "pemilik sama, dua toko" });
  expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: "cus_lama" }), true);
});
