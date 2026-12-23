// BMM-IMPOR (pemilik 23 Des) — pop-up "Impor Excel" Barang Masuk Manual: tombol mengikuti penjaga "+ Barang Masuk",
// pratinjau dari jawaban berbentuk kontrak (`.superpowers/sdd/2026-12-22-kode-produk-baru/bmm-impor-kontrak.md`),
// isian kode singkat pemasok baru (sah + wajib), muatan konfirmasi, galat 409/400/403, layar hasil membuka rincian BMM.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OperationsView from "../../OperationsView";
import ManualReceiptList from "../ManualReceiptList";
import { galatKodePerPemasok, kodeAwal, pemasokBaru, periksaKode, rapikanKode, tampilKode } from "../ManualReceiptImport";
import { setAccessContext } from "../../../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockConfirm = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true, askConfirm: (...a) => mockConfirm(...a), askReason: jest.fn(),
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
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ok = (data, headers = {}) => Promise.resolve({ data, headers });
const galat = (status, detail) => Promise.reject(Object.assign(new Error(`HTTP ${status}`), { response: { status, data: { detail } } }));
const STATUS = { aktif: true, entity_id: "ent_ksc", izin: { manual_in: true, manual_out: false, correct_roll: false },
  tujuan_keluar: [] };
const WH = [{ id: "wh1", name: "Rancamalang · Gudang Woven" }];
const USER = { id: "u1", role: "warehouse", permissions: { inventory: ["view", "manual_in"], wms: ["view", "scan"] } };
const KOSONG = { items: [], total: 0, skip: 0, limit: 50, truncated: false, petunjuk: "" };

