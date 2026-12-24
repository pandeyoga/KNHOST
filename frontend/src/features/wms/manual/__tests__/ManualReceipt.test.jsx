// ADAPTASI P1c — layar Barang Masuk Manual (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md`
// §6.2, B-1): tab hanya bila mode adaptasi PT aktif + izin, petunjuk B-1, formulir panjang per roll, konfirmasi
// posting (total roll/qty), lalu tombol "Cetak N label RFID" (`PrintRfidButton`, sumber `manual_receipt:<id>`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OperationsView from "../../OperationsView";
import ManualReceiptList from "../ManualReceiptList";
import { setAccessContext } from "../../../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPut = jest.fn();
const mockConfirm = jest.fn();
const mockReason = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), patch: jest.fn(),
    delete: jest.fn(), defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true, askConfirm: (...a) => mockConfirm(...a), askReason: (...a) => mockReason(...a),
}));
jest.mock("../../../../components/KNSelect", () => {
  const S = ({ value, onValueChange, options = [], disabled, "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange?.(e.target.value)}>
      <option value="" />
      {options.filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
// G5-D — barang dicari di server lewat pemilih baku; di sini <select> polos dengan satu barang.
jest.mock("../../../../components/ProductSelect", () => (p) => (
  <select data-testid={p.triggerTestId} value={p.value || ""} disabled={!!p.disabled}
    onChange={() => p.onSelect?.({ id: "p1", sku: "LLY-01", name: "LILYSA Navy", base_unit: "yard" })}>
    <option value="">-</option><option value="p1">LLY-01</option>
  </select>));
jest.mock("../../../../components/KNDatePicker", () => ({ value, onChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value || ""} onChange={(e) => onChange?.(e.target.value)} />
));
jest.mock("../../../../components/BinSelect", () => ({ "data-testid": tid }) => <span data-testid={tid} />);
jest.mock("../../../../components/ExportMenu", () => () => null);
jest.mock("../../../../components/WaitingBoardsStrip", () => () => null);
jest.mock("../../InventoryStockView", () => () => <div data-testid="stub-stok" />);
jest.mock("../../TransferManagement", () => () => null);
jest.mock("../../StockOpnameTab", () => () => null);
jest.mock("../../WmsHealthDashboard", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};   // ErrorNotice menggulir ke dirinya

const ok = (data) => Promise.resolve({ data, headers: {} });
const galat = (status, detail) => Promise.reject(Object.assign(new Error(`HTTP ${status}`), { response: { status, data: { detail } } }));
const PETUNJUK = "Barang Masuk Manual hanya untuk barang yang BARU DATANG (tanpa PO). Stok yang sudah ada di rak dicatat "
  + "lewat Pendaftaran awal gedung, bukan di sini — supaya stok tidak tercatat dua kali.";
const STATUS = {
  aktif: true, entity_id: "ent_ksc", izin: { manual_in: true, manual_out: false, correct_roll: false },
  tujuan_keluar: [{ kode: "dijual_luar", label: "Dijual di luar sistem", status_akhir: "delivered", keterangan_wajib: false }],
};
const WH = [{ id: "wh1", name: "Gudang Rancamalang" }];
const PRODUCTS = [{ id: "p1", sku: "LLY-01", name: "LILYSA Navy", base_unit: "yard" }];
const USER = { id: "u1", role: "warehouse", permissions: { inventory: ["view", "manual_in"], wms: ["view", "scan"] } };
const BARIS = {
  line_id: "ln1", product_id: "p1", product_name: "LILYSA Navy", sku: "LLY-01", lot: "LOT 7", grade: "A", unit: "yard",
  base_unit: "yard", unit_cost: null, bin_id: null, bin_code: "", lengths: [52.5, 52.5, 52.5], qty_base: [52.5, 52.5, 52.5],
  total_rolls: 3, total_qty: 157.5,
};
const DRAFT = {
  id: "bmm1", number: "BMM-2612-0001", entity_id: "ent_ksc", status: "draft", status_label: "Draf", warehouse_id: "wh1",
  warehouse_name: "Gudang Rancamalang", date: "2026-12-21", supplier_name: "CV Maju", supplier_dn_number: "SJ-9", note: "",
  lines: [BARIS], line_count: 1, total_rolls: 3, total_qty: 157.5, total_unit: "yard", roll_ids: [], rolls: [],
  petunjuk: PETUNJUK, petunjuk_posting: "", error: null, created_by: { id: "u1", name: "Admin Gudang" },
};
const { lines: _lines, rolls: _rolls, ...BARIS_DAFTAR } = DRAFT;
const ROLL = (i) => ({ id: `r${i}`, roll_no: `RL-00${i}`, lot: "LOT 7", dye_lot: "LOT 7", length_remaining: 52.5, unit: "yard",
  status: "available", bin_code: "", rfid_tag_id: null });
const POSTED = { ...DRAFT, status: "posted", status_label: "Sudah diposting", roll_ids: ["r1", "r2", "r3"],
  rolls: [ROLL(1), ROLL(2), ROLL(3)], posted_by: { id: "u1", name: "Admin Gudang" }, posted_at: "2026-12-21T03:00:00Z" };

function rute(peta) {
  const kunci = Object.keys(peta).sort((a, b) => b.length - a.length);
  mockGet.mockImplementation((url, cfg) => {
    const k = kunci.find((p) => url === p || url.startsWith(`${p}/`) || url.startsWith(`${p}?`));
    return k ? peta[k](url, cfg) : ok({});
  });
}

let mounted = [];
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  mounted.push({ host, root });
  return host;
}
const q = (tid) => document.body.querySelector(`[data-testid="${tid}"]`);
const teks = (tid) => (q(tid)?.textContent || "").replace(/\s+/g, " ").trim();
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
async function ketik(el, nilai) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype
    : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(4);
}

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); mockPut.mockReset(); mockConfirm.mockReset(); mockReason.mockReset();
  setAccessContext({ role: "admin" });
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("mode adaptasi mati → tab Barang Masuk/Keluar Manual tidak tampil", async () => {
  rute({ "/api/inventory/adaptasi/status": () => ok({ ...STATUS, aktif: false }) });
  await mount(<OperationsView data={{ warehouses: WH, products: PRODUCTS }} user={USER} selectedEntity="ent_ksc" />);
  expect(mockGet.mock.calls.some(([u]) => u === "/api/inventory/adaptasi/status")).toBe(true);
  expect(q("wms-tab-stok")).not.toBeNull();
  expect(q("wms-tab-bmm")).toBeNull();
  expect(q("wms-tab-bkl")).toBeNull();
});

test("mode aktif: tab per izin masing-masing; tujuan tak terbaca (503) tampil sebagai kalimat", async () => {
  rute({
    "/api/inventory/adaptasi/status": () => ok(STATUS),
    "/api/inventory/manual-receipts": () => ok({ items: [], total: 0, skip: 0, limit: 50, truncated: false, petunjuk: PETUNJUK }),
  });
  await mount(<OperationsView data={{ warehouses: WH, products: PRODUCTS }} user={USER} selectedEntity="ent_ksc" />);
  expect(q("wms-tab-bmm").textContent).toContain("Barang Masuk Manual");
  expect(q("wms-tab-bkl")).toBeNull();   // izin manual_out tidak ada
  await klik(q("wms-tab-bmm"));
  expect(q("bmm-view")).not.toBeNull();
  // petunjuk B-1 di ikon ? kepala halaman (pola UI §1.4)
  await klik(q("bmm-header-help"));
  expect(teks("bmm-header-help-text")).toContain("Pendaftaran awal");
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];

  rute({ "/api/inventory/adaptasi/status": () => galat(503, { code: "TUJUAN_KELUAR_TAK_TERBACA",
    message: "Daftar tujuan Barang Keluar Manual tidak bisa dibaca dari pengaturan — coba lagi." }) });
  await mount(<OperationsView data={{ warehouses: WH, products: PRODUCTS }} user={USER} selectedEntity="ent_ksc" />);
  expect(teks("wms-adaptasi-error")).toContain("Daftar tujuan Barang Keluar Manual tidak bisa dibaca");
  expect(teks("wms-adaptasi-error")).not.toContain("[object Object]");
  expect(q("wms-tab-bmm")).toBeNull();
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  // tinjauan P1c 7 — pemegang inventory.view tanpa izin BMM/BKL tidak melihat bilah galat itu
  const LIHAT = { ...USER, permissions: { inventory: ["view"], wms: ["view"] } };
  await mount(<OperationsView data={{ warehouses: WH, products: PRODUCTS }} user={LIHAT} selectedEntity="ent_ksc" />);
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/inventory/adaptasi/status").length).toBeGreaterThan(0);
  expect(q("wms-adaptasi-error")).toBeNull();
  expect(q("wms-tab-stok")).not.toBeNull();
});

test("formulir: petunjuk B-1, input cepat N × L, kirim panjang per roll; galat objek tampil sebagai teks", async () => {
  rute({
    "/api/inventory/manual-receipts/bmm1": () => ok(DRAFT),
    "/api/inventory/manual-receipts": () => ok({ items: [], total: 0, skip: 0, limit: 50, truncated: false, petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-create"));
  expect(q("bmm-form")).not.toBeNull();
  // B-1 — untuk barang datang baru; stok rak lewat Pendaftaran awal
  expect(teks("bmm-form-petunjuk")).toMatch(/BARU DATANG/);
  expect(teks("bmm-form-petunjuk")).toContain("Pendaftaran awal");
  expect(q("bmm-form-warehouse").value).toBe("wh1");   // satu-satunya gudang dipilih otomatis
  await ketik(q("bmm-line-0-product"), "p1");
  expect(q("bmm-line-0-unit").value).toBe("yard");   // satuan ikut master produk
  await ketik(q("bmm-line-0-lot"), "LOT 7");
  await ketik(q("bmm-line-0-lengths"), "3 x 52,5");
  expect(teks("bmm-line-0-summary")).toBe("3 roll · 157,5 yard");
  await ketik(q("bmm-line-0-lengths"), "55, 0");
  expect(teks("bmm-line-0-summary")).toMatch(/harus lebih dari 0/);
  await ketik(q("bmm-line-0-lengths"), "3 x 52,5");

  mockPost.mockImplementationOnce(() => galat(403, { code: "HPP_TANPA_IZIN",
    message: "Anda tidak berizin melihat HPP, jadi tidak bisa mengisinya." }));
  await klik(q("bmm-form-submit"));
  expect(teks("bmm-form-error")).toContain("tidak berizin melihat HPP");
  expect(teks("bmm-form-error")).not.toContain("[object Object]");

  mockPost.mockImplementationOnce(() => ok(DRAFT));
  await klik(q("bmm-form-submit"));
  const [url, body, cfg] = mockPost.mock.calls[1];
  expect(url).toBe("/api/inventory/manual-receipts");
  expect(body).toMatchObject({ warehouse_id: "wh1", date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
  expect(body.lines).toEqual([expect.objectContaining({ product_id: "p1", lot: "LOT 7", unit: "yard",
    lengths: [52.5, 52.5, 52.5], unit_cost: null, bin_id: null })]);
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  // draf tersimpan → formulir tertutup, rincian draf terbuka
  expect(q("bmm-form")).toBeNull();
  expect(teks("bmm-detail-number")).toBe("BMM-2612-0001");
});

test("posting: konfirmasi menyebut total roll/qty; sesudahnya tombol Cetak N label RFID", async () => {
  rute({
    "/api/inventory/manual-receipts/bmm1": () => ok(DRAFT),
    "/api/inventory/manual-receipts": () => ok({ items: [BARIS_DAFTAR], total: 1, skip: 0, limit: 50, truncated: false,
      petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  expect(teks("bmm-row-bmm1")).toContain("BMM-2612-0001");
  await klik(q("bmm-row-bmm1"));
  expect(teks("bmm-detail-number")).toBe("BMM-2612-0001");
  expect(q("print-rfid")).toBeNull();   // draf belum punya roll

  mockConfirm.mockResolvedValueOnce(false);
  await klik(q("bmm-post"));
  expect(mockConfirm).toHaveBeenCalledTimes(1);
  const opsi = mockConfirm.mock.calls[0][0];
  expect(opsi.title).toContain("BMM-2612-0001");
  expect(opsi.message).toContain("3 roll");
  expect(opsi.message).toContain("157,5 yard");
  expect(opsi.message).toContain("Gudang Rancamalang");
  expect(mockPost).not.toHaveBeenCalled();   // batal di konfirmasi = tidak ada posting

  mockConfirm.mockResolvedValueOnce(true);
  mockPost.mockImplementationOnce(() => ok(POSTED));
  await klik(q("bmm-post"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/inventory/manual-receipts/bmm1/post");
  expect(mockPost.mock.calls[0][2].headers["Idempotency-Key"]).toBeTruthy();
  expect(q("bmm-post")).toBeNull();
  expect(teks("bmm-posted-note")).toContain("3 roll");
  expect(q("print-rfid").textContent).toContain("Cetak 3 label RFID");
  expect(teks("bmm-detail-rolls")).toContain("RL-003");
});

test("posting ditolak 409 berbentuk objek → kalimat server + petunjuk admin; rincian dimuat ulang", async () => {
  let n = 0;
  rute({
    "/api/inventory/manual-receipts/bmm1": () => { n += 1; return ok(n > 1 ? { ...DRAFT, status: "posting", posting_failed: true,
      petunjuk_posting: "Posting terhenti di tengah … tekan Posting lagi untuk menyelesaikannya." } : DRAFT); },
    "/api/inventory/manual-receipts": () => ok({ items: [BARIS_DAFTAR], total: 1, skip: 0, limit: 50, truncated: false,
      petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-row-bmm1"));
  mockConfirm.mockResolvedValueOnce(true);
  mockPost.mockImplementationOnce(() => galat(409, { code: "POSTING_TERHENTI",
    message: "Roll RL-001 sudah dipakai — tekan Posting lagi untuk menyelesaikan dokumen ini." }));
  await klik(q("bmm-post"));
  expect(teks("bmm-detail-error")).toContain("Roll RL-001 sudah dipakai");
  expect(teks("bmm-detail-error")).toContain("hubungi admin gudang");
  expect(teks("bmm-detail-error")).not.toContain("[object Object]");
  expect(teks("bmm-detail-status")).toContain("Posting terhenti");
  expect(teks("bmm-detail-posting-hint")).toContain("tekan Posting lagi");
  expect(q("bmm-post").textContent).toContain("Posting lagi");
});

test("jumlah label = roll fisik, panjang > 0, belum ber-tag; tanpa izin pindai = tombol nonaktif beralasan", async () => {
  const campur = { ...POSTED, rolls: [ROLL(1), { ...ROLL(2), rfid_tag_id: "tag2" }, { ...ROLL(3), status: "delivered" },
    { ...ROLL(4), length_remaining: 0 }, { ...ROLL(5), status: "in_transit_transfer" }] };
  rute({
    "/api/inventory/manual-receipts/bmm1": () => ok(campur),
    "/api/inventory/manual-receipts": () => ok({ items: [{ ...BARIS_DAFTAR, status: "posted" }], total: 1, skip: 0, limit: 50,
      truncated: false, petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-row-bmm1"));
  expect(q("print-rfid").textContent).toContain("Cetak 2 label RFID");   // RL-001 + RL-005 (transit tetap dicetak server)
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];

  setAccessContext({ role: "warehouse", permissions: { inventory: ["view", "manual_in"], wms: ["view"] } });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-row-bmm1"));
  expect(q("print-rfid")).toBeNull();
  expect(q("print-rfid-disabled").disabled).toBe(true);
  expect(q("print-rfid-disabled").textContent).toContain("Cetak 2 label RFID");
  expect(teks("print-rfid-disabled-reason")).toContain("butuh izin pindai gudang");
});

test("uji pakai T3: label masih antre di job cetak → 'Label menunggu cetak (PJ…)', bukan 'Sudah ada tag'", async () => {
  const rolls = [{ ...ROLL(1), rfid_tag_id: "tag1", label_state: "queued", label_job: "PJ-2612-0007" },
    { ...ROLL(2), rfid_tag_id: "tag2", label_state: "tagged" }, { ...ROLL(3), label_state: "none" },
    { ...ROLL(4), rfid_tag_id: "tag4", label_state: "unprinted" }];
  rute({
    "/api/inventory/manual-receipts/bmm1": () => ok({ ...POSTED, rolls }),
    "/api/inventory/manual-receipts": () => ok({ items: [{ ...BARIS_DAFTAR, status: "posted" }], total: 1, skip: 0, limit: 50,
      truncated: false, petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-row-bmm1"));
  expect(teks("bmm-detail-roll-label-r1")).toBe("Label menunggu cetak (PJ-2612-0007)");
  expect(teks("bmm-detail-roll-label-r1")).not.toContain("Sudah ada tag");
  expect(teks("bmm-detail-roll-label-r2")).toBe("Sudah ada tag");
  expect(teks("bmm-detail-roll-label-r3")).toBe("Belum dicetak");
  expect(teks("bmm-detail-roll-label-r4")).toBe("Tag ada, label belum tercetak");
});

test("HPP rupiah \"45.000\" = 45000 (MoneyInput); input cepat \"3 roll x 52,5 yd\"; ubah draf mempertahankan supplier_id",
  async () => {
    const PENUH = { ...USER, permissions: { ...USER.permissions, costing: ["view"] } };
    const draf = { ...DRAFT, supplier_id: "sup1", supplier_name: "CV Maju" };
    rute({
      "/api/inventory/manual-receipts/bmm1": () => ok(draf),
      "/api/inventory/manual-receipts": () => ok({ items: [BARIS_DAFTAR], total: 1, skip: 0, limit: 50, truncated: false,
        petunjuk: PETUNJUK }),
    });
    await mount(<ManualReceiptList user={PENUH} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
    await klik(q("bmm-create"));
    await ketik(q("bmm-line-0-product"), "p1");
    await ketik(q("bmm-line-0-lot"), "LOT 7");
    await ketik(q("bmm-line-0-lengths"), "3 roll x 52,5 yd");
    expect(teks("bmm-line-0-summary")).toBe("3 roll · 157,5 yard");
    await ketik(q("bmm-line-0-cost"), "45.000");
    expect(teks("bmm-line-0-cost-preview")).toMatch(/Rp\s?45\.000/);
    mockPost.mockImplementationOnce(() => ok(DRAFT));
    await klik(q("bmm-form-submit"));
    expect(mockPost.mock.calls[0][1].lines[0]).toMatchObject({ unit_cost: 45000, lengths: [52.5, 52.5, 52.5] });

    // rincian draf → Ubah → simpan tanpa mengubah asal: supplier_id master tetap terkirim
    await klik(q("bmm-edit"));
    expect(q("bmm-form-supplier-master")).not.toBeNull();
    mockPut.mockImplementationOnce(() => ok(draf));
    await klik(q("bmm-form-submit"));
    expect(mockPut.mock.calls[0][0]).toBe("/api/inventory/manual-receipts/bmm1");
    expect(mockPut.mock.calls[0][1]).toMatchObject({ supplier_id: "sup1", supplier_name: "CV Maju" });
    // nama asal diganti → tautan pemasok master dilepas
    await klik(q("bmm-edit"));
    await ketik(q("bmm-form-supplier"), "Toko Kain Lain");
    expect(q("bmm-form-supplier-master")).toBeNull();
    mockPut.mockImplementationOnce(() => ok(draf));
    await klik(q("bmm-form-submit"));
    expect(mockPut.mock.calls[1][1]).toMatchObject({ supplier_id: "", supplier_name: "Toko Kain Lain" });
  });

test("tinjauan akhir m6: Esc / ✕ pada formulir BMM berisi → 'Buang isian?'; I2: tautan dokumen membuka rinciannya", async () => {
  rute({
    "/api/inventory/manual-receipts/bmm1": () => ok(POSTED),
    "/api/inventory/manual-receipts": () => ok({ items: [BARIS_DAFTAR], total: 1, skip: 0, limit: 50, truncated: false,
      petunjuk: PETUNJUK }),
  });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS} />);
  await klik(q("bmm-create"));
  await ketik(q("bmm-form-supplier"), "CV Maju");
  mockConfirm.mockResolvedValueOnce(false);
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
  await flush();
  expect(mockConfirm).toHaveBeenCalledTimes(1);
  // Des 2026 (U1) — satu pertanyaan yang sama untuk semua form: "Buang isian?" (dulu "Buang perubahan?" khusus formulir ini).
  expect(mockConfirm.mock.calls[0][0].title).toBe("Buang isian?");
  expect(q("bmm-form")).not.toBeNull();
  mockConfirm.mockResolvedValueOnce(true);
  await klik(q("bmm-form-close"));
  expect(q("bmm-form")).toBeNull();
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  // I2 — fokus dokumen (tautan Laporan Mutasi / Info roll) → rincian terbuka, fokus dikonsumsi
  const habis = jest.fn();
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={PRODUCTS}
    focusDoc={{ focus_type: "manual_receipt", focus_id: "bmm1", number: "BMM-2612-0001", nonce: 1 }} onClearFocus={habis} />);
  expect(teks("bmm-detail-number")).toBe("BMM-2612-0001");
  expect(habis).toHaveBeenCalled();
});
