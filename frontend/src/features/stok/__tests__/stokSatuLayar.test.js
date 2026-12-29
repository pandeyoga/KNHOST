// STOK-1 (W10–W13) — satu layar Stok: tujuh kartu, daftar, jendela barang, bagian Roll, dan Stok HP memakai angka yang sama dari server.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import fs from "fs";
import path from "path";
import LayarStok, { KOLOM_UNDUH } from "../LayarStok";
import LayarRoll from "../LayarRoll";
import StokHp, { keteranganBarang } from "../StokHp";
import { banyakPanjang, banyakRoll, janjiDulu, jumlahDiGudang, kakiSiap, sisaStok } from "../kartuStok";
import { can } from "../../../config/roles";
import { resolveDeepLinkTarget } from "../../../config/navigationConfig";
import { tabPindah, VIEW_ALIASES } from "../../../config/viewAliases";
import { layarHpUntuk } from "../../mobile/layarHp";

const mockGet = jest.fn();
let mockIzin = {};
const mockGo = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), post: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } }, API: "/api", BACKEND_URL: "", setLocationScope: () => {} }));
jest.mock("../../../config/roles", () => { const asli = jest.requireActual("../../../config/roles"); return { ...asli, canCurrent: (m, a) => asli.can(mockIzin, m, a) }; });
jest.mock("../../../context/AppNavContext", () => ({ __esModule: true, useAppNav: () => ({ go: mockGo, canOpen: () => true }) }));
jest.mock("../../internal_requests/InternalRequestCreateModal", () => ({ open, prefillProductId, prefillQty }) => (open ? <div data-testid="form-minta">{prefillProductId} {prefillQty}</div> : null));
jest.mock("../../../components/FilterSelect", () => ({ options, value, onChange, testId }) => (
  <select data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)}>{options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</select>));
jest.mock("../../wms/RollJourneyPopup", () => ({ rollId }) => <div data-testid="kartu-roll">{rollId}</div>);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ").trim();
const isi = (rolls, qty, x = {}) => ({ rolls, qty, ...x });
const KARTU = { tersedia: isi(20, 1000), dipesan: isi(6, 300), keep: isi(4, 200), disisihkan: isi(2, 100), di_jalan: isi(5, 250), ke_transit: isi(4, 200), akan_datang: isi(26, 1300) };
const SISA = { diperiksa: isi(2, 100, { label: "sedang diperiksa" }), di_bawah_kode: isi(1, 50, { label: "mutunya di bawah kodenya" }) };
const SIAP = { ...isi(51, 2550), hari: 14, tersedia: isi(20, 1000), di_jalan: isi(5, 250), akan_datang: isi(26, 1300), menunggu: isi(0, 0) };
const BARIS = { product_id: "p1", sku: "TYB-0101", product_name: "Katun Toyobo Putih", unit: "yard", kartu: KARTU, sisa: SISA, di_gudang: isi(35, 1750), siap: SIAP, state: "ada", other_entities_available: 700, by_entity: [] };
const LINEN = { ...BARIS, product_id: "p2", sku: "LNN-0305", product_name: "Linen Biru", state: "habis", other_entities_available: 0, sisa: {}, di_gudang: isi(3, 150),
  kartu: { ...KARTU, tersedia: isi(0, 0), dipesan: isi(3, 150), keep: isi(0, 0) }, siap: { ...SIAP, ...isi(6, 300), menunggu: isi(4, 200) } };