// Pratinjau berbentuk kontrak: 2 pemasok baru (SURITEX di CS, GISTEX di CS) + 1 pemasok lama ber-kode "LMA";
// 3 artikel (2 baru dengan kode perkiraan "???", 1 sudah ada); 1 baris dilewati, 1 ditolak; 2 dokumen.
const PRATINJAU = {
  token: "imp_abc123",
  berkas: { nama: "Opname_Woven_4.xlsx", sha256: "f00", lembar: ["Woven", "Woven Print"] },
  gudang: { id: "wh1", nama: "Rancamalang · Gudang Woven" },
  ringkasan: { baris: 5, masuk: 3, dilewati: 1, ditolak: 1, roll: 350, yard: 20042.5, pemasok_baru: 2, induk_baru: 2,
    varian_baru: 3, dokumen: 2 },
  pemasok: [
    { nama: "SURITEX", pt: "ent_cs", status: "baru", supplier_id: null, kode_singkat: null, kode_usulan: "SRT", butuh_izin: false },
    { nama: "GISTEX", pt: "ent_cs", status: "baru", supplier_id: null, kode_singkat: null, kode_usulan: "GST", butuh_izin: false },
    { nama: "LAMA JAYA", pt: "ent_cs", status: "ada", supplier_id: "sup_1", kode_singkat: "LMA", kode_usulan: "LMA", butuh_izin: false },
  ],
  artikel: [
    { pt: "ent_cs", pt_kode: "CS", nama: "CERUTY ULTRAFINE L", kategori: "Woven", asal: "lokal", pemasok_nama: "SURITEX",
      status: "baru", template_id: null, kode: null, kode_perkiraan: "CS-WV26000003-L-???", lebar_perkiraan: true,
      varian: [{ warna: "HITAM", grade: "A", status: "baru", product_id: null, kode: null,
        kode_perkiraan: "CS-WV26000003-L-???-001", roll: 137, yard: 8202 }] },
    { pt: "ent_cs", pt_kode: "CS", nama: "GST CERUTY", kategori: "Woven", asal: "impor", pemasok_nama: "GISTEX",
      status: "baru", template_id: null, kode: null, kode_perkiraan: "CS-WV26000004-I-???", lebar_perkiraan: false,
      varian: [{ warna: "MERAH", grade: "B", status: "baru", product_id: null, kode: null,
        kode_perkiraan: "CS-WV26000004-I-???-001-B", roll: 200, yard: 11000 }] },
    { pt: "ent_cs", pt_kode: "CS", nama: "LILYSA", kategori: "Woven", asal: "lokal", pemasok_nama: "LAMA JAYA",
      status: "ada", template_id: "ptpl_9", kode: "CS-WV26000001-L-LMA", kode_perkiraan: null, lebar_perkiraan: false,
      varian: [{ warna: "NAVY", grade: "A", status: "ada", product_id: "prod_9", kode: "CS-WV26000001-L-LMA-002",
        kode_perkiraan: null, roll: 13, yard: 840.5 }] },
  ],
  baris: [
    { lembar: "Woven", baris: 7, status: "masuk", alasan: "", pt: "CST", artikel: "CERUTY ULTRAFINE L", warna: "HITAM",
      pemasok: "SURITEX", roll: 137, yard: 8202, lot: "000000" },
    { lembar: "Woven", baris: 8, status: "dilewati", alasan: "sudah terdaftar (BMM-2612-0001)", pt: "CST", artikel: "LILYSA",
      warna: "PUTIH", pemasok: "LAMA JAYA", roll: 4, yard: 210, lot: "L7" },
    { lembar: "Woven Print", baris: 3, status: "ditolak", alasan: "jumlah yard ≠ Total Yard", pt: "CST", artikel: "MOTIF A",
      warna: "BIRU", pemasok: "GISTEX", roll: 2, yard: 99, lot: "X1" },
  ],
  dokumen: [
    { pt: "ent_cs", pemasok_nama: "SURITEX", gudang_id: "wh1", baris: 1, roll: 137, yard: 8202 },
    { pt: "ent_cs", pemasok_nama: "GISTEX", gudang_id: "wh1", baris: 1, roll: 200, yard: 11000 },
  ],
};
const HASIL = {
  bmm: [
    { id: "bmm_6", number: "BMM-2612-0006", status: "draft", pemasok: "SURITEX", roll: 137, yard: 8202 },
    { id: "bmm_7", number: "BMM-2612-0007", status: "draft", pemasok: "GISTEX", roll: 200, yard: 11000 },
  ],
  dibuat: { pemasok: 2, induk: 2, varian: 2 }, dilewati: 1,
};
const DRAF_6 = {
  id: "bmm_6", number: "BMM-2612-0006", entity_id: "ent_cs", status: "draft", status_label: "Draf", warehouse_id: "wh1",
  warehouse_name: "Rancamalang · Gudang Woven", date: "2026-12-23", supplier_name: "SURITEX", supplier_dn_number: "",
  note: "", lines: [], line_count: 0, total_rolls: 137, total_qty: 8202, total_unit: "yard", roll_ids: [], rolls: [],
  petunjuk: "", petunjuk_posting: "", error: null, created_by: { id: "u1", name: "Admin Gudang" },
};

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
function unmountAll() {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
}
const q = (tid) => document.body.querySelector(`[data-testid="${tid}"]`);
const teks = (tid) => (q(tid)?.textContent || "").replace(/\s+/g, " ").trim();
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
async function ketik(el, nilai) {
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(4);
}
const BERKAS = () => new File(["PK\u0003\u0004isi"], "Opname_Woven_4.xlsx",
  { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
async function pilihBerkas(file = BERKAS()) {
  const el = q("bmm-impor-file");
  Object.defineProperty(el, "files", { value: [file], configurable: true });
  await act(async () => { el.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush(4);
  return file;
}
const rutePreview = (data = PRATINJAU) => (url) => (url === "/api/inventory/manual-receipts/import/preview"
  ? ok(data) : Promise.reject(new Error(`POST tak terduga ${url}`)));

/** Daftar BMM → Impor Excel → pilih berkas → Periksa berkas (pratinjau `data`). */
async function bukaPratinjau(data = PRATINJAU, peta = {}) {
  rute({ "/api/inventory/manual-receipts": () => ok(KOSONG), ...peta });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={[]} />);
  await klik(q("bmm-import"));
  expect(q("bmm-impor")).not.toBeNull();
  const file = await pilihBerkas();
  mockPost.mockImplementationOnce(rutePreview(data));
  await klik(q("bmm-impor-periksa"));
  return file;
}

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); mockConfirm.mockReset();
  setAccessContext({ role: "admin" });
});
afterEach(unmountAll);

