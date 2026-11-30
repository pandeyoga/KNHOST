// G4-A (Kartu Bagian 1, Tugas 3) — wadah kartu lebar penuh + bagian daftar bersama (`cardListParts.jsx`): saringan
// "Tampilkan: Semua | Terbuka" tersimpan per sesi, daftar berhalaman di server (10 per halaman), baris barang sebaris.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});

/* eslint-disable import/first */
import { PartyCardDrawer } from "../finance/cards/partyCards";
import { CardItemLines, CardListBar, CardListFoot, useCardList, useTampilKartu } from "../finance/cards/cardListParts";
import { PreviewLines } from "../documents/preview/previewParts";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
const tunggu = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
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
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pick(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function type(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush(3);
}
beforeEach(() => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve({ data: { items: [{ id: `r${cfg?.params?.page}` }], total: 35,
    page: cfg?.params?.page || 1, page_size: 10, has_more: (cfg?.params?.page || 1) < 4 } }));
  window.sessionStorage.clear();
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
  jest.restoreAllMocks();
});

function Daftar({ endpoint = "/customers/c1/card/orders", tampilKey = "pesanan", stateParam, params }) {
  const list = useCardList(endpoint, { tampilKey, stateParam, params });
  return (
    <div>
      <CardListBar testId="kartu-uji" label="pesanan" total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={tampilKey ? list.setTampil : null} />
      <ul>{list.items.map((r) => <li key={r.id} data-testid={`baris-${r.id}`}>{r.id}</li>)}</ul>
      <CardListFoot list={list} testId="kartu-uji" label="pesanan" />
    </div>
  );
}
const terakhir = () => mockGet.mock.calls[mockGet.mock.calls.length - 1];

test("PartyCardDrawer: DetailModal size full (max-w-[1400px])", async () => {
  await mount(<PartyCardDrawer onClose={() => {}} label="Kartu uji" testId="kartu-wadah"><p>isi</p></PartyCardDrawer>);
  const kartu = document.body.querySelector("[role='dialog']") || q("kartu-wadah");
  const html = document.body.innerHTML;
  expect(kartu).toBeTruthy();
  expect(html).toContain("max-w-[1400px]");
  expect(html).not.toContain("max-w-4xl");
});

test("useTampilKartu: bawaan Semua, tersimpan per kunci", async () => {
  const seen = {};
  function Uji({ k }) {
    const [v, set] = useTampilKartu(k);
    seen[k] = v;
    return <button type="button" className="link-button" data-testid={`set-${k}`} onClick={() => set("open")}>x</button>;
  }
  await mount(<><Uji k="a" /><Uji k="b" /></>);
  expect(seen).toEqual({ a: "all", b: "all" });
  await click(q("set-a"));
  expect(seen.a).toBe("open");
  expect(seen.b).toBe("all");
  expect(window.sessionStorage.getItem("kn_kartu_tampil:a")).toBe("open");
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  await mount(<Uji k="a" />);
  expect(seen.a).toBe("open");
});

test("sessionStorage melempar → bawaan Semua, tanpa galat", async () => {
  jest.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("diblokir"); });
  jest.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("diblokir"); });
  await mount(<Daftar />);
  expect(q("kartu-uji-tampil").value).toBe("all");
  await pick(q("kartu-uji-tampil"), "open");
  expect(q("kartu-uji-tampil").value).toBe("open");
  expect(terakhir()[1].params.state).toBe("open");
});

test("useCardList mengirim state, page, page_size=10, q", async () => {
  await mount(<Daftar params={{ entity_id: "ent_ksc" }} />);
  const [url, cfg] = terakhir();
  expect(url).toBe("/api/customers/c1/card/orders");
  expect(cfg.params).toEqual({ entity_id: "ent_ksc", state: "all", page: 1, page_size: 10 });
  await type(q("kartu-uji-search"), "SO-01");
  await tunggu(400);
  await flush();
  expect(terakhir()[1].params.q).toBe("SO-01");
  expect(q("kartu-uji-count").textContent).toBe("35 pesanan");
});

test("stateParam lain (jadwal tagihan): status=…; has_more tidak ada → dari total", async () => {
  mockGet.mockImplementation((url, cfg) => Promise.resolve({ data: { items: [{ id: "x" }], total: 25,
    page: cfg?.params?.page || 1, page_size: 10 } }));
  await mount(<Daftar endpoint="/customers/c1/billing-schedule" tampilKey="tagihan" stateParam="status" />);
  expect(terakhir()[1].params.status).toBe("all");
  expect(terakhir()[1].params.state).toBeUndefined();
  expect(q("kartu-uji-pager-next").disabled).toBe(false);
  await click(q("kartu-uji-pager-next"));
  await click(q("kartu-uji-pager-next"));
  expect(terakhir()[1].params.page).toBe(3);
  expect(q("kartu-uji-pager-next").disabled).toBe(true);   // 3 × 10 ≥ 25
});

test("ganti Tampilkan / cari di halaman 3 → kembali ke halaman 1", async () => {
  await mount(<Daftar />);
  await click(q("kartu-uji-pager-next"));
  await click(q("kartu-uji-pager-next"));
  expect(terakhir()[1].params.page).toBe(3);
  await pick(q("kartu-uji-tampil"), "open");
  expect(terakhir()[1].params).toMatchObject({ state: "open", page: 1 });
  await click(q("kartu-uji-pager-next"));
  await click(q("kartu-uji-pager-next"));
  expect(terakhir()[1].params.page).toBe(3);
  await type(q("kartu-uji-search"), "kain");
  await tunggu(400);
  await flush();
  expect(terakhir()[1].params).toMatchObject({ q: "kain", page: 1 });
});

test("CardItemLines: more 5 → '+5 barang lagi' memanggil onMore; huruf 12", async () => {
  const onMore = jest.fn();
  await mount(<CardItemLines testId="barang-uji" columns={[{ key: "product_name", label: "Barang" }]}
    rows={[{ product_name: "Kain A" }]} more={5} onMore={onMore} />);
  expect(q("barang-uji").querySelector("table").className).toContain("text-fs-12");
  const more = q("barang-uji-more");
  expect(more.textContent).toBe("+5 barang lagi");
  await click(more);
  expect(onMore).toHaveBeenCalledTimes(1);
});

test("PreviewLines tanpa dense tetap text-fs-13", async () => {
  await mount(<PreviewLines testId="pl" columns={[{ key: "a", label: "A" }]} rows={[{ a: 1 }]} />);
  expect(q("pl").querySelector("table").className).toContain("text-fs-13");
});
