// PLG-T5 — konversi lead lewat dialog; 409 KEMUNGKINAN_KEMBAR meminta alasan ≥ 5 huruf.
// G1-C (keputusan S2: cukup sampai kota) — yang wajib: nama toko, PIC, HP, kota (dipilih dari daftar resmi). Alamat jalan
// boleh menyusul, jadi uji lama "tombol mati sampai alamat terisi" diganti "mati sampai kota dipilih".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LeadConvertDialog from "../LeadConvertDialog";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { post: (...a) => mockPost(...a), get: (url) => Promise.resolve({ data: mockWilayah(url) }), defaults: { headers: { common: {} } } },
  API: "/api",
}));
const mockWilayah = (url) => (url.endsWith("/provinces") ? [{ code: "32", name: "Jawa Barat" }]
  : url.includes("/regencies") ? [{ code: "32.73", name: "Kota Bandung" }] : []);
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} disabled={p.disabled} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(p.options || []).filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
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
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}
async function click(el) { await act(async () => { el.click(); }); await flush(); }
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = [];
  mockPost.mockReset();
});

async function pilih(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function pilihKota() {
  await pilih(q("lead-convert-loc-province"), "32");
  await pilih(q("lead-convert-loc-city"), "32.73");
}
const LOKASI = { province: "Jawa Barat", province_code: "32", city: "Kota Bandung", city_code: "32.73" };
const LEAD = { id: "lead_1", name: "Dewi", company: "", phone: "0811" };

test("PLG-T5/G1-C: tombol mati sampai nama toko dan kota terisi; PIC & HP terisi dari prospek dan bisa diubah", async () => {
  const onDone = jest.fn();
  mockPost.mockResolvedValue({ data: { customer_id: "cus_9" } });
  await mount(<LeadConvertDialog lead={LEAD} onClose={() => {}} onDone={onDone} />);
  expect(q("lead-convert-confirm").disabled).toBe(true);
  expect([q("lead-convert-pic").value, q("lead-convert-phone").value]).toEqual(["Dewi", "0811"]);
  await type(q("lead-convert-name"), "Toko Dewi");
  expect(q("lead-convert-confirm").disabled).toBe(true);
  await pilihKota();
  expect(q("lead-convert-confirm").disabled).toBe(false);          // alamat jalan boleh kosong
  await type(q("lead-convert-phone"), "");
  expect(q("lead-convert-confirm").disabled).toBe(true);           // HP wajib
  await type(q("lead-convert-phone"), "0812");
  await type(q("lead-convert-pic"), "Bu Dewi");
  await click(q("lead-convert-confirm"));
  expect(mockPost).toHaveBeenCalledWith("/api/crm/leads/lead_1/convert",
    { name: "Toko Dewi", pic_name: "Bu Dewi", phone: "0812", address: "", ...LOKASI });
  expect(onDone).toHaveBeenCalledWith("cus_9", "Toko Dewi");
});

test("PLG-T5: 409 KEMUNGKINAN_KEMBAR menampilkan toko mirip dan kirim ulang dengan alasan_kembar", async () => {
  mockPost
    .mockRejectedValueOnce(Object.assign(new Error("409"), { response: { status: 409, data: { detail: {
      code: "KEMUNGKINAN_KEMBAR", message: "Mungkin toko ini sudah terdaftar.",
      kembar: [{ id: "cus_a", code: "CUST-0007", name: "Toko Michi", city: "Bandung", entity_name: "KSC",
        assigned_sales_name: "Ayu", sebab: ["hp"] }] } } } }))
    .mockResolvedValueOnce({ data: { customer_id: "cus_9" } });
  const onDone = jest.fn();
  await mount(<LeadConvertDialog lead={{ ...LEAD, company: "Toko Dewi" }} onClose={() => {}} onDone={onDone} />);
  await type(q("lead-convert-address"), "Jl. Braga 1");
  await pilihKota();
  await click(q("lead-convert-confirm"));
  expect(q("lead-convert-kembar").textContent).toMatch(/Toko Michi/);
  expect(q("lead-convert-confirm").disabled).toBe(true);
  await type(q("lead-convert-alasan"), "cabang lain");
  await click(q("lead-convert-confirm"));
  expect(mockPost).toHaveBeenLastCalledWith("/api/crm/leads/lead_1/convert",
    { name: "Toko Dewi", pic_name: "Dewi", phone: "0811", address: "Jl. Braga 1", ...LOKASI, alasan_kembar: "cabang lain" });
  expect(onDone).toHaveBeenCalledWith("cus_9", "Toko Dewi");
});