test("tombol Impor Excel mengikuti penjaga + Barang Masuk: tanpa izin/mode tidak tampil, Semua PT mati beralasan", async () => {
  // izin manual_in tidak ada → tab BMM (beserta tombolnya) tidak tampil
  rute({ "/api/inventory/adaptasi/status": () => ok({ ...STATUS, izin: { manual_in: false, manual_out: false } }) });
  await mount(<OperationsView data={{ warehouses: WH, products: [] }} user={USER} selectedEntity="ent_ksc" />);
  expect(q("wms-tab-bmm")).toBeNull();
  expect(q("bmm-import")).toBeNull();
  unmountAll();
  // mode adaptasi mati → tidak tampil walau berizin
  rute({ "/api/inventory/adaptasi/status": () => ok({ ...STATUS, aktif: false }) });
  await mount(<OperationsView data={{ warehouses: WH, products: [] }} user={USER} selectedEntity="ent_ksc" />);
  expect(q("bmm-import")).toBeNull();
  unmountAll();
  // berizin + mode aktif → tombol di samping "+ Barang Masuk" + tautan Unduh templat
  rute({ "/api/inventory/adaptasi/status": () => ok(STATUS), "/api/inventory/manual-receipts": () => ok(KOSONG) });
  await mount(<OperationsView data={{ warehouses: WH, products: [] }} user={USER} selectedEntity="ent_ksc" />);
  await klik(q("wms-tab-bmm"));
  expect(q("bmm-import").textContent).toContain("Impor Excel");
  expect(q("bmm-import").disabled).toBe(false);
  expect(q("bmm-create")).not.toBeNull();
  expect(teks("bmm-import-template")).toBe("Unduh templat");
  unmountAll();
  // "Semua PT" → mati sama seperti + Barang Masuk (alasan tertulis di sebelahnya), klik tidak membuka pop-up
  rute({ "/api/inventory/manual-receipts": () => ok(KOSONG) });
  await mount(<ManualReceiptList user={USER} selectedEntity="all" warehouses={WH} products={[]} />);
  expect(q("bmm-import").disabled).toBe(true);
  expect(q("bmm-create").disabled).toBe(true);
  expect(q("bmm-import").getAttribute("aria-describedby")).toBe("bmm-create-scope-hint");
  expect(teks("bmm-create-scope-hint")).toBe("Pilih satu PT dulu");
  await klik(q("bmm-import"));
  expect(q("bmm-impor")).toBeNull();
});

