// FIX-2 (audit 9 Nov 2026 — B1 UI-06/UI-40, B3a §10, B4 ADS) — komponen bersama "dua angka" stok + rincian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockFigures, { figureState, figuresForGroup, stateOf, sumFigures } from "../StockFigures";

const isi = (rolls, qty) => ({ rolls, qty });
const DETAIL = {
  product_id: "p1", sku: "KNKNT-01", product_name: "LYFLEX NAVY", unit: "kg",
  local: { rolls: 4, qty: 100.5, state: "ada" }, global: { rolls: 30, qty: 900, state: "ada" },
  kartu: { tersedia: isi(4, 100.5), dipesan: isi(1, 24.5), keep: isi(0, 0), disisihkan: isi(0, 0), di_jalan: isi(10, 250.65), ke_transit: isi(0, 0), akan_datang: isi(null, 1500) },
  sisa: {}, di_gudang: isi(5, 125), siap: { ...isi(null, 1851.15), hari: 14, tersedia: isi(4, 100.5), di_jalan: isi(10, 250.65), akan_datang: isi(null, 1500), menunggu: isi(0, 0) },
  gudang: [{ warehouse_id: "w1", name: "Soreang · Gudang Kanda", kota: "bandung", nama_kota: "Bandung", tersedia: isi(4, 100.5), di_gudang: isi(5, 125) }],
  by_entity: [{ entity_id: "ent_kanda", entity_name: "Kanda Fabric", own: true, visible: true, available_qty: 100.5, available_rolls: 4 },
    { entity_id: "", entity_name: "PT lain", own: false, visible: false, available_qty: 799.5, available_rolls: 26 }],
  akan_datang: [{ source: "po", number: "KANDA/PO-00001", doc_id: "po1", qty: 1500, rolls: null, eta: "2026-11-05" }],
};

jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: jest.fn(), put: jest.fn() },
  API: "/api",
}));
jest.mock("@/utils/escapeLayers", () => ({ useEscapeClose: () => {} }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// CRA `resetMocks: true` mengosongkan implementasi jest.fn sebelum tiap uji → pasang ulang di sini.
beforeEach(() => {
  const api = require("../../services/apiClient").default;
  api.get.mockImplementation(() => Promise.resolve({ data: DETAIL }));
  api.put.mockImplementation(() => Promise.resolve({ data: {} }));
});

let host; let root;
async function mount(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
}
const diam = () => act(async () => { await new Promise((r) => setTimeout(r, 50)); });
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); if (host) host.remove(); root = null; host = null; });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);

describe("aturan angka", () => {
  test("stateOf: 0 = habis, < ambang server = rendah, selebihnya ada", () => {
    expect(stateOf(0)).toBe("habis");
    expect(stateOf(40, 100)).toBe("rendah");
    expect(stateOf(100, 100)).toBe("ada");
    expect(stateOf(41, 40)).toBe("ada");          // ambang mengikuti kiriman server, bukan ≤ 40 yang diketik di FE
  });

  test("sumFigures: varian satu keluarga + kembar tergabung dijumlah (roll & panjang), status pakai ambang server", () => {
    const fig = (l, g, lr = 1, gr = 2) => ({ unit: "yard", low_stock_qty: 100, local: { qty: l, rolls: lr }, global: { qty: g, rolls: gr } });
    const s = sumFigures([{ stock_figures: fig(10, 50) },
      { merged_members: [{ stock_figures: fig(20.25, 30) }, { stock_figures: fig(0, 25.5, 0, 1) }] }]);
    expect(s.unit).toBe("yard");
    expect(s.local).toEqual({ qty: 30.25, rolls: 2, state: "rendah" });
    expect(s.global).toEqual({ qty: 105.5, rolls: 5, state: "ada" });
    expect(sumFigures([{ id: "x" }])).toBeNull();
  });

  test("figuresForGroup: stok lokasi jualan menggantikan LOKAL; tombol jual mati hanya bila GLOBAL habis", () => {
    const group = { base: { base_unit: "kg" }, variants: [
      { id: "a", stock_figures: { unit: "kg", low_stock_qty: 100, local: { qty: 500, rolls: 20, state: "ada" }, global: { qty: 900, rolls: 30, state: "ada" } } }] };
    const atSite = figuresForGroup(group, { siteStock: { a: { own_qty: 0, rolls: 0 } }, siteName: "Soreang", entityName: "Kanda" });
    expect(atSite.local).toEqual({ qty: 0, rolls: 0, state: "habis" });
    expect(atSite.localLabel).toBe("Soreang · Kanda");
    expect(atSite.badge.key).toBe("lokal_habis");                       // bukan "Habis": PT/lokasi lain masih punya
    const none = figuresForGroup({ base: {}, variants: [{ id: "a", stock_figures: { unit: "kg", local: { qty: 0, rolls: 0 }, global: { qty: 0, rolls: 0 } } }] });
    expect(none.badge.key).toBe("habis");
  });

  test("figureState: chip Habis desktop & HP membaca angka server yang sama", () => {
    const row = { stock_figures: { local: { state: "habis" }, global: { state: "ada" } } };
    expect(figureState(row, "local")).toBe("habis");
    expect(figureState(row, "global")).toBe("ada");
    expect(figureState({}, "local", 0)).toBe("habis");                  // server lama: cadangan dari angka baris
  });
});