const satuan = (k) => Object.fromEntries(Object.entries(k).map(([x, v]) => [x, { rolls: v.rolls, per_satuan: { yard: v.qty }, ...(v.label ? { label: v.label } : {}) }]));
const RINGKAS = { kartu: satuan(KARTU), sisa: satuan(SISA), di_gudang: { rolls: 35, per_satuan: { yard: 1750 } }, tab: { "": 2, keep: 1, menipis: 0 } };
const DETAIL = { product_id: "p1", sku: "TYB-0101", product_name: "Katun Toyobo Putih", unit: "yard", kartu: KARTU, sisa: SISA, di_gudang: isi(35, 1750), siap: SIAP,
  gudang: [{ warehouse_id: "w1", name: "Gudang Woven", kota: "bandung", nama_kota: "Bandung", tersedia: isi(17, 850), di_gudang: isi(32, 1600) }, { warehouse_id: "w3", name: "Gudang Jakarta", kota: "jakarta", nama_kota: "Jakarta", tersedia: isi(3, 150), di_gudang: isi(3, 150) }],
  akan_datang: [{ source: "po", number: "KSC/PO-1", doc_id: "po1", qty: 1000, rolls: 20, kira: false, eta: "2099-01-05" }],
  by_entity: [{ entity_id: "a", entity_name: "Sukacita", own: true, visible: true, available_qty: 1000, available_rolls: 20 }, { entity_id: "b", entity_name: "Kanda", own: false, visible: true, available_qty: 700, available_rolls: 14 }] };
const ROLLS = [{ id: "r1", roll_no: "RL-20411", warehouse_name: "Gudang Woven", warehouse_city: "Bandung", bin_code: "A03", lot: "1", length_remaining: 50, unit: "yard", keadaan: "tersedia", keadaan_label: "Tersedia", untuk: "", sebagian: "20 dari 50 yard dipesan" },
  { id: "r2", roll_no: "RL-20414", warehouse_name: "Gudang Woven", warehouse_city: "Bandung", bin_code: "A04", lot: "2", length_remaining: 50, unit: "yard", keadaan: "keep", keadaan_label: "Keep", untuk: "SO-00118, Toko Mawar, sampai 31 Des" }];

let host; let root; let detail; let baris; let nilai;
beforeEach(() => {
  detail = DETAIL; baris = [BARIS, LINEN]; nilai = null; mockIzin = { field_visibility: ["rak", "lot"], inventory: ["view"] };
  mockGet.mockImplementation((u, o) => {
    const p = o?.params || {};
    if (u.endsWith("/inventory/status-board") && p.q === "RL-20414") return Promise.resolve({ data: { items: [BARIS], total: 1, page: 1, page_size: 25, has_more: false, roll: { id: "r2", roll_no: "RL-20414", product_id: "p1" } }, headers: {} });
    if (u.endsWith("/inventory/status-board")) return Promise.resolve({ data: p.ringkas ? { ...RINGKAS, ...(nilai ? { nilai } : {}) } : { items: baris, total: baris.length, page: 1, page_size: 25, has_more: false }, headers: {} });
    if (u.includes("/stock/figures/")) return Promise.resolve({ data: detail, headers: {} });
    if (u.endsWith("/inventory/rolls")) { const r = ROLLS.filter((x) => !p.keadaan || x.keadaan === p.keadaan); return Promise.resolve({ data: { items: r, total: r.length, page: 1, page_size: 20, has_more: false }, headers: {} }); }
    return Promise.resolve({ data: {}, headers: {} });
  });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });
const diam = () => act(async () => { await new Promise((r) => setTimeout(r, 400)); });
const pasang = async (el) => { await act(async () => { root.render(el); }); await diam(); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await diam(); };
const panggilan = (akhir) => mockGet.mock.calls.filter(([u]) => u.endsWith(akhir)).map(([, o]) => o?.params || {});