test("pratinjau dari jawaban kontrak: ringkasan, pemasok baru berkode usulan, artikel/varian, PERKIRAAN, dilewati, ditolak",
  async () => {
    rute({ "/api/inventory/manual-receipts": () => ok(KOSONG) });
    await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={[]} />);
    await klik(q("bmm-import"));
    expect(q("bmm-impor-warehouse").value).toBe("wh1");   // satu-satunya gudang dipilih otomatis (sama dengan formulir BMM)
    expect(q("bmm-impor-periksa").disabled).toBe(true);   // berkas belum dipilih
    expect(teks("bmm-impor-why")).toContain("Pilih berkas Excel");
    const file = await pilihBerkas();
    expect(teks("bmm-impor-file-name")).toContain("Opname_Woven_4.xlsx");
    mockPost.mockImplementationOnce(rutePreview());
    await klik(q("bmm-impor-periksa"));
    // multipart: file + warehouse_id
    const [url, fd] = mockPost.mock.calls[0];
    expect(url).toBe("/api/inventory/manual-receipts/import/preview");
    expect(fd).toBeInstanceOf(FormData);
    expect(fd.get("warehouse_id")).toBe("wh1");
    expect(fd.get("file").name).toBe(file.name);

    expect(q("bmm-impor-step-pratinjau")).not.toBeNull();
    expect(teks("bmm-impor-berkas")).toContain("lembar Woven, Woven Print");
    expect(teks("bmm-impor-sum-masuk")).toContain("3");
    expect(teks("bmm-impor-sum-masuk")).toContain("dari 5 baris");
    expect(teks("bmm-impor-sum-dilewati")).toContain("1");
    expect(teks("bmm-impor-sum-ditolak")).toContain("1");
    expect(teks("bmm-impor-sum-roll")).toContain("350");
    expect(teks("bmm-impor-sum-yard")).toContain("20.042,5");
    expect(teks("bmm-impor-sum-dokumen")).toContain("2");
    expect(teks("bmm-impor-master-baru")).toContain("2 pemasok");
    // pemasok baru: hanya yang berstatus baru, kode usulan terisi, PT tampil sebagai kode (bukan id teknis)
    expect(teks("bmm-impor-pemasok-0")).toContain("SURITEX");
    expect(teks("bmm-impor-pemasok-0")).toContain("CS");
    expect(q("bmm-impor-kode-0").value).toBe("SRT");
    expect(q("bmm-impor-kode-1").value).toBe("GST");
    expect(q("bmm-impor-pemasok-2")).toBeNull();          // LAMA JAYA sudah ada → tanpa isian
    // artikel & varian: lencana Baru/Sudah ada, kode perkiraan memakai kode singkat ketikan, kode pasti untuk yang ada
    expect(teks("bmm-impor-artikel-0-status")).toBe("Baru");
    expect(teks("bmm-impor-artikel-0-kode")).toBe("CS-WV26000003-L-SRTperkiraan");
    expect(teks("bmm-impor-varian-0-0-kode")).toContain("CS-WV26000003-L-SRT-001");
    expect(teks("bmm-impor-varian-0-0")).toContain("HITAM · Grade A");
    expect(teks("bmm-impor-artikel-1")).toContain("Impor");
    expect(teks("bmm-impor-artikel-2-status")).toBe("Sudah ada");
    expect(teks("bmm-impor-artikel-2-kode")).toBe("CS-WV26000001-L-LMA");
    expect(teks("bmm-impor-varian-2-0-status")).toBe("Sudah ada");
    // PERKIRAAN lebar/gramasi: bilah + lencana di artikel yang bersangkutan saja
    expect(teks("bmm-impor-perkiraan")).toContain("PERKIRAAN");
    expect(teks("bmm-impor-perkiraan")).toContain("1 artikel");
    expect(q("bmm-impor-artikel-0-perkiraan")).not.toBeNull();
    expect(q("bmm-impor-artikel-1-perkiraan")).toBeNull();
    // baris dilewati (otomatis, tanpa kotak pilih) & ditolak dengan alasannya
    expect(teks("bmm-impor-dilewati-row-0-alasan")).toBe("sudah terdaftar (BMM-2612-0001)");
    expect(teks("bmm-impor-dilewati-row-0")).toContain("Woven · 8");
    expect(q("bmm-impor-dilewati").querySelector("input")).toBeNull();
    expect(teks("bmm-impor-ditolak-row-0-alasan")).toBe("jumlah yard ≠ Total Yard");
    expect(teks("bmm-impor-ditolak-row-0-status")).toBe("Ditolak");
    // kartu ringkasan bisa diklik: lompat ke bagian rinciannya (pola UI §1.5)
    const gulir = jest.spyOn(Element.prototype, "scrollIntoView");
    await klik(q("bmm-impor-sum-ditolak"));
    expect(gulir.mock.instances[gulir.mock.instances.length - 1]).toBe(q("bmm-impor-ditolak"));
    await klik(q("bmm-impor-sum-dokumen"));
    expect(gulir.mock.instances[gulir.mock.instances.length - 1]).toBe(q("bmm-impor-dokumen"));
    gulir.mockRestore();
    expect(teks("bmm-impor-dokumen-0")).toContain("CS · SURITEX");
    expect(teks("bmm-impor-dokumen-0")).toContain("137 roll");
    // tidak ada id teknis di layar
    expect(q("bmm-impor").textContent).not.toMatch(/ent_|ptpl_|prod_|sup_|imp_/);
    expect(q("bmm-impor-confirm").disabled).toBe(false);
    expect(q("bmm-impor-confirm").textContent).toContain("Buat draf BMM");
  });

