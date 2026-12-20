// ADAPTASI P2 — Laporan Mutasi (tab "Mutasi" Operasi Gudang › Stok): periode dikirim sebagai `dari`/`sampai`, ringkasan +
// rincian dari server, peringatan selisih buku = pita, "Muat berikutnya" memakai `skip`, baris ringkasan → kartu stok.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MovementReport, { awalBulanWib } from "../MovementReport";
import { invalidateMovementTypes } from "../useMovementTypes";
import { todayWib } from "../../../../utils/formatters";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
// Pemilih tiruan = isian teks (nilai opsi diketik) — cukup untuk menguji parameter yang dikirim.
jest.mock("../../../../components/KNSelect", () => ({ value, onValueChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)} />
));
jest.mock("../../../../components/KNDatePicker", () => ({ value, onChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value || ""} onChange={(e) => onChange(e.target.value)} />
));
jest.mock("../../../../components/ExportMenu", () => () => null);

const KATALOG = { types: [
  { code: "manual_receipt", label: "Barang Masuk Manual", arah: "masuk", fisik: true },
  { code: "putaway", label: "Penempatan Rak", arah: "pindah", fisik: true },
  { code: "outbound_ship", label: "Pengiriman Keluar", arah: "keluar", fisik: true },
], status_fisik: ["available"] };
const RINGKASAN = {
  periode: { dari: "2026-12-01", sampai: "2026-12-21" }, per: "produk", cakupan: "PT Kain Suka Cita",
  rows: [{ product_id: "p1", sku: "K-1", product_name: "Katun", unit: "yard", saldo_awal: 100, masuk: 0, keluar: 30,
    pindah: 0, saldo_akhir: 70, roll_awal: 2, roll_akhir: 1, dalam_perjalanan: 30, selisih_buku: 5 }],
  peringatan: [{ kode: "SELISIH_BUKU", teks: "Buku mutasi tidak lengkap untuk K-1: selisih 5 yard", product_id: "p1",
    nilai: 5 }],
};
const baris = (id, x = {}) => ({ id, timestamp: "2026-12-10T03:00:00+00:00", tanggal: "2026-12-10",
  movement_type: "manual_receipt", label: "Barang Masuk Manual", arah: "masuk", fisik: true, dokumen: "BMM-2612-0001",
  dokumen_link: null, roll_id: `r_${id}`, roll_no: `R-${id}`, lot: "LOT 7", quantity: 10, efek_saldo: 10, unit: "yard",
  qty_rolls: 1, dari: "", ke: "", pelaku: "Gita", product_id: "p1", sku: "K-1", warehouse_name: "Gudang A", ...x });
const KARTU = { periode: { dari: "2026-12-01", sampai: "2026-12-21" }, saldo_awal: 100, saldo_akhir: 70, unit: "yard",
  selisih_buku: 0, dalam_perjalanan: 0, peringatan: [],
  rows: [baris("k1", { movement_type: "outbound_ship", label: "Pengiriman Keluar", arah: "keluar", quantity: -30,
    efek_saldo: -30, saldo_berjalan: 70 })] };

function pasangRute() {
  mockGet.mockImplementation((url, config = {}) => {
    const p = config.params || {};
    if (url === "/api/inventory/movement-types") return Promise.resolve({ data: KATALOG });
    if (url === "/api/inventory/movement-report/summary") {
      if (p.format === "xlsx") return Promise.resolve({ data: new Blob(["x"]), headers: {} });
      return Promise.resolve({ data: RINGKASAN });
    }
    if (url === "/api/inventory/movement-report/rows") {
      const rows = Number(p.skip) >= 2
        ? [baris("m3")]
        : [baris("m1", { movement_type: "putaway", label: "Penempatan Rak", arah: "pindah", quantity: 0, efek_saldo: 0,
          dari: "A", ke: "B", dokumen: "" }), baris("m2")];
      return Promise.resolve({ data: { total: 3, skip: Number(p.skip) || 0, limit: p.limit, rows } });
    }
    if (url === "/api/inventory/stock-card") return Promise.resolve({ data: KARTU });
    return Promise.resolve({ data: [] });
  });
}
const panggilan = (url) => mockGet.mock.calls.filter(([u]) => u === url);
const params = (url) => panggilan(url).map(([, c]) => (c && c.params) || {});

