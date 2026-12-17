// RQC-T11 — layar HP sales: pemeriksaan awal retur qc2 (pindai, kartu roll, batas perkiraan, foto, galat server, sakelar alur).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
// KNSelect (Radix) diganti <select> polos di uji — pola uji layar lain (`rqcWebKirimanNasibKlaim`).
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../sales/mobile/MobileTokoPicker", () => ({ __esModule: true, default: ({ onPick }) => <button data-testid="pilih-toko" onClick={() => onPick({ id: "c2", name: "Toko Sari" })}>pilih</button> }));
jest.mock("../sales/CreateReturnForm", () => ({ __esModule: true, default: () => <div data-testid="form-lama" /> }));
jest.mock("../sales/CreateSpecialOrderForm", () => ({ __esModule: true, default: () => null }));
jest.mock("../sales/mobile/MobileSalesFlows", () => ({ MobileReturnActions: () => null, MobileSpecialOrderDetail: () => null, OdStatus: () => null }));

/* eslint-disable import/first */
import MobileReturnPrecheck from "../sales/mobile/returns/MobileReturnPrecheck";
import { MobileReturns } from "../sales/mobile/MobileSalesNative";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function ketik(el, value) {   // isian terkendali React
  const set = Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set;
  await act(async () => { set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
}
async function pilih(el, value) {   // <select> terkendali React
  const set = Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set;
  await act(async () => { set.call(el, value); el.dispatchEvent(new Event("change", { bubbles: true })); });
}
const klik = (id) => act(async () => { q(id).click(); });

const META = { aktif: true, foto_min: 1, alasan: [{ value: "cacat", label: "Kain cacat", ongkir_ditanggung: "kn" }, { value: "salah", label: "Salah warna", ongkir_ditanggung: "pelanggan" }] };
const R1 = { roll_id: "r1", roll_no: "R1", product_id: "p1", product_name: "Kain Uji RQC", unit: "yard", order_id: "o1", order_number: "KSC/SO-1", shipment_no: "SJ-1", shipped_qty: 80, remaining: 80, grade: "A" };

let root; let host;
function pasang(el) { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); return act(async () => { root.render(el); }); }
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); mockGet.mockReset(); mockPost.mockReset(); });

async function sampaiScan(lookup = () => Promise.resolve({ data: R1 })) {
  mockGet.mockImplementation((url) => (url.includes("precheck/lookup") ? lookup() : Promise.resolve({ data: META })));
  await pasang(<MobileReturnPrecheck meta={META} onBack={() => {}} onDone={() => {}} />);
  await klik("pilih-toko");
}
const cari = async (kode) => { await ketik(q("m-rqc-scan-input"), kode); await klik("m-rqc-scan-go"); await flush(); };

test("pindai kode: kartu roll tampil dengan panjang SJ; pindai sama lagi = sudah dipindai", async () => {
  await sampaiScan();
  await cari("Roll R1");
  const kartu = q("m-rqc-roll-r1");
  expect(kartu.textContent).toContain("Roll R1");
  expect(kartu.textContent).toContain("80 yard di Surat Jalan");
  expect(mockGet.mock.calls.find(([u]) => u.includes("lookup"))[1].params).toEqual({ code: "R1", customer_id: "c2" });   // "Roll " dibuang dari ketikan
  await cari("Roll R1");
  expect(q("m-rqc-scan-msg").textContent).toContain("sudah dipindai");
  expect(document.querySelectorAll('[data-testid^="m-rqc-roll-r"]').length).toBe(1);
});

test("Dipotong pelanggan membuka perkiraan; 90 > 80 = pesan batas dan Ajukan mati", async () => {
  await sampaiScan();
  await cari("R1");
  expect(q("m-rqc-est-r1")).toBeNull();
  await klik("m-rqc-cut-r1");
  expect(q("m-rqc-issues").textContent).toContain("perkiraan panjang sisa belum diisi");
  await ketik(q("m-rqc-est-r1"), "90");
  expect(q("m-rqc-est-error-r1").textContent).toContain("tidak lebih dari 80 yard");
  expect(q("m-rqc-submit").disabled).toBe(true);
  await ketik(q("m-rqc-est-r1"), "60");
  expect(q("m-rqc-est-error-r1")).toBeNull();
});

test("foto 0 dengan foto_min 1: daftar memuat 'foto kurang (ada 0, minimal 1)' dan Ajukan mati", async () => {
  await sampaiScan();
  await cari("R1");
  expect(q("m-rqc-issues").textContent).toContain("Roll R1: foto kurang (ada 0, minimal 1)");
  expect(q("m-rqc-submit").disabled).toBe(true);
});

test("galat server 409 ROLL_BUKAN_PELANGGAN_INI: teks pesan server tampil", async () => {
  const pesan = "Roll RX bukan milik Toko Sari.";
  await sampaiScan(() => Promise.reject({ response: { status: 409, data: { detail: { code: "ROLL_BUKAN_PELANGGAN_INI", message: pesan } } } }));
  await cari("RX");
  expect(q("m-rqc-scan-msg").textContent).toContain(pesan);
  expect(q("m-rqc-roll-r1")).toBeNull();
});