test("kode singkat: wajib, tepat 3 huruf/angka, tidak kembar, tidak dipakai pemasok lain; tombol mati beralasan", async () => {
  await bukaPratinjau();
  await ketik(q("bmm-impor-kode-0"), "");
  expect(teks("bmm-impor-kode-0-error")).toContain("Wajib diisi");
  expect(q("bmm-impor-kode-0").getAttribute("aria-invalid")).toBe("true");
  expect(q("bmm-impor-confirm").disabled).toBe(true);
  expect(teks("bmm-impor-why")).toContain("1 pemasok baru");
  expect(teks("bmm-impor-artikel-0-kode")).toContain("CS-WV26000003-L-???");   // perkiraan tanpa kode sah
  await ketik(q("bmm-impor-kode-0"), "s-1");
  expect(q("bmm-impor-kode-0").value).toBe("S1");           // huruf besar, hanya A–Z/0–9
  expect(teks("bmm-impor-kode-0-error")).toContain("tepat 3 huruf/angka");
  await ketik(q("bmm-impor-kode-0"), "gst");
  expect(teks("bmm-impor-kode-0-error")).toContain("Sama dengan kode pemasok baru GISTEX");
  expect(teks("bmm-impor-kode-1-error")).toContain("Sama dengan kode pemasok baru SURITEX");
  await ketik(q("bmm-impor-kode-0"), "LMA");
  expect(teks("bmm-impor-kode-0-error")).toContain("Sudah dipakai pemasok LAMA JAYA");
  await ketik(q("bmm-impor-kode-0"), "srx1");
  expect(q("bmm-impor-kode-0").value).toBe("SRX");          // paling banyak 3
  expect(q("bmm-impor-kode-0-error")).toBeNull();
  expect(q("bmm-impor-kode-1-error")).toBeNull();
  expect(teks("bmm-impor-artikel-0-kode")).toContain("CS-WV26000003-L-SRX");
  expect(q("bmm-impor-confirm").disabled).toBe(false);
  expect(q("bmm-impor-why")).toBeNull();
});

test("konfirmasi: muatan {token, kode_pemasok}; hasil = daftar draf, Buka rincian membuka BMM lalu kembali ke hasil",
  async () => {
    await bukaPratinjau(PRATINJAU, { "/api/inventory/manual-receipts/bmm_6": () => ok(DRAF_6) });
    await ketik(q("bmm-impor-kode-1"), "GTX");
    const muatSebelum = mockGet.mock.calls.filter(([u]) => u === "/api/inventory/manual-receipts").length;
    mockPost.mockImplementationOnce(() => ok(HASIL));
    await klik(q("bmm-impor-confirm"));
    const [url, body] = mockPost.mock.calls[1];
    expect(url).toBe("/api/inventory/manual-receipts/import/confirm");
    expect(body).toEqual({ token: "imp_abc123", kode_pemasok: { SURITEX: "SRT", GISTEX: "GTX" } });
    // hasil: nomor draf + petunjuk langkah berikut; daftar BMM dimuat ulang
    expect(q("bmm-impor-step-hasil")).not.toBeNull();
    expect(teks("bmm-impor-hasil-ringkas")).toContain("2 draf BMM dibuat");
    expect(teks("bmm-impor-hasil-ringkas")).toContain("1 baris dilewati");
    expect(teks("bmm-impor-hasil-bmm_6")).toContain("BMM-2612-0006");
    expect(teks("bmm-impor-hasil-bmm_6-status")).toBe("Draf");
    expect(teks("bmm-impor-hasil-hint")).toBe("Periksa lalu Posting di rincian BMM, kemudian Cetak label RFID.");
    expect(mockGet.mock.calls.filter(([u]) => u === "/api/inventory/manual-receipts").length).toBeGreaterThan(muatSebelum);
    // Buka rincian → rincian BMM yang sudah ada (pop-up impor disembunyikan)
    await klik(q("bmm-impor-open-bmm_6"));
    expect(teks("bmm-detail-number")).toBe("BMM-2612-0006");
    expect(q("bmm-impor")).toBeNull();
    expect(q("bmm-post")).not.toBeNull();                  // Posting dari rincian seperti biasa
    await klik(q("bmm-detail-close-x"));
    expect(q("bmm-detail")).toBeNull();
    expect(teks("bmm-impor-hasil-bmm_7")).toContain("BMM-2612-0007");   // kembali ke daftar hasil
    await klik(q("bmm-impor-done"));
    expect(q("bmm-impor")).toBeNull();
  });

