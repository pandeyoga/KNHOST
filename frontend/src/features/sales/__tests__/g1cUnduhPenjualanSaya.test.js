// G1-C — unduhan "Penjualan Saya" mengikuti tab, kelompok status, urutan, dan kata cari yang sedang dilihat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PenjualanSayaView from "../PenjualanSayaView";
import { setAccessContext } from "../../../config/roles";

const mockPost = jest.fn();
const mockIsi = (url) => (url.endsWith("/ringkasan")
  ? { urutan: ["semua", "keep"], kelompok: { semua: { label: "Semua", count: 3 }, keep: { label: "Keep", count: 2 } } }
  : { items: [{ id: "x1", number: "X-1", customer_name: "Toko A", status: "approved" }], total: 1, page: 1, page_size: 20 });
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (url) => Promise.resolve({ data: mockIsi(url) }), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../components/EntityScopeBanner", () => () => null);
jest.mock("../../../components/KNSelect", () => ({ options, onValueChange, "data-testid": id }) => (
  <>{options.map((o) => <button key={o.value} type="button" data-testid={`${id}-${o.value}`} onClick={() => onValueChange(o.value)} />)}</>));
jest.mock("../../documents/preview/DocLink", () => ({ number }) => <span>{number}</span>);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let root;
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
}
const pengguna = (perms) => ({ id: "u1", role: "sales", permissions: perms });
const SALES = { order: ["view"], sales_return: ["view"] };
afterEach(async () => { await act(async () => root?.unmount()); document.body.innerHTML = ""; });

test("G1-C: Excel mengikuti kelompok status, urutan, dan tab yang sedang dilihat (dulu semua pesanan)", async () => {
  setAccessContext(pengguna({ data_export: ["view", "export"], ...SALES }));
  mockPost.mockResolvedValue({ data: new Blob([]), headers: {} });
  URL.createObjectURL = () => "blob:x";
  URL.revokeObjectURL = () => {};
  HTMLAnchorElement.prototype.click = () => {};   // jsdom tidak bisa mengunduh
  await mount(<PenjualanSayaView currentUser={pengguna(SALES)} selectedEntity="ent_ksc" />);
  await act(async () => { q("ps-kelompok-keep").click(); });
  await flush();
  const unduh = async () => {
    await act(async () => { q("ps-pager-export-button").click(); });
    await act(async () => { q("ps-pager-export-xlsx").click(); });
    await flush();
    return mockPost.mock.calls[mockPost.mock.calls.length - 1];
  };
  let [url, body] = await unduh();
  expect(url).toBe("/api/export-center/quick");
  expect(body).toMatchObject({ dataset: "sales_orders", screen_filter: "penjualan_saya:keep", sort: [{ key: "created_at", dir: "desc" }] });
  await act(async () => { q("ps-tab-retur").click(); });
  await flush();
  [url, body] = await unduh();
  expect(body).toMatchObject({ dataset: "sales_returns", screen_filter: "penjualan_saya" });
});
