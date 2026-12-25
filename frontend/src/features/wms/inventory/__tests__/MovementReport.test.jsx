// ADAPTASI P2 — Laporan Mutasi (tab "Mutasi" Operasi Gudang › Stok): periode dikirim sebagai `dari`/`sampai`, ringkasan +
// rincian dari server, peringatan selisih buku = pita, "Muat berikutnya" memakai `skip`, baris ringkasan → kartu stok.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MovementReport, { awalBulanWib, lotFilter } from "../MovementReport";
import { teksLot } from "../inventoryConstants";
import StockCardPanel from "../StockCardPanel";
import { invalidateMovementTypes } from "../useMovementTypes";
import { todayWib } from "../../../../utils/formatters";
import { liveClient } from "../../../../services/live/liveClient";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../../services/live/liveClient", () => {
  const pelanggan = new Set();
  return { __esModule: true, liveClient: {
    status: "off", subscribe: (fn) => { pelanggan.add(fn); return () => { pelanggan.delete(fn); }; },
    onStatus: () => () => {}, emit: (pesan) => { [...pelanggan].forEach((fn) => fn(pesan)); } } };
});
// Pemilih tiruan = isian teks (nilai opsi diketik) — cukup untuk menguji parameter yang dikirim.
jest.mock("../../../../components/KNSelect", () => ({ value, onValueChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)} />
));
jest.mock("../../../../components/KNDatePicker", () => ({ value, onChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value || ""} onChange={(e) => onChange(e.target.value)} />
));
const mockExport = { props: null };
jest.mock("../../../../components/ExportMenu", () => (props) => { mockExport.props = props; return null; });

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