test("409 TOKEN_KEDALUWARSA / DATA_BERUBAH → minta periksa ulang berkas yang sama; kode ketikan dipertahankan", async () => {
  const file = await bukaPratinjau();
  await ketik(q("bmm-impor-kode-0"), "SUR");
  mockPost.mockImplementationOnce(() => galat(409, { code: "TOKEN_KEDALUWARSA",
    message: "Pratinjau sudah lewat 30 menit." }));
  await klik(q("bmm-impor-confirm"));
  expect(teks("bmm-impor-ulang")).toContain("Pratinjau sudah lewat 30 menit.");
  expect(teks("bmm-impor-ulang")).toContain("Periksa ulang berkas");
  expect(q("bmm-impor-confirm").disabled).toBe(true);
  expect(teks("bmm-impor-why")).toContain("Periksa ulang berkas dulu");
  // periksa ulang = berkas & gudang yang sama dikirim lagi
  mockPost.mockImplementationOnce(rutePreview({ ...PRATINJAU, token: "imp_baru" }));
  await klik(q("bmm-impor-ulang-action"));
  expect(mockPost.mock.calls[2][0]).toBe("/api/inventory/manual-receipts/import/preview");
  expect(mockPost.mock.calls[2][1].get("file").name).toBe(file.name);
  expect(mockPost.mock.calls[2][1].get("warehouse_id")).toBe("wh1");
  expect(q("bmm-impor-ulang")).toBeNull();
  expect(q("bmm-impor-kode-0").value).toBe("SUR");
  // DATA_BERUBAH berperilaku sama; konfirmasi berikutnya memakai token baru
  mockPost.mockImplementationOnce(() => galat(409, { code: "DATA_BERUBAH", message: "Stok berubah sejak pratinjau." }));
  await klik(q("bmm-impor-confirm"));
  expect(mockPost.mock.calls[3][1].token).toBe("imp_baru");
  expect(teks("bmm-impor-ulang")).toContain("Stok berubah sejak pratinjau.");
  expect(q("bmm-impor").textContent).not.toContain("[object Object]");
});

test("galat kode dari server tampil di baris pemasok yang benar; 403 tampil sebagai kalimat tanpa menandai baris", async () => {
  await bukaPratinjau();
  // 409 KODE_SUDAH_DIPAKAI tanpa field nama → dicocokkan lewat kode yang disebut kalimat server
  mockPost.mockImplementationOnce(() => galat(409, { code: "KODE_SUDAH_DIPAKAI",
    message: "Kode singkat pemasok “GST” sudah dipakai “GISTEX LAMA”. Pilih kode lain." }));
  await klik(q("bmm-impor-confirm"));
  expect(teks("bmm-impor-kode-1-error")).toContain("sudah dipakai “GISTEX LAMA”");
  expect(q("bmm-impor-kode-0-error")).toBeNull();
  expect(teks("bmm-impor-error")).toContain("Betulkan kode yang ditandai");
  expect(q("bmm-impor-confirm").disabled).toBe(true);    // kode yang ditolak server harus diubah dulu
  await ketik(q("bmm-impor-kode-1"), "GSX");
  expect(q("bmm-impor-kode-1-error")).toBeNull();
  expect(q("bmm-impor-confirm").disabled).toBe(false);
  // 400 KODE_PEMASOK_TIDAK_SAH dengan nama pemasok → baris itu
  mockPost.mockImplementationOnce(() => galat(400, { code: "KODE_PEMASOK_TIDAK_SAH", pemasok: "SURITEX",
    message: "Kode singkat SURITEX tidak sah." }));
  await klik(q("bmm-impor-confirm"));
  expect(teks("bmm-impor-kode-0-error")).toBe("Kode singkat SURITEX tidak sah.");
  expect(q("bmm-impor-kode-1-error")).toBeNull();
  expect(q("bmm-impor-confirm").disabled).toBe(true);
  await ketik(q("bmm-impor-kode-0"), "SRU");
  expect(q("bmm-impor-confirm").disabled).toBe(false);
  // 403 izin → kalimat apiErrorText, baris tidak ditandai, layar tidak pecah
  mockPost.mockImplementationOnce(() => galat(403, "Permission ditolak: supplier.create"));
  await klik(q("bmm-impor-confirm"));
  expect(teks("bmm-impor-error")).toMatch(/Anda tidak punya izin/);
  expect(q("bmm-impor-kode-0-error")).toBeNull();
  expect(q("bmm-impor").textContent).not.toContain("[object Object]");
  expect(q("bmm-impor").textContent).not.toContain("supplier.create");
});

