/** PP-12 — bukti tagihan kampanye gagal terunggah: tagihannya sudah tersimpan, jadi menekan lagi hanya mengunggah sisanya. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import { BillForm } from "../marketing/CampaignBillsSection";

const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => {
  const api = { get: () => Promise.resolve({ data: [{ id: "v1", name: "Vendor Iklan" }] }), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } };
  return { __esModule: true, API: "/api", default: api };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const flush = async () => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };

test("dua berkas, yang kedua gagal → tekan lagi: satu tagihan, berkas kedua saja yang diulang", async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const selesai = jest.fn();
  await act(async () => { root.render(<BillForm campaign={{ id: "c1" }} onClose={() => {}} onDone={selesai} />); });
  await flush();
  const berkas = ["satu.png", "dua.png"].map((n) => new File(["x"], n, { type: "image/png" }));
  Object.defineProperty(q("mkt-bill-bukti"), "files", { configurable: true, value: berkas });
  await act(async () => { q("mkt-bill-bukti").dispatchEvent(new Event("change", { bubbles: true })); });
  let unggah = 0;
  mockPost.mockImplementation((url) => {
    if (!url.endsWith("/attachments")) return Promise.resolve({ data: { id: "vb1" } });
    unggah += 1;
    return unggah === 2 ? Promise.reject({ response: { status: 400, data: { detail: "Berkas terlalu besar." } } }) : Promise.resolve({ data: {} });
  });
  await act(async () => { q("mkt-bill-submit").click(); });
  await flush();
  expect(selesai).not.toHaveBeenCalled();
  expect(q("mkt-bill-submit").textContent).toMatch(/Unggah buktinya lagi/);
  await act(async () => { q("mkt-bill-submit").click(); });
  await flush();
  const nama = (c) => c[1].get("file").name;
  expect(mockPost.mock.calls.filter((c) => c[0].endsWith("/vendor-bills"))).toHaveLength(1);
  expect(mockPost.mock.calls.filter((c) => c[0] === "/api/vendor-bills/vb1/attachments").map(nama)).toEqual(["satu.png", "dua.png", "dua.png"]);
  expect(selesai).toHaveBeenCalledTimes(1);
  await act(async () => { root.unmount(); });
});