test("lengkap → Ajukan: buat retur, unggah foto per roll (roll_id), ajukan; gagal unggah → ulang tidak membuat retur ganda", async () => {
  await sampaiScan();
  await cari("R1");
  const file = new File(["x"], "f.jpg", { type: "image/jpeg" });
  await act(async () => {
    const inp = q("m-rqc-photo-r1-camera");
    Object.defineProperty(inp, "files", { value: [file], configurable: true });
    inp.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await pilih(q("m-rqc-reason"), "cacat");
  expect(q("m-rqc-submit").disabled).toBe(false);
  let unggah = 0;
  mockPost.mockImplementation((url) => {
    if (url.endsWith("/sales-returns-precheck")) return Promise.resolve({ data: { returns: [{ id: "ret1", number: "RTN-1", order_number: "KSC/SO-1", roll_nos: ["R1"] }] } });
    if (url.endsWith("/attachments")) { unggah += 1; return unggah === 1 ? Promise.reject({ response: { status: 400, data: { detail: "Foto ditolak server." } } }) : Promise.resolve({ data: {} }); }
    return Promise.resolve({ data: {} });
  });
  await klik("m-rqc-submit"); await flush();
  expect(q("m-rqc-error").textContent).toContain("Foto ditolak server.");
  await klik("m-rqc-submit"); await flush();
  const urls = mockPost.mock.calls.map(([u]) => u);
  expect(urls.filter((u) => u.endsWith("/sales-returns-precheck")).length).toBe(1);
  expect(urls).toContain("/api/sales-returns/ret1/submit");
  const fd = mockPost.mock.calls.find(([u]) => u.endsWith("/attachments"))[1];
  expect(fd.get("roll_id")).toBe("r1");
  expect(q("m-rqc-result-ret1").textContent).toContain("RTN-1");
  expect(q("m-rqc-bring-ret1").textContent).toBe("Bawa barang sekarang");
});

test("tempat gudang: hasil menampilkan 'Catat diterima di gudang ini' dan memindai tahap received", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("lookup") ? R1 : url.includes("warehouses") ? [{ id: "GDJ", name: "Gudang Jakarta" }] : META }));
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/sales-returns-precheck") ? { returns: [{ id: "ret1", number: "RTN-1", order_number: "O", roll_nos: ["R1"] }] } : {} }));
  await pasang(<MobileReturnPrecheck meta={{ ...META, foto_min: 0 }} onBack={() => {}} onDone={() => {}} />);
  await klik("pilih-toko"); await klik("m-rqc-place-gudang"); await flush();
  await pilih(q("m-rqc-warehouse"), "GDJ"); await pilih(q("m-rqc-reason"), "cacat");
  await cari("R1");
  await klik("m-rqc-submit"); await flush();
  await klik("m-rqc-received-ret1"); await flush();
  const scan = mockPost.mock.calls.find(([u]) => u.endsWith("/journey/scan"));
  expect(scan[1]).toEqual({ stage: "received", codes: ["R1"], warehouse_id: "GDJ" });
});

test("sakelar alur: meta.aktif=false → 'Buat retur' membuka form lama; aktif → pemeriksaan awal", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("precheck/meta") ? { ...META, aktif: false } : [] }));
  await pasang(<MobileReturns user={{ name: "Ayu" }} />); await flush();
  await klik("m-return-new");
  expect(q("form-lama")).not.toBeNull();
  expect(q("m-rqc-precheck")).toBeNull();
  await act(async () => { root.unmount(); }); host.remove();
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("precheck/meta") ? META : [] }));
  await pasang(<MobileReturns user={{ name: "Ayu" }} />); await flush();
  await klik("m-return-new");
  expect(q("m-rqc-precheck")).not.toBeNull();
  expect(q("form-lama")).toBeNull();
});

test("alasan menyebut penanggung ongkir (KN / pelanggan)", async () => {
  await sampaiScan();
  const teks = [...q("m-rqc-reason").options].map((o) => o.textContent);
  expect(teks).toContain("Kain cacat · Ongkir ditanggung KN");
  expect(teks).toContain("Salah warna · Ongkir ditanggung pelanggan");
});

test("sesudah retur terbuat (unggah gagal), pindai roll lain diabaikan dan tidak menambah kartu", async () => {
  await sampaiScan();
  await cari("R1");
  await pilih(q("m-rqc-reason"), "cacat");
  mockPost.mockImplementation((url) => (url.endsWith("/sales-returns-precheck")
    ? Promise.resolve({ data: { returns: [{ id: "ret1", number: "RTN-1", order_number: "O", roll_nos: ["R1"] }] } })
    : Promise.reject({ response: { status: 400, data: { detail: "Unggah gagal." } } })));
  const file = new File(["x"], "f.jpg", { type: "image/jpeg" });
  await act(async () => { const inp = q("m-rqc-photo-r1-camera"); Object.defineProperty(inp, "files", { value: [file], configurable: true }); inp.dispatchEvent(new Event("change", { bubbles: true })); });
  await klik("m-rqc-submit"); await flush();
  expect(q("m-rqc-error")).not.toBeNull();
  const lookups = mockGet.mock.calls.filter(([u]) => u.includes("lookup")).length;
  expect(q("m-rqc-scan-input").disabled || q("m-rqc-scan-go").disabled).toBe(true);
  await cari("R2");
  expect(mockGet.mock.calls.filter(([u]) => u.includes("lookup")).length).toBe(lookups);
  expect(document.querySelectorAll('[data-testid^="m-rqc-roll-r"]').length).toBe(1);
});