test("galat berkas 400 jadi kalimat; 0 baris masuk & butuh izin = tombol mati beralasan", async () => {
  rute({ "/api/inventory/manual-receipts": () => ok(KOSONG) });
  await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={[]} />);
  await klik(q("bmm-import"));
  await pilihBerkas();
  mockPost.mockImplementationOnce(() => galat(400, { code: "BERKAS_TIDAK_SAH",
    message: "Judul kolom wajib tidak ditemukan: Total Yard." }));
  await klik(q("bmm-impor-periksa"));
  expect(teks("bmm-impor-error")).toBe("Judul kolom wajib tidak ditemukan: Total Yard.");
  expect(q("bmm-impor-step-pilih")).not.toBeNull();
  // semua dilewati → 0 masuk
  const semuaLewat = { ...PRATINJAU, ringkasan: { ...PRATINJAU.ringkasan, masuk: 0, dokumen: 0 }, pemasok: [], artikel: [],
    dokumen: [] };
  mockPost.mockImplementationOnce(rutePreview(semuaLewat));
  await klik(q("bmm-impor-periksa"));
  expect(q("bmm-impor-error")).toBeNull();
  expect(q("bmm-impor-confirm").disabled).toBe(true);
  expect(teks("bmm-impor-why")).toContain("Tidak ada baris yang bisa dimasukkan");
  expect(teks("bmm-impor-artikel-empty")).toContain("Belum ada barang");
  // butuh izin membuat pemasok → bilah + tombol mati
  await klik(q("bmm-impor-back"));
  expect(teks("bmm-impor-file-name")).toContain("Opname_Woven_4.xlsx");   // berkas tetap terpilih
  const izin = { ...PRATINJAU, pemasok: PRATINJAU.pemasok.map((p) => (p.nama === "GISTEX" ? { ...p, butuh_izin: true } : p)) };
  mockPost.mockImplementationOnce(rutePreview(izin));
  await klik(q("bmm-impor-periksa"));
  expect(teks("bmm-impor-butuh-izin")).toContain("belum berizin");
  expect(teks("bmm-impor-pemasok-1-izin")).toBe("Butuh izin");
  expect(q("bmm-impor-confirm").disabled).toBe(true);
  expect(teks("bmm-impor-why")).toContain("butuh izin");
});

test("Unduh templat: berkas .xlsx lewat axios (nama dari Content-Disposition); galat blob jadi kalimat", async () => {
  const unduhan = [];
  const asli = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  URL.createObjectURL = jest.fn(() => "blob:templat");
  URL.revokeObjectURL = jest.fn();
  const klikA = jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () { unduhan.push(this.download); });
  try {
    rute({
      "/api/inventory/manual-receipts": () => ok(KOSONG),
      "/api/inventory/manual-receipts/import/template": () => ok(new Blob(["xlsx"]),
        { "content-disposition": "attachment; filename=\"Templat_BMM_Opname.xlsx\"" }),
    });
    await mount(<ManualReceiptList user={USER} selectedEntity="ent_ksc" warehouses={WH} products={[]} />);
    await klik(q("bmm-import-template"));
    const panggil = mockGet.mock.calls.find(([u]) => u === "/api/inventory/manual-receipts/import/template");
    expect(panggil[1]).toMatchObject({ responseType: "blob" });
    expect(unduhan).toEqual(["Templat_BMM_Opname.xlsx"]);
    // galat berbentuk Blob JSON → kalimat server
    rute({
      "/api/inventory/manual-receipts": () => ok(KOSONG),
      "/api/inventory/manual-receipts/import/template": () => Promise.reject(Object.assign(new Error("HTTP 403"), {
        response: { status: 403, data: new Blob([JSON.stringify({ detail: { code: "X", message: "Templat hanya untuk admin gudang." } })],
          { type: "application/json" }) } })),
    });
    await klik(q("bmm-import-template"));
    await act(async () => { await new Promise((r) => { setTimeout(r, 30); }); });   // FileReader membaca Blob galat
    await flush();
    expect(teks("bmm-import-template-error")).toContain("Templat hanya untuk admin gudang.");
    expect(teks("bmm-import-template-error")).not.toContain("[object");
    // tautan yang sama di langkah 1 pop-up
    await klik(q("bmm-import"));
    expect(teks("bmm-impor-template")).toBe("Unduh templat");
  } finally {
    klikA.mockRestore();
    URL.createObjectURL = asli.create;
    URL.revokeObjectURL = asli.revoke;
  }
});

