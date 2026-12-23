// PLG-T5 — konversi lead lewat dialog: nama toko + alamat + kota dikirim; 409 KEMUNGKINAN_KEMBAR meminta alasan ≥ 5 huruf.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LeadConvertDialog from "../LeadConvertDialog";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { post: (...a) => mockPost(...a), get: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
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

const LEAD = { id: "lead_1", name: "Dewi", company: "" };

test("PLG-T5: tombol Konversi mati sampai nama toko dan alamat terisi; body memuat nama, alamat, kota", async () => {
  const onDone = jest.fn();
  mockPost.mockResolvedValue({ data: { customer_id: "cus_9" } });
  await mount(<LeadConvertDialog lead={LEAD} onClose={() => {}} onDone={onDone} />);
  expect(q("lead-convert-confirm").disabled).toBe(true);
  await type(q("lead-convert-name"), "Toko Dewi");
  await type(q("lead-convert-address"), "Jl. Braga 1");
  await type(q("lead-convert-city"), "Bandung");
  expect(q("lead-convert-confirm").disabled).toBe(false);
  await click(q("lead-convert-confirm"));
  expect(mockPost).toHaveBeenCalledWith("/api/crm/leads/lead_1/convert",
    { name: "Toko Dewi", address: "Jl. Braga 1", city: "Bandung" });
  expect(onDone).toHaveBeenCalledWith("cus_9");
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
  await click(q("lead-convert-confirm"));
  expect(q("lead-convert-kembar").textContent).toMatch(/Toko Michi/);
  expect(q("lead-convert-confirm").disabled).toBe(true);
  await type(q("lead-convert-alasan"), "cabang lain");
  await click(q("lead-convert-confirm"));
  expect(mockPost).toHaveBeenLastCalledWith("/api/crm/leads/lead_1/convert",
    { name: "Toko Dewi", address: "Jl. Braga 1", city: "", alasan_kembar: "cabang lain" });
  expect(onDone).toHaveBeenCalledWith("cus_9");
});