describe("StockFigures", () => {
  test("dua angka: LOKAL lalu GLOBAL, roll dulu lalu panjang + satuan; tanpa produk = tidak bisa diklik", async () => {
    await mount(<StockFigures testId="sf" unit="kg" local={{ qty: 100.5, rolls: 4, state: "ada" }} global={{ qty: 900, rolls: 30 }}
      localLabel="Soreang · Kanda Fabric" />);
    expect(q("sf").tagName).toBe("DIV");
    expect(q("sf-local").textContent).toMatch(/Soreang · Kanda Fabric.*4 roll · 100,5 kg/);
    expect(q("sf-global").textContent).toMatch(/Total grup \(semua PT\).*30 roll · 900 kg/);
  });

  test("HP (size lg): target sentuh ≥ 48 px & huruf ≥ 14 px; ketuk → jendela barang (kartu, siap dijanjikan, akan datang, per gudang)", async () => {
    await mount(<StockFigures testId="sf" size="lg" unit="kg" local={DETAIL.local} global={DETAIL.global} productIds={["p1"]} />);
    const btn = q("sf");
    expect(btn.tagName).toBe("BUTTON");
    expect(btn.className).toMatch(/min-h-\[48px\]/);
    expect(btn.innerHTML).toMatch(/text-fs-16/);
    await act(async () => { btn.click(); });
    await diam();
    const api = require("../../services/apiClient").default;
    expect(api.get).toHaveBeenCalledWith("/api/stock/figures/p1", { params: { sales: 0 } });
    // STOK-1 — rinciannya jendela barang yang sama dengan layar Stok
    const isiTeks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ");
    expect(isiTeks("sf-detail-kartu")).toMatch(/Tersedia4 roll100,5 kg.*Dipesan1 roll24,5 kg.*Di jalan10 roll250,65 kg/);
    expect(isiTeks("sf-detail-siap-jumlah")).toBe("1.851,15 kg");
    expect(isiTeks("sf-detail-datang")).toMatch(/KANDA\/PO-00001.*1\.500 kg/);
    expect(isiTeks("sf-detail-gudang")).toMatch(/Soreang · Gudang Kanda/);
  });

  test("rincian memakai kota jualan bila diberikan & bisa berganti varian", async () => {
    const api = require("../../services/apiClient").default;
    api.get.mockClear();
    const diminta = () => api.get.mock.calls.filter(([u]) => u.includes("/stock/figures/"));
    await mount(<StockFigures testId="sf" unit="kg" local={DETAIL.local} global={DETAIL.global} productIds={["p1", "p2"]}
      productLabels={{ p1: "NAVY", p2: "HITAM" }} city="bandung" />);
    await act(async () => { q("sf").click(); });
    await diam();
    expect(diminta().pop()).toEqual(["/api/stock/figures/p1", { params: { sales: 0, city: "bandung" } }]);
    const chips = q("sf-detail-pilihan").querySelectorAll("button");
    expect(chips.length).toBe(2);
    await act(async () => { chips[1].click(); });
    await diam();
    expect(diminta().pop()).toEqual(["/api/stock/figures/p2", { params: { sales: 0, city: "bandung" } }]);
  });
});