test("pembantu: pemasok baru per nama, kode awal, periksa kode, kode tampil, peta galat kode", () => {
  expect(rapikanKode(" ab-c9 ")).toBe("ABC");
  const baru = pemasokBaru({ pemasok: [
    { nama: "SURITEX", pt: "ent_a", status: "baru", kode_usulan: "SRT" },
    { nama: "SURITEX", pt: "ent_b", status: "baru", kode_usulan: "SRT", butuh_izin: true },
    { nama: "LAMA", pt: "ent_a", status: "ada", kode_singkat: "LMA" },
  ] });
  expect(baru).toEqual([{ nama: "SURITEX", pt: ["ent_a", "ent_b"], kode_usulan: "SRT", butuh_izin: true }]);
  expect(kodeAwal(baru)).toEqual({ SURITEX: "SRT" });
  expect(kodeAwal(baru, { SURITEX: "sux" })).toEqual({ SURITEX: "SUX" });
  expect(periksaKode("A", "")).toMatch(/Wajib/);
  expect(periksaKode("A", "AB")).toMatch(/tepat 3/);
  expect(periksaKode("A", "ABC", { kodeBaru: { A: "ABC", B: "ABC" } })).toMatch(/pemasok baru B/);
  expect(periksaKode("A", "LMA", { pemasokAda: [{ nama: "LAMA", kode_singkat: "LMA" }] })).toMatch(/LAMA/);
  expect(periksaKode("lama", "LMA", { pemasokAda: [{ nama: "LAMA", kode_singkat: "LMA" }] })).toBe("");   // salinan grup
  expect(tampilKode("KODE-PASTI", "X-???", "SRT")).toEqual({ teks: "KODE-PASTI", perkiraan: false });
  expect(tampilKode(null, "X-???-001", "SRT")).toEqual({ teks: "X-SRT-001", perkiraan: true });
  expect(tampilKode(null, "X-???-001", "S")).toEqual({ teks: "X-???-001", perkiraan: true });
  const dua = [{ nama: "SURITEX" }, { nama: "GISTEX" }];
  const kode = { SURITEX: "SRT", GISTEX: "GST" };
  expect(galatKodePerPemasok({ code: "KODE_SUDAH_DIPAKAI", message: "m", pemasok: ["GISTEX"] }, dua, kode)).toEqual({ GISTEX: "m" });
  expect(galatKodePerPemasok({ code: "KODE_PEMASOK_TIDAK_SAH", message: "m", pemasok: { SURITEX: "salah" } }, dua, kode))
    .toEqual({ SURITEX: "salah" });
  expect(galatKodePerPemasok({ code: "KODE_SUDAH_DIPAKAI", message: "m", kode: "srt" }, dua, kode)).toEqual({ SURITEX: "m" });
  expect(galatKodePerPemasok("Kode “GST” sudah dipakai.", dua, kode)).toEqual({ GISTEX: "Kode “GST” sudah dipakai." });
  expect(galatKodePerPemasok({ code: "KODE_PEMASOK_WAJIB", message: "wajib" }, dua, { SURITEX: "SRT", GISTEX: "" }))
    .toEqual({ GISTEX: "wajib" });
  expect(galatKodePerPemasok({ code: "LAIN", message: "tidak terkait" }, dua, kode)).toEqual({});
});