test("KODE Task 7 — ganti varian grade: kolom sendiri di ringkasan, baris rincian 'stok gudang tetap'", async () => {
  mockGet.mockImplementation((url, config = {}) => {
    const p = config.params || {};
    if (url === "/api/inventory/movement-types") return Promise.resolve({ data: KATALOG });
    if (url === "/api/inventory/movement-report/summary") {
      return Promise.resolve({ data: { ...RINGKASAN, peringatan: [], rows: [
        { ...RINGKASAN.rows[0], masuk: 85, keluar: 0, ganti_varian: -55, saldo_akhir: 30, selisih_buku: 0 },
        { ...RINGKASAN.rows[0], product_id: "p2", sku: "K-1-B", masuk: 0, keluar: 0, ganti_varian: 55, saldo_akhir: 55,
          selisih_buku: 0 }] } });
    }
    if (url === "/api/inventory/movement-report/rows") {
      return Promise.resolve({ data: { total: 1, skip: Number(p.skip) || 0, limit: p.limit, rows: [
        baris("g1", { movement_type: "ganti_varian_grade", label: "Ganti Varian Grade", arah: "keluar", quantity: -55,
          efek_saldo: -55, ganti_varian: true, dari: "K-1 · Lot LOT 7", ke: "K-1-B · Lot LOT 7" })] } });
    }
    return Promise.resolve({ data: [] });
  });
  const host = await mount(<MovementReport />);
  expect(q(host, "mutasi-ringkasan-varian-0").textContent).toBe("-55");
  expect(q(host, "mutasi-ringkasan-varian-1").textContent).toBe("+55");
  expect(q(host, "mutasi-row-varian-g1").textContent).toContain("stok gudang tetap");
  expect(q(host, "mutasi-row-g1").textContent).toMatch(/K-1 · Lot LOT 7.*K-1-B/);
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

test("unduh rincian (Pusat Export) memakai basis tanggal buku & saringan jenis yang sama dengan layar", async () => {
  const host = await mount(<MovementReport />);
  await ketik(q(host, "mutasi-jenis"), "transfer_in");
  expect(mockExport.props.dateRange).toEqual({ field: "tanggal_buku", from: awalBulanWib(), to: todayWib() });
  expect(mockExport.props.filters).toContainEqual(["kode_jenis", "eq", "transfer_in"]);
  expect(mockExport.props.dataset).toBe("inventory_movements");
});

test("uji pakai T1: lot label staf tampil di depan kode ERP; Unduh memakai kode lot hasil terjemahan server", async () => {
  mockGet.mockImplementation((url, config = {}) => {
    const p = config.params || {};
    if (url === "/api/inventory/movement-types") return Promise.resolve({ data: KATALOG });
    const kode = p.lot ? [p.lot, "KANDA/LOT-2612-0005"] : [];
    if (url === "/api/inventory/movement-report/summary") {
      return Promise.resolve({ data: { ...RINGKASAN, per: p.per, lot_kode: kode, rows: [{ ...RINGKASAN.rows[0],
        lot: "KANDA/LOT-2612-0005", lot_label: "LOT 9" }] } });
    }
    if (url === "/api/inventory/movement-report/rows") {
      return Promise.resolve({ data: { total: 1, skip: 0, limit: p.limit, lot_kode: kode, rows: [
        baris("m9", { lot: "KANDA/LOT-2612-0005", lot_label: "LOT 9" })] } });
    }
    if (url === "/api/inventory/stock-card") return Promise.resolve({ data: { ...KARTU, lot_label: "LOT 9" } });
    return Promise.resolve({ data: [] });
  });
  const host = await mount(<MovementReport />);
  expect(q(host, "mutasi-row-m9").textContent).toContain("lot LOT 9 (KANDA/LOT-2612-0005)");
  await ketik(q(host, "mutasi-lot"), "LOT 9");
  expect(params("/api/inventory/movement-report/rows").pop()).toMatchObject({ lot: "LOT 9" });
  expect(mockExport.props.filters).toContainEqual({ op: "or", items: [["lot", "in", ["LOT 9", "KANDA/LOT-2612-0005"]],
    ["from_lot_code", "in", ["LOT 9", "KANDA/LOT-2612-0005"]]] });
  await ketik(q(host, "mutasi-per"), "lot");
  expect(q(host, "mutasi-ringkasan-lot-0").textContent).toBe("LOT 9 (KANDA/LOT-2612-0005)");
});

test("lotFilter: tanpa terjemahan server untuk teks ini → kesamaan teks", () => {
  const eq = { op: "or", items: [["lot", "eq", "LOT 9"], ["from_lot_code", "eq", "LOT 9"]] };
  expect(lotFilter("LOT 9", ["LOT 8", "X"])).toEqual(eq);
  expect(lotFilter("LOT 9", ["LOT 9"])).toEqual(eq);
  expect(lotFilter("LOT 9", undefined)).toEqual(eq);
  expect(teksLot("KANDA/LOT-1", "LOT 9")).toBe("LOT 9 (KANDA/LOT-1)");
  expect(teksLot("LOT 9", "")).toBe("LOT 9");
});

test("peringatan rincian (kata cari terpotong) ikut tampil sebagai pita", async () => {
  mockGet.mockImplementation((url, config = {}) => (url === "/api/inventory/movement-report/rows"
    ? Promise.resolve({ data: { total: 0, rows: [], peringatan: [{ kode: "CARI_TERPOTONG", teks: "Lebih dari 500 roll" }] } })
    : url === "/api/inventory/movement-report/summary" ? Promise.resolve({ data: { ...RINGKASAN, peringatan: [] } })
      : Promise.resolve({ data: KATALOG })));
  const host = await mount(<MovementReport search="CR" />);
  expect(host.querySelector('[data-testid^="mutasi-peringatan-CARI_TERPOTONG"]').textContent).toContain("500 roll");
});

test("kartu stok dari ringkasan mengikuti periode laporan yang diganti sesudahnya", async () => {
  const host = await mount(<MovementReport />);
  await klik(q(host, "mutasi-kartu-0"));
  await ketik(q(host, "mutasi-dari"), "2026-12-03");
  await ketik(q(host, "mutasi-sampai"), "2026-12-15");
  expect(params("/api/inventory/stock-card").pop()).toMatchObject({ product_id: "p1", dari: "2026-12-03",
    sampai: "2026-12-15" });
  expect(q(host, "stock-card-panel")).not.toBeNull();
});

test("muat ulang diam mempertahankan baris di atas 200 (dipecah per batas server)", async () => {
  const semua = Array.from({ length: 300 }, (_, i) => baris(`n${i}`));
  mockGet.mockImplementation((url, config = {}) => {
    const p = config.params || {};
    if (url === "/api/inventory/movement-report/rows") {
      const skip = Number(p.skip) || 0;
      return Promise.resolve({ data: { total: 300, rows: semua.slice(skip, skip + Number(p.limit)) } });
    }
    if (url === "/api/inventory/movement-report/summary") return Promise.resolve({ data: RINGKASAN });
    return Promise.resolve({ data: KATALOG });
  });
  const host = await mount(<MovementReport />);
  for (let i = 0; i < 4; i += 1) await klik(q(host, "mutasi-muat-berikutnya"));   // 50 + 4×50 = 250 baris
  expect(q(host, "mutasi-row-n249")).not.toBeNull();
  mockGet.mockClear();
  await act(async () => {
    liveClient.emit({ type: "change", signal: { seq: 1, topics: ["inventory"], entity_ids: [], exact: false } });
    await new Promise((r) => { setTimeout(r, 700); });
  });
  await flush();
  expect(params("/api/inventory/movement-report/rows").map((x) => [x.skip, x.limit])).toEqual([[0, 200], [200, 50]]);
  expect(q(host, "mutasi-row-n249")).not.toBeNull();
  expect(q(host, "mutasi-row-n250")).toBeNull();
});

describe("G5-D — ringkasan per halaman", () => {
  const SUMMARY = "/api/inventory/movement-report/summary";
  const CHECK = "/api/inventory/movement-report/check";
  const barang = (i) => ({ ...RINGKASAN.rows[0], product_id: `p${i}`, sku: `K-${i}` });
  function rute({ periksa } = {}) {
    mockGet.mockImplementation((url, config = {}) => {
      const p = config.params || {};
      if (url === SUMMARY) {
        const mulai = p.sesudah ? Number(p.sesudah.slice(1)) + 1 : 0;
        const rows = Array.from({ length: Number(p.baris) || 60 }, (_, i) => barang(mulai + i)).filter((r) => Number(r.product_id.slice(1)) < 60);
        const akhir = rows[rows.length - 1].product_id;
        return Promise.resolve({ data: { ...RINGKASAN, peringatan: [], rows, lanjut: akhir === "p59" ? "" : akhir } });
      }
      if (url === CHECK) return periksa ? periksa() : Promise.resolve({ data: { jumlah: 60, jumlah_selisih: 1, peringatan: RINGKASAN.peringatan } });
      if (url === "/api/inventory/movement-report/rows") return Promise.resolve({ data: { total: 1, rows: [baris("m1")] } });
      return Promise.resolve({ data: KATALOG });
    });
  }

  test("halaman pertama 25 baris, lalu Muat berikutnya menyambung sampai habis", async () => {
    rute();
    const host = await mount(<MovementReport />);
    expect(params(SUMMARY)[0]).toMatchObject({ bagian: "baris", baris: 25 });
    expect(q(host, "mutasi-ringkasan-24")).not.toBeNull();
    expect(q(host, "mutasi-ringkasan-25")).toBeNull();
    expect(q(host, "mutasi-ringkasan-berikutnya").textContent).toBe("Muat berikutnya (25 dari 60)");
    await klik(q(host, "mutasi-ringkasan-berikutnya"));
    expect(params(SUMMARY).pop()).toMatchObject({ sesudah: "p24", baris: 25 });
    await klik(q(host, "mutasi-ringkasan-berikutnya"));
    expect(q(host, "mutasi-ringkasan-59")).not.toBeNull();
    expect(q(host, "mutasi-ringkasan-berikutnya")).toBeNull();
  });

  test("baris tampil sebelum pemeriksaan seluruh buku selesai; pitanya menyusul", async () => {
    let selesai;
    rute({ periksa: () => new Promise((r) => { selesai = r; }) });
    const host = await mount(<MovementReport />);
    expect(q(host, "mutasi-ringkasan-0")).not.toBeNull();
    expect(q(host, "mutasi-ringkasan-berikutnya").textContent).toBe("Muat berikutnya (25)");
    expect(host.querySelector('[data-testid^="mutasi-peringatan-SELISIH_BUKU"]')).toBeNull();
    await act(async () => { selesai({ data: { jumlah: 60, jumlah_selisih: 1, peringatan: RINGKASAN.peringatan } }); });
    await flush();
    expect(host.querySelector('[data-testid^="mutasi-peringatan-SELISIH_BUKU"]').textContent).toContain("selisih 5 yard");
  });

  test("berkas Excel tetap diminta lengkap, bukan sehalaman", async () => {
    rute();
    const host = await mount(<MovementReport />);
    await klik(q(host, "mutasi-xlsx"));
    const p = params(SUMMARY).pop();
    expect(p.format).toBe("xlsx");
    expect(p.bagian).toBeUndefined();
  });
});

describe("StockCardPanel", () => {
  test("jawaban lama (periode diganti cepat) diabaikan", async () => {
    const tunda = {};
    mockGet.mockImplementation((url, config = {}) => new Promise((resolve) => {
      tunda[config.params.dari] = () => resolve({ data: { ...KARTU, saldo_awal: config.params.dari === "2026-12-01" ? 1 : 2 } });
    }));
    const host = await mount(<StockCardPanel productId="p1" dari="2026-12-01" sampai="2026-12-21" onClose={() => {}} />);
    await ketik(q(host, "stock-card-dari"), "2026-12-05");
    await act(async () => { tunda["2026-12-05"](); });
    await flush();
    await act(async () => { tunda["2026-12-01"](); });   // jawaban permintaan pertama datang paling akhir
    await flush();
    expect(q(host, "stock-card-saldo-awal").textContent).toContain("2");
    expect(q(host, "stock-card-saldo-awal").textContent).not.toContain("1");
  });

  test("403 tampil sebagai tanpa izin, bukan kosong/galat biasa", async () => {
    mockGet.mockImplementation(() => Promise.reject(Object.assign(new Error("403"), {
      response: { status: 403, data: { detail: "Anda tidak punya akses ke stok." } } })));
    const host = await mount(<StockCardPanel productId="p1" onClose={() => {}} />);
    expect(q(host, "stock-card-state").getAttribute("data-kind")).toBe("forbidden");
  });
});