test("tujuh kartu, kalimat sisanya, dan jumlahnya bisa dicocokkan dengan rak", async () => {
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} selectedEntity="a" />);
  expect(["tersedia", "dipesan", "keep", "disisihkan", "di_jalan", "ke_transit", "akan_datang"].map((k) => teks(`stok-kartu-${k}`))).toEqual([
    "Tersedia20 roll1.000 yard", "Dipesan6 roll300 yard", "Keep4 roll200 yard", "Disisihkan2 roll100 yard", "Di jalan5 roll250 yard", "Dibawa ke Transit4 roll200 yard", "Akan datang26 roll1.300 yard"]);
  expect(teks("stok-kartu")).toContain("Ada di gudang, 35 roll");
  expect(teks("stok-kartu-sisa")).toContain("3 roll lagi ada di gudang tetapi belum bisa dipakai: 2 sedang diperiksa, 1 mutunya di bawah kodenya.");
  expect(teks("stok-kartu-jumlah")).toBe("20 + 6 + 4 + 2 + 3 = 35 roll");
  expect(teks("stok-siap-p1")).toBe("51 roll2.550 yard");
  expect(teks("stok-siap-p2")).toContain("4 roll ditunggu pesanan");
  expect(q("stok-lencana-habis")).not.toBeNull();
  await klik("stok-kartu-keep");                                  // kartu = saringan daftar, dihitung server
  expect(panggilan("/inventory/status-board").pop()).toMatchObject({ tab: "keep", owner_entity_id: "a" });
  await klik("stok-kartu-lihat-sisa");
  expect(mockGo).toHaveBeenCalledWith("stock-rolls", { preset: { keadaan: "belum_bisa" } });
});

test("tekan barang: rollnya, asal siap dijanjikan, yang akan datang, dan tersedia per gudang", async () => {
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} selectedEntity="a" />);
  await klik("stok-baris-p1");
  expect(["tersedia", "di_jalan", "akan_datang", "menunggu", "jumlah"].map((k) => teks(`jendela-stok-siap-${k}`))).toEqual(["1.000", "250", "1.300", "0", "2.550 yard"]);
  expect(teks("jendela-stok-jumlah")).toContain("44 roll 3 di antaranya belum bisa dipakai: 2 sedang diperiksa, 1 mutunya di bawah kodenya");
  expect(teks("jendela-stok-datang")).toMatch(/KSC\/PO-1, 20 roll.*1\.000 yard, tiba 05 Jan 2099/);
  expect(teks("jendela-stok-gudang")).toBe("Tersedia per gudangGudang Woven17 rollGudang Jakarta3 roll");
  const roll = teks("jendela-stok-roll");
  expect(roll).toMatch(/RL-20411.*A03.*20 dari 50 yard dipesan/); expect(roll).toMatch(/RL-20414.*Keep.*SO-00118, Toko Mawar, sampai 31 Des/);
  await klik("jendela-stok-kartu-keep");
  expect(panggilan("/inventory/rolls").pop()).toMatchObject({ scope: "stok", product_id: "p1", keadaan: "keep", owner_entity_id: "a" });
  expect(q("jendela-stok-nilai")).toBeNull();                       // tanpa `costing.view` server tidak mengirim nilainya
});

test("yang disaring per gudang: yang belum bergudang ditulis sendiri", async () => {
  detail = { ...DETAIL, siap: { ...SIAP, tanpa_gudang: { akan_datang: isi(10, 500), menunggu: isi(0, 0) } }, gudang_lain: isi(12, 600) };
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} />);
  await klik("stok-baris-p1");
  expect(teks("jendela-stok-siap-tanpa-gudang")).toContain("500 yard akan datang");
  expect(teks("jendela-stok-gudang")).toContain("Semua roll di gudang lain12 roll");
});

test("Finance: nilainya paling atas, dan yang belum ada harganya menuju Harga Pokok Stok", async () => {
  mockIzin = { ...mockIzin, costing: ["view"] };
  mockGet.mockImplementation((u, o) => Promise.resolve({ data: o?.params?.ringkas ? { ...RINGKAS, nilai: { di_gudang: 52500000, di_jalan: 13500000, tanpa_harga: 3 } } : { items: baris, total: 2 }, headers: {} }));
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} />);
  expect(teks("stok-nilai")).toMatch(/Nilai di gudang Rp\s?52\.500\.000/);
  await klik("stok-nilai-kosong");
  expect(mockGo).toHaveBeenCalledWith("stock-cost");
});

