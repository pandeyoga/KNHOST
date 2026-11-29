// G2-E (MK-3, O11-4) — Alat data master › "Data rantai artikel": daftar yang perlu dilengkapi MD. Jenis dipilih lewat
// dropdown (jumlah per jenis dari server), baris membuka rincian artikel, alat hanya untuk pemegang ubah/ekspor produk.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ChainGapsPanel from "../ChainGapsPanel";
import { availableTools } from "../MasterDataTools";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} onChange={(e) => p.onValueChange(e.target.value)}>
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const KINDS = [{ kind: "tanpa_tahap", label: "Produk tanpa tahap", count: 1 },
               { kind: "tanpa_kain_dasar", label: "Artikel makloon tanpa kain dasar", count: 1 },
               { kind: "tanpa_rute", label: "Artikel makloon tanpa rute", count: 0 },
               { kind: "rute_tidak_sesuai", label: "Rute tidak sesuai kain dasar", count: 1 }];
const DATA = {
  tanpa_tahap: [{ product_id: "p0", sku: "KN-LAMA", name: "Kain lama", template_id: "", template_name: "" }],
  tanpa_kain_dasar: [{ template_id: "tj", name: "Jadi Lurik Merah", sku_prefix: "KNJLM", stage: "finished",
                       alasan: "rute makloon" }],
  rute_tidak_sesuai: [{ route_id: "rte1", route_name: "Celup", template_id: "tj", name: "Jadi Lurik Merah",
                        is_primary: true, messages: ["Langkah 1: bahan masuk GP bukan kain dasar …"] }],
};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => { jest.runOnlyPendingTimers(); }); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}

beforeEach(() => {
  jest.useFakeTimers();
  mockGet.mockImplementation((url, cfg) => {
    const kind = cfg?.params?.kind || "tanpa_tahap";
    const items = DATA[kind] || [];
    return Promise.resolve({ data: { kinds: KINDS, kind, label: kind, total: items.length, items, mode: "off" } });
  });
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
  jest.useRealTimers();
});

test("jenis bawaan produk tanpa tahap; jumlah per jenis di dropdown; mode PT disebut", async () => {
  await mount(<ChainGapsPanel onOpenFamily={() => {}} />);
  expect(mockGet.mock.calls[0][0]).toBe("/api/product-routes/chain-gaps");
  expect(q("chain-gap-row-p0").textContent).toContain("KN-LAMA");
  expect(q("chain-gaps-kind").textContent).toContain("Rute tidak sesuai kain dasar (1)");
  expect(q("chain-gaps-count").textContent).toContain("belum diperiksa");
  expect(q("chain-gap-open-p0")).toBeNull();          // produk tanpa induk: tidak ada artikel untuk dibuka
});

test("ganti jenis → daftar rute tidak sesuai; Buka artikel membuka tab Rute", async () => {
  const onOpen = jest.fn();
  await mount(<ChainGapsPanel onOpenFamily={onOpen} />);
  await act(async () => {
    const sel = q("chain-gaps-kind");
    sel.value = "rute_tidak_sesuai";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
  const row = q("chain-gap-row-rte1");
  expect(row.textContent).toContain("Rute: Celup (utama)");
  expect(row.textContent).toContain("bukan kain dasar");
  await act(async () => { q("chain-gap-open-rte1").click(); });
  expect(onOpen).toHaveBeenCalledWith("tj", "routes");
});

test("alat hanya untuk pemegang ubah atau ekspor produk", () => {
  const ada = (acc) => availableTools(acc).some((t) => t.key === "chain");
  expect(ada({ canUpdate: true, canExport: false })).toBe(true);
  expect(ada({ canUpdate: false, canExport: true })).toBe(true);
  expect(ada({ canUpdate: false, canExport: false })).toBe(false);
});