let mounted = [];
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  mounted.push({ host, root });
  return host;
}
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
async function ketik(el, nilai) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
  await act(async () => { el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush();
}

beforeEach(() => { mockGet.mockReset(); invalidateMovementTypes(); pasangRute(); });
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("filter periode dikirim sebagai dari/sampai (bawaan bulan berjalan WIB)", async () => {
  const host = await mount(<MovementReport warehouseId="wh1" />);
  const awal = params("/api/inventory/movement-report/summary");
  expect(awal).toHaveLength(1);
  expect(awal[0]).toMatchObject({ dari: awalBulanWib(), sampai: todayWib(), per: "produk", warehouse_id: "wh1" });
  expect(params("/api/inventory/movement-report/rows")[0]).toMatchObject({ dari: awalBulanWib(), skip: 0, limit: 50 });
  await ketik(q(host, "mutasi-dari"), "2026-12-05");
  await ketik(q(host, "mutasi-sampai"), "2026-12-20");
  const akhir = params("/api/inventory/movement-report/summary").pop();
  expect(akhir).toMatchObject({ dari: "2026-12-05", sampai: "2026-12-20" });
  expect(params("/api/inventory/movement-report/rows").pop()).toMatchObject({ dari: "2026-12-05", sampai: "2026-12-20" });
  await ketik(q(host, "mutasi-arah"), "keluar");
  expect(params("/api/inventory/movement-report/rows").pop()).toMatchObject({ arah: "keluar" });
});

test("ringkasan dan rincian tampil dari server", async () => {
  const host = await mount(<MovementReport />);
  const ring = q(host, "mutasi-ringkasan-0");
  expect(ring.textContent).toContain("K-1");
  expect(q(host, "mutasi-ringkasan-akhir-0").textContent).toMatch(/1 roll · 70 yard/);
  expect(q(host, "mutasi-ringkasan-selisih-0").textContent).toContain("5");
  expect(q(host, "mutasi-row-jenis-m1").textContent).toContain("Penempatan Rak");
  expect(q(host, "mutasi-row-m1").textContent).toMatch(/A.*B/);
  expect(q(host, "mutasi-row-m2").textContent).toContain("BMM-2612-0001");
  expect(q(host, "mutasi-row-m2").textContent).toContain("Gita");
  expect(q(host, "mutasi-rincian-total").textContent).toContain("3 mutasi");
});

test("peringatan selisih buku tampil sebagai pita", async () => {
  const host = await mount(<MovementReport />);
  const pita = host.querySelector('[data-testid^="mutasi-peringatan-SELISIH_BUKU"]');
  expect(pita).not.toBeNull();
  expect(pita.className).toContain("notice-bar");
  expect(pita.getAttribute("role")).toBe("alert");
  expect(pita.textContent).toContain("selisih 5");
});

test("Muat berikutnya memakai skip", async () => {
  const host = await mount(<MovementReport />);
  expect(host.querySelectorAll('[data-testid^="mutasi-row-m"]:not([data-testid*="jenis"]):not([data-testid*="dok"])').length).toBe(2);
  await klik(q(host, "mutasi-muat-berikutnya"));
  const terakhir = params("/api/inventory/movement-report/rows").pop();
  expect(terakhir).toMatchObject({ skip: 2, limit: 50 });
  expect(q(host, "mutasi-row-m3")).not.toBeNull();
  expect(q(host, "mutasi-muat-berikutnya")).toBeNull();   // 3 dari 3 sudah tampil
});

test("baris ringkasan membuka kartu stok segmen itu (periode sama)", async () => {
  const host = await mount(<MovementReport />);
  await ketik(q(host, "mutasi-dari"), "2026-12-02");
  await klik(q(host, "mutasi-kartu-0"));
  expect(params("/api/inventory/stock-card").pop()).toMatchObject({ product_id: "p1", dari: "2026-12-02" });
  expect(q(host, "stock-card-saldo-awal").textContent).toContain("100");
  expect(q(host, "stock-card-saldo-akhir").textContent).toContain("70");
  expect(q(host, "stock-card-berjalan-k1").textContent).toContain("70");
  await klik(q(host, "stock-card-close"));
  expect(q(host, "stock-card-panel")).toBeNull();
});

test("unduh ringkasan Excel memakai saringan yang sama + format=xlsx", async () => {
  const buat = jest.fn(() => "blob:uji");
  Object.assign(URL, { createObjectURL: buat, revokeObjectURL: jest.fn() });
  const klikTautan = jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});   // jsdom: tanpa navigasi
  const host = await mount(<MovementReport />);
  await klik(q(host, "mutasi-xlsx"));
  const c = panggilan("/api/inventory/movement-report/summary").pop()[1];
  expect(c.responseType).toBe("blob");
  expect(c.params).toMatchObject({ format: "xlsx", dari: awalBulanWib(), per: "produk" });
  expect(buat).toHaveBeenCalled();
  expect(klikTautan).toHaveBeenCalled();
  klikTautan.mockRestore();
});