test("kosong di sini tetapi ada di PT lain: disebut dengan pemiliknya, dan bisa diminta", async () => {
  detail = { ...DETAIL, kartu: LINEN.kartu, di_gudang: isi(0, 0), sisa: {}, by_entity: [DETAIL.by_entity[1], { entity_id: "", entity_name: "PT lain", own: false, visible: false, available_qty: 50, available_rolls: 1 }] };
  mockIzin = { ...mockIzin, internal_request: ["create"] };
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} selectedEntity="a" />);
  await klik("stok-baris-p2");
  expect(teks("jendela-stok-pt-lain")).toBe("PT ini belum punya stok. Bisa diminta dari Kanda 700 yard dan PT lain 50 yard.");
  await klik("jendela-stok-minta");
  expect(teks("form-minta")).toBe("p2 750");
});

const ketik = async (id, isian) => {
  await act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, isian); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await diam(); await diam();
};

test("nomor roll yang diketik atau dipindai langsung membuka barangnya, rollnya tersorot; jendelanya bisa dicari", async () => {
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} selectedEntity="a" />);
  await ketik("stok-cari", "RL-20414");
  expect(q("jendela-stok")).not.toBeNull();
  expect(q("jendela-stok-cari").value).toBe("RL-20414");
  expect(panggilan("/inventory/rolls").pop()).toMatchObject({ product_id: "p1", q: "RL-20414", scope: "stok" });
  expect([...document.querySelectorAll('[data-testid="jendela-stok"] .rt-active')].map((e) => e.textContent).join()).toMatch(/^RL-20414/);
  await ketik("jendela-stok-cari", "");
  expect(panggilan("/inventory/rolls").pop().q).toBeUndefined();
  await act(async () => { document.querySelector('[data-testid="jendela-stok"] [aria-label^="Tutup"]').click(); }); await diam();
  expect(q("jendela-stok")).toBeNull();                              // ditutup = tidak dibuka lagi oleh nomor yang sama
});

test("Stok HP: nomor roll membuka barangnya; Finance melihat nilainya lebih dulu; saringannya lengkap", async () => {
  mockIzin = { ...mockIzin, costing: ["view"] }; nilai = { di_gudang: 52500000, di_jalan: 13500000, tanpa_harga: 3 }; detail = { ...DETAIL, nilai };
  await pasang(<StokHp user={{ permissions: mockIzin }} selectedEntity="a" />);
  const layar = q("hp-stok");
  expect(teks("hp-stok-nilai")).toMatch(/^Nilai di gudangRp\s?52\.500\.000.*3 roll belum diisi harganya$/);
  expect(layar.querySelector(".m-card")).toBe(q("hp-stok-nilai"));      // angka pertama di layarnya
  expect([...q("hp-stok-saring").querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Semua barang", "Tersedia", "Dipesan", "Keep", "Disisihkan", "Di jalan", "Dibawa ke Transit",
    "Akan datang", "Belum bisa dipakai", "Menipis", "Habis", "Ditunggu pesanan", "Ada di PT lain"]);
  await ketik("hp-stok-cari", "rl-20414");
  expect(q("hp-stok-barang")).toBeNull();                               // server menjawab nomor lengkapnya saja
  await ketik("hp-stok-cari", "RL-20414");
  expect(q("hp-stok-barang").querySelector(".m-card")).toBe(q("hp-stok-nilai-barang"));
  expect(q("hp-stok-cari-roll").value).toBe("RL-20414");
  expect(q("hp-stok-roll-r2").className).toContain("bg-kn-action-soft"); expect(q("hp-stok-roll-r1").className).not.toContain("bg-kn-action-soft");
});

test("disaring satu gudang: pesanan yang gudangnya belum ditentukan tetap disebut di barisnya", async () => {
  const siap = { ...SIAP, ...isi(0, 0), menunggu: isi(0, 0), tanpa_gudang: { akan_datang: isi(0, 0), menunggu: isi(67, 4035.75) } };
  baris = [{ ...LINEN, siap }];
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} />);
  expect(teks("stok-siap-p2")).toBe("0 roll0 yard67 roll ditunggu pesanan, gudangnya belum ditentukan");
  expect(keteranganBarang(baris[0], true)).toBe("Siap dijanjikan, 67 roll ditunggu pesanan, gudangnya belum ditentukan");
  expect(kakiSiap({ menunggu: isi(4, 200), tanpa_gudang: { menunggu: isi(null, 100), akan_datang: isi(10, 500) } }, "yard")).toEqual([
    "4 roll ditunggu pesanan", "100 yard ditunggu pesanan, gudangnya belum ditentukan", "10 roll akan datang, gudangnya belum ditentukan"]);
});

test("unduhan memuat yang belum bisa dipakai, jadi jumlahnya bisa dicocokkan dengan rak", () => {
  const nilaiKolom = Object.fromEntries(KOLOM_UNDUH.map((k) => [k.header, k.get ? k.get(BARIS) : BARIS[k.key]]));
  expect([nilaiKolom["Belum bisa dipakai (roll)"], nilaiKolom["Belum bisa dipakai"], nilaiKolom["Ada di gudang (roll)"], nilaiKolom["Ada di gudang"]]).toEqual([3, 150, 35, 1750]);
  expect(["Tersedia", "Dipesan", "Keep", "Disisihkan", "Belum bisa dipakai"].reduce((n, k) => n + nilaiKolom[`${k} (roll)`], 0)).toBe(nilaiKolom["Ada di gudang (roll)"]);
});

test("sales menekan Keep atau Disisihkan: satu keadaan, sudah dipesan", async () => {
  mockIzin = { order: ["create"], product: ["view"] };
  await pasang(<LayarStok currentUser={{ permissions: mockIzin }} selectedEntity="a" />);
  await klik("stok-baris-p1"); await klik("jendela-stok-kartu-keep");
  expect(panggilan("/inventory/rolls").pop().keadaan).toBe("dipesan");
  expect([...q("jendela-stok-keadaan").querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Semua keadaan", "Tersedia", "Sudah dipesan", "Di jalan", "Dibawa ke Transit", "Belum bisa dipakai"]);
});

test("bagian Roll: bawaannya roll yang dihitung di Stok; mencari nomor menemukan juga yang sudah keluar", async () => {
  await pasang(<LayarRoll user={{ permissions: mockIzin }} selectedEntity="all" />);
  expect(panggilan("/inventory/rolls").pop()).toMatchObject({ scope: "stok" });
  expect(teks("rolls-table")).toMatch(/Keadaan.*Untuk/); expect(teks("roll-untuk-r2")).toBe("SO-00118, Toko Mawar, sampai 31 Des");
  expect(teks("roll-keadaan-r1")).toBe("Tersedia");
  await act(async () => { const el = q("roll-cari"); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set; set.call(el, "RL-99"); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await diam();
  expect(panggilan("/inventory/rolls").pop().scope).toBeUndefined();
});

test("Stok HP gudang: tersedia dari berapa roll di sini, enam kotak menyaring rollnya, tekan roll = kartunya", async () => {
  const buka = jest.fn();
  detail = { ...DETAIL, gudang_lain: isi(12, 600), kartu: { ...KARTU, di_jalan: isi(0, 0) } };
  await pasang(<StokHp user={{ permissions: mockIzin }} buka={buka} />);
  expect(teks("hp-stok-p1")).toBe("Katun Toyobo PutihTersedia, dari 35 roll di sini20 roll1.000 yard");
  expect(teks("hp-stok-p2")).toContain("3 roll sudah dipesan");
  await klik("hp-stok-p1");
  expect(document.querySelectorAll('[data-testid^="hp-stok-kotak-"]').length).toBe(6);
  expect(teks("hp-stok-gudang-lain")).toBe("Gudang lain 12 roll, 600 yard.");
  await klik("hp-stok-kotak-keep");
  expect(panggilan("/inventory/rolls").pop()).toMatchObject({ keadaan: "keep", scope: "stok" });
  expect(teks("hp-stok-roll-r2")).toContain("Rak A04, untuk SO-00118, Toko Mawar, sampai 31 Des");
  await klik("hp-stok-roll-r2");
  expect(buka).toHaveBeenCalledWith("scan", { kode: "RL-20414" });
});

test("Stok HP sales: kotanya, tanpa rak dan lot, tombol pesan di bawah", async () => {
  mockIzin = { order: ["create"], product: ["view"] };
  const pesan = jest.fn();
  await pasang(<StokHp user={{ permissions: mockIzin }} selectedEntity="a" onPesan={pesan} />);
  await klik("hp-stok-p1");
  expect(teks("hp-stok-tersedia")).toBe("Tersedia, bisa dipesan sekarang20 roll1.000 yard: Bandung 17 roll, Jakarta 3 roll");
  expect(teks("hp-stok-kotak-pt_lain")).toBe("Di PT lain14 roll700 yard");
  expect(teks("hp-stok-roll-r1")).not.toMatch(/Rak|Lot/); expect(teks("hp-stok-roll-r1")).toContain("Bandung");
  expect(q("hp-stok-roll-r1").tagName).toBe("DIV");               // tidak membuka kartu roll
  await klik("hp-stok-pesan");
  expect(pesan.mock.calls[0][0].product_id).toBe("p1");
});

test("yang membeli barang melihat Siap dijanjikan lebih dulu", () => {
  expect(janjiDulu({ purchase_requisition: ["create"] }, can)).toBe(true);
  expect(janjiDulu({ purchase_requisition: ["create"], order: ["create"] }, can)).toBe(false);
  expect(keteranganBarang(LINEN, true)).toBe("Siap dijanjikan, 4 roll ditunggu pesanan");
});

test("angka dan kalimat kartu", () => {
  expect(banyakRoll({ rolls: 20, kira: true })).toBe("kira-kira 20 roll");
  expect(banyakRoll({ rolls: null })).toBe("");
  expect(banyakPanjang({ per_satuan: { kg: 300, yard: 3150, meter: 0 } })).toBe("3.150 yard, 300 kg");   // satuan berbeda tidak dijumlah
  expect(sisaStok({ makloon: { rolls: 0, qty: 100, label: "disiapkan untuk makloon" } }, "yard")).toEqual({ rolls: 0, teks: "", sebab: "", tanpaRoll: "100 yard disiapkan untuk makloon" });
  expect(sisaStok({ lain: isi(3, 150, { label: "belum bisa dipesan" }) }, "yard")).toMatchObject({ rolls: 3, sebab: "" });   // yang tidak melihat mutu: jumlahnya saja
  expect(jumlahDiGudang({ kartu: KARTU, sisa: {}, di_gudang: isi(32, 1600) })).toBe("20 + 6 + 4 + 2 = 32 roll");
});

test("tautan lama mendarat di layar baru, dan keempat layar lama memang tidak ada lagi", () => {
  expect(VIEW_ALIASES["stock-buckets"].to).toBe("inventory-board");
  for (const peran of ["admin", "warehouse", "manager"]) expect(resolveDeepLinkTarget("stock-rolls", peran)).toBeTruthy();
  expect(resolveDeepLinkTarget("inventory-board", "md")).toBeTruthy();
  const gudang = { role: "warehouse" };
  for (const [v, t] of [["operations", "stok"], ["operations", "roll"], ["inventory-board", ""], ["stock-rolls", ""]]) expect(layarHpUntuk(gudang, v, t)?.id).toBe("stok");
  const akar = path.join(__dirname, "../../..");
  for (const f of ["features/inventory/StockBucketsView.jsx", "features/wms/InventoryStockView.jsx", "features/sales/mobile/MobileStockAtp.jsx", "components/SalesStockSummary.jsx"]) expect(fs.existsSync(path.join(akar, f))).toBe(false);
  const semua = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((x) => (x.isDirectory() ? (x.name === "__tests__" ? [] : semua(path.join(d, x.name))) : /\.jsx?$/.test(x.name) ? [path.join(d, x.name)] : []));
  const lama = semua(akar).filter((f) => /\/stock\/(buckets|holds|wip|pending-so|atp)\b|\/sales\/stock-summary|\/stock-breakdown/.test(fs.readFileSync(f, "utf8")));
  expect(lama).toEqual([]);
  expect([tabPindah("operations", "stok"), tabPindah("operations", "roll"), tabPindah("operations", "cycle"), tabPindah("operations", "")]).toEqual(["inventory-board", "stock-rolls", null, null]);
});
