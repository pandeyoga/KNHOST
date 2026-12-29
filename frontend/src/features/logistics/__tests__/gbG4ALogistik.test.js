// G4-A — layar logistik: papan rencana kirim, penetapan final, perjalanan, dan ongkir.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RencanaKirimPanel from "../rencana/RencanaKirimPanel";
import TetapkanKiriman from "../rencana/TetapkanKiriman";
import PerjalananForm from "../rencana/PerjalananForm";
import PerjalananRinci from "../rencana/PerjalananRinci";
import { belumDimuat, isiPengiriman, suratMuatan } from "../rencana/berangkat";
import SiapDimuat from "../SiapDimuat";
import OngkirForm, { bagiOngkir } from "../rencana/OngkirForm";
import OngkirRinci from "../rencana/OngkirRinci";
import DaftarAmbil from "../rencana/DaftarAmbil";
import DeliveryDetailModal from "../DeliveryDetailModal";
import { setAccessContext } from "../../../config/roles";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, rememberDocEntities: () => {}, docEntityOf: () => "" }));
jest.mock("../../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (props) => <input data-testid={props["data-testid"]} value={props.value || ""} onChange={(e) => props.onChange(e.target.value)} /> }));
jest.mock("../../documents/DocumentActionsBar", () => (p) => <i data-testid={`cetak-${p.docType}-${p.sourceId}`} />);
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../components/CashAccountField", () => ({ __esModule: true, cashAccountBlocked: () => false, default: () => null }));
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askReason: jest.fn(), askConfirm: jest.fn() }));
jest.mock("../DeliveryPhoto", () => () => null);
jest.mock("../PositionMap", () => () => null);
jest.mock("../ManifestPanel", () => () => null);
const axios = require("../../../services/apiClient").default;
const { askReason, askConfirm } = require("../../../services/confirmService");
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = (id) => act(async () => { q(id).click(); });
const ubah = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
let root; let jawab = {};
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await wait(20);
};
beforeEach(() => {
  jest.clearAllMocks();
  jawab = {};
  axios.get.mockImplementation((url) => { const k = Object.keys(jawab).find((x) => String(url).includes(x)); return Promise.resolve({ data: k ? jawab[k] : {}, headers: {} }); });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

const BARIS = { id: "so1:rk1", order_id: "so1", rencana_id: "rk1", order_number: "SO-1", customer_name: "Toko Maju", ke: 1, dari: 1, versi: 3, cara: "kirim", tanggal: "2030-01-02", kota: "Bandung", kurir: { jenis: "armada" },
  kurir_label: "Armada sendiri", keadaan: "rencana", bisa_dimuat: true, baris: [{ line_id: "p1", product_name: "Kain A", unit: "yard", qty: 100 }] };
const RINCI = { ...BARIS, address_id: "a1", alamat_ringkas: "Jl. Braga 1", bisa_diubah: true, ongkir: { ditanggung: "kn" }, riwayat: [],
  alamat_pilihan: [{ id: "a1", label: "Toko", address: "Jl. Braga 1", city: "Bandung" }, { id: "a2", label: "Cabang", address: "Jl. Asia 2", city: "Bandung" }] };

test("papan: pilih kiriman untuk daftar ambil; pengiriman tidak dibuat dari sini; tanpa izin mengatur hanya bisa melihat", async () => {
  jawab["/logistics/rencana"] = { items: [BARIS], total: 1, page: 1, page_size: 25, pilihan: {}, terlambat: 1 };
  await pasang(<RencanaKirimPanel canManage />);
  expect(q("rencana-kirim-bilah").textContent).toMatch(/1 kiriman, 1 terlambat/);
  expect(q("rencana-daftar-ambil").disabled).toBe(true);
  await klik("rencana-pilih-so1:rk1");
  expect(q("rencana-daftar-ambil").textContent).toMatch(/Daftar ambil \(1\)/); expect(q("rencana-daftar-ambil").disabled).toBe(false);
  expect(document.body.textContent).not.toMatch(/Susun perjalanan|Serahkan/);
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(<RencanaKirimPanel />);
  expect(q("rencana-daftar-ambil")).toBeNull(); expect(q("rencana-pilih-so1:rk1")).toBeNull();
});

test("logistik mengubah kirim menjadi ambil sendiri: alasan wajib dan ikut terkirim", async () => {
  jawab["/logistics/rencana/so1/rk1"] = RINCI;
  jawab["/warehouse-sites"] = { sites: [{ id: "s1", name: "Soreang", city: "Bandung", is_active: true }] };
  axios.post.mockResolvedValue({ data: {} });
  const simpan = jest.fn();
  await pasang(<TetapkanKiriman baris={BARIS} canManage onClose={() => {}} onSaved={simpan} />);
  expect(q("tetapkan-alasan")).toBeNull();                       // sama dengan rencana sales: tanpa alasan
  await ubah("tetapkan-cara", "ambil");
  expect(q("tetapkan-kurang").textContent).toMatch(/Isi tempat dan tanggal ambilnya|Isi alasan/);
  if (q("tetapkan-tempat")?.tagName === "SELECT") await ubah("tetapkan-tempat", "s1");
  await ubah("tetapkan-alasan", "Toko mau ambil sendiri");
  await klik("tetapkan-kiriman-submit");
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/rencana/so1/rk1/tetapkan", expect.objectContaining({ versi: 3, cara: "ambil", lokasi_ambil: "s1", address_id: null, alasan: "Toko mau ambil sendiri" }));
  expect(simpan).toHaveBeenCalled();
});

// Kiriman di Siap dimuat seperti jawaban server: rollnya sudah ada, jadi yang dipilih roll, bukan jumlah.
const ROL = (n) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, product_id: "p1", product_name: "Kain A", lot: "", panjang: 30, satuan: "yard", asal: "Gudang Woven" });
const SIAP = { kunci: "so1:rk1", order_id: "so1", rencana_id: "rk1", versi: 3, order_number: "SO-1", customer_name: "Toko Maju", entity_name: "KSC", kota: "Bandung", tujuan: "Jl. Braga 1", tanggal: "2030-01-02", cara: "kirim", kurir: { jenis: "armada", sebutan: "Armada sendiri" },
  asal: [{ warehouse_id: "w1", gudang: "Gudang Woven", total: 2, tiba: 2, dibawa: 0, belum: 0 }, { warehouse_id: "w2", gudang: "Gudang Knitting", total: 3, tiba: 1, dibawa: 0, belum: 2 }], lengkap: false, ditunggu: "2 roll dari Gudang Knitting",
  siap: { roll: 3, jumlah: [{ qty: 90, unit: "yard" }] }, rolls: [ROL(1), ROL(2), ROL(3)], boleh: true, tahan: null, surat_lama: null };
const layarLebar = () => { window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }); };

test("Siap dimuat: yang ditunggu disebut per gudang, dikirim dulu yang sudah ada, dan sebagian rollnya bisa dipilih", async () => {
  layarLebar();
  jawab["/logistics/siap-dimuat"] = { tempat: [{ warehouse_id: "w9", gudang: "Gudang Transit", lewat_gerbang: false, kiriman: [SIAP] }] };
  jawab["/logistics/kendaraan"] = [{ id: "v1", plate: "D 1 AB", status: "available" }];
  jawab["/logistics/drivers"] = [{ id: "u1", name: "Pak Asep" }];
  axios.post.mockResolvedValue({ data: { id: "pjl9", number: "JLN-1" } });
  setAccessContext({ role: "logistik_uji", permissions: { wms: ["view", "update"], logistics: ["view", "manage", "update"] } });
  const buka = jest.fn();
  await pasang(<SiapDimuat canManage onBuka={buka} />); await wait(20);
  expect(q("siap-so1:rk1").textContent).toMatch(/Dari Gudang Woven2 dari 2 roll.*Dari Gudang Knitting1 dari 3 roll.*Menunggu 2 roll dari Gudang Knitting/);
  await klik("siap-dulu-so1:rk1"); await wait(20);
  await ubah("perjalanan-kendaraan", "v1"); await ubah("perjalanan-sopir", "u1");
  await klik("perjalanan-muatan-1-roll"); await act(async () => { q("pilih-roll-daftar-centang-RL-3").click(); }); await klik("pilih-roll-simpan");
  expect(q("perjalanan-muatan-1").textContent).toMatch(/2 roll, 60 yard/);
  await klik("siap-buat"); await wait(20);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan", expect.objectContaining({ warehouse_id: "w9", mode: "own_fleet", vehicle_id: "v1", driver_user_id: "u1", tanggal: "2030-01-02",
    muatan: [{ order_id: "so1", rencana_id: "rk1", versi: 3, roll_ids: ["r1", "r2"] }] }));
  expect(buka).toHaveBeenCalledWith("pjl9");
  setAccessContext(null);
});

test("perjalanan hanya menjemput retur: tanpa kiriman, armada sendiri, retur yang dicentang ikut terkirim", async () => {
  jawab["/logistics/kendaraan"] = [{ id: "v1", plate: "D 1 AB", status: "available" }];
  jawab["/logistics/drivers"] = [{ id: "u1", name: "Pak Asep" }];
  jawab["/logistics/retur-jemput"] = [{ return_id: "ret1", return_number: "RET-1", customer_name: "Toko Retur", alamat: "Jl. Riau 3", barang: [] }];
  axios.post.mockResolvedValue({ data: { number: "JLN-2" } });
  await pasang(<PerjalananForm kiriman={[]} onClose={() => {}} onSaved={() => {}} />);
  await ubah("perjalanan-tanggal", "2030-01-02"); await ubah("perjalanan-kendaraan", "v1"); await ubah("perjalanan-sopir", "u1");
  expect(q("perjalanan-form-submit").disabled).toBe(true);
  await klik("perjalanan-jemput-ret1"); await klik("perjalanan-form-submit");
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan", expect.objectContaining({ vehicle_id: "v1", muatan: [], jemput: ["ret1"] }));
});

const PERJALANAN = { id: "pjl1", number: "JLN-1", status: "disusun", mode: "own_fleet", tanggal: "2030-01-02", armada: "D 1 AB", vehicle_plate: "D 1 AB", driver_name: "Pak Asep", driver_user_id: "u1", entity_ids: ["ent_ksc", "ent_kanda"],
  photos: [], pengiriman: [], tombol: { aksi: "berangkat", label: "Berangkat", boleh: false, sebab: "Ambil foto muatnya dulu." }, versi: 2, muatan: [{ id: "m1", urut: 1, ada: true, order_id: "so1", order_number: "SO-1", customer_name: "Toko Maju", keadaan: "sj", entity_id: "ent_ksc", barang: [],
    surat: { nomor: "SJ-1", berlaku: true, roll: 2, jumlah: [] }, surat_jalan: [{ id: "sh1", shipment_no: "SJ-1", qty_text: "60 yard", qty_rolls: 2, bisa_dibatalkan: true, barang: [{ product_name: "Kain A", qty: 60, unit: "yard" }] }] }] };
const LOGISTIK = { id: "u9", permissions: { logistics: ["view", "manage", "update"], wms: ["update"], expense_bill: ["create"], petty_expense: ["create"], finance_amendment: ["review_credit_note"] } };

test("perjalanan: surat jalan per armada, surat rekap, dan batal surat jalan beralasan", async () => {
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, gudang_asal: "Gudang Kopo A" };
  axios.post.mockResolvedValue({ data: {} }); askReason.mockResolvedValue("Barang salah muat");
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />);
  expect(q("rinci-sj-sh1").textContent).toMatch(/SJ-1, 60 yard, 2 roll/);
  expect(q("perjalanan-gudang").textContent).toMatch(/Gudang Kopo A/);
  expect(q("cetak-shipment-sh1")).not.toBeNull(); expect(q("cetak-trip_recap-pjl1")).not.toBeNull();
  expect(q("perjalanan-foto")).not.toBeNull(); expect(q("perjalanan-berangkat").disabled).toBe(true);      // foto muat dulu
  await klik("rinci-sj-batal-sh1");
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/surat-jalan/sh1/batal", { alasan: "Barang salah muat" });
});

test("ongkir dibagi sebanding barang sampai rupiah dan jumlahnya harus pas", async () => {
  expect(bagiOngkir(100000, [{ qty: 1 }, { qty: 1 }, { qty: 1 }])).toEqual([33334, 33333, 33333]);
  expect(bagiOngkir(300000, [{ qty: 50 }, { qty: 100 }])).toEqual([100000, 200000]);
  jawab["/logistics/ongkir/rancang"] = { sumber: { number: "JLN-1", pengangkut: "JNE" }, amount: 0, baris: [
    { id: "b1", order_number: "SO-1", customer_name: "Toko Maju", shipment_nos: ["SJ-1"], qty: 50, amount: 0, ditanggung: "kn" }, { id: "b2", order_number: "SO-2", customer_name: "Toko Dua", shipment_nos: ["SJ-2"], qty: 100, amount: 0, ditanggung: "pelanggan" }] };
  axios.post.mockResolvedValue({ data: [] });
  await pasang(<OngkirForm sumber={{ jenis: "perjalanan", id: "pjl1", number: "JLN-1" }} onClose={() => {}} onSaved={() => {}} />);
  await ubah("ongkir-total", "300000");
  await ubah("ongkir-bagian-SO-1", "90000");
  expect(q("ongkir-selisih").textContent).toMatch(/10\.000 belum dibagi/); expect(q("ongkir-form-submit").disabled).toBe(true);
  await ubah("ongkir-bagian-SO-1", "100000");
  await klik("ongkir-form-submit");
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/ongkir", expect.objectContaining({ jenis: "perjalanan", sumber_id: "pjl1", amount: 300000,
    bagi: [{ id: "b1", amount: 100000, ditanggung: "kn" }, { id: "b2", amount: 200000, ditanggung: "pelanggan" }] }));
});

const ONGKIR = { id: "okr1", entity_id: "ent_ksc", entity_name: "KSC", status: "dicatat", mode: "expedition", amount: 120000, tanggal: "2030-01-02", pengangkut: "JNE", sumber: { number: "JLN-1" }, bukti: [], dokumen: [], dokumen_aktif: null,
  perlu_dokumen: true, perlu_tagih: true, tagih_aktif: false, rincian: [{ id: "b1", order_number: "SO-1", customer_name: "Toko Maju", shipment_nos: ["SJ-1"], amount: 120000, ditanggung: "pelanggan", nota: null }] };

test("ongkir: penagihan ke pelanggan hanya bila PT menyalakannya, dan menyebut masuk faktur atau nota tersendiri", async () => {
  jawab["/logistics/ongkir/okr1"] = ONGKIR;
  await pasang(<OngkirRinci id="okr1" currentUser={LOGISTIK} onClose={() => {}} />);
  expect(q("ongkir-tagih-mati").textContent).toMatch(/belum dinyalakan untuk KSC/); expect(q("ongkir-tagihkan-SO-1")).toBeNull();
  expect(q("ongkir-buat-tagihan")).not.toBeNull(); expect(q("ongkir-buat-kas")).not.toBeNull();
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/logistics/ongkir/okr1"] = { ...ONGKIR, tagih_aktif: true };
  axios.post.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/rancang") ? { net: 120000, ppn: 0, gross: 120000, di_faktur: false, sebab_nota: "Pesanan ini sudah dibayar" } : { ...ONGKIR, perlu_tagih: false } }));
  await pasang(<OngkirRinci id="okr1" currentUser={LOGISTIK} onClose={() => {}} />);
  await klik("ongkir-tagihkan-SO-1"); await wait(350);
  expect(q("ongkir-tagih-cara").textContent).toMatch(/Pesanan ini sudah dibayar, jadi ongkirnya menjadi nota tersendiri/);
  await klik("ongkir-tagih-submit");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/ongkir/okr1/tagih", { baris_id: "b1", amount: 120000 });
});

// Putaran 2 — truk tidak terkunci, gagal kirim bisa ganti truk, kurang muat disebut, tab lama dilebur ke papan.
const DAFTAR = { orders: [{ order_id: "so1" }, { order_id: "so2" }], lain: 0, warehouses: [{ warehouse_id: "w1", warehouse_name: "Gudang Satu", roll_count: 2, picked_count: 1,
  rolls: [{ roll_id: "r1", roll_no: "R-1", bin: "A-01", product_name: "Kain A", order_number: "SO-1", customer_name: "Toko Maju", length: 25, unit: "yard", picked: true },
    { roll_id: "r2", roll_no: "R-2", bin: "A-02", product_name: "Kain A", order_number: "SO-2", customer_name: "Toko Dua", length: 30, unit: "yard", potong: true, picked: false }], tanpa_roll: [] }] };
const CEK = { ready: false, rows: [{ order_id: "so1", order_number: "SO-1", customer_name: "Toko Maju", rencana_id: "rk1", warehouse_id: "w1", warehouse_name: "Gudang Satu", ready: true, reason: "", butuh: 25, diambil: 25, unit: "yard" },
  { order_id: "so2", order_number: "SO-2", customer_name: "Toko Dua", rencana_id: "rk2", warehouse_id: "w1", warehouse_name: "Gudang Satu", ready: false, reason: "Barangnya belum selesai diambil.", butuh: 30, diambil: 0, unit: "yard" }] };

test("papan: daftar ambil gabungan beberapa pesanan dan sebab yang belum siap; ambil sendiri ikut daftar ambil", async () => {
  const ambil = { ...BARIS, id: "so2:rk2", order_id: "so2", rencana_id: "rk2", order_number: "SO-2", customer_name: "Toko Dua", cara: "ambil", keadaan: "disiapkan", bisa_dimuat: false };
  const siap = { ...ambil, id: "so3:rk3", order_id: "so3", rencana_id: "rk3", order_number: "SO-3", keadaan: "siap" };
  jawab["/logistics/rencana"] = { items: [{ ...BARIS, sample: true, sisa: true }, ambil, siap], total: 3, page: 1, page_size: 25, pilihan: {}, terlambat: 0 };
  axios.post.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/check") ? CEK : DAFTAR }));
  await pasang(<RencanaKirimPanel canManage />);
  expect(document.body.textContent).toMatch(/Sample/); expect(document.body.textContent).toMatch(/Sisa yang belum berangkat/);
  await klik("rencana-pilih-so2:rk2");
  expect(q("rencana-daftar-ambil").textContent).toMatch(/Daftar ambil \(1\)/);
  await klik("rencana-pilih-so1:rk1");
  await klik("rencana-daftar-ambil"); await wait(20);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/trip/picking-list", { kiriman: [{ order_id: "so2", rencana_id: "rk2" }, { order_id: "so1", rencana_id: "rk1" }] });
  expect(q("daftar-ambil-gudang-w1").textContent).toMatch(/1 dari 2 roll sudah diambil/);
  expect(q("daftar-ambil-roll-w1").textContent).toMatch(/A-02/); expect(q("daftar-ambil-roll-w1").textContent).toMatch(/\(potong\)/);
  expect(q("daftar-ambil-siap-so2-w1").textContent).toMatch(/Belum siap.*Barangnya belum selesai diambil/);
});

test("kurang muat: disebut barang dan rollnya, berangkat sesudah dikonfirmasi, batal = tidak berangkat", async () => {
  const kurang = [{ order_id: "so1", product_id: "p1", customer_name: "Toko Maju", product_name: "Kain A", qty: 50, unit: "kg", rolls: [{ roll_no: "R-9", diambil: false }] }];
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, photos: [{ id: "f1" }], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" }, muatan: [{ ...PERJALANAN.muatan[0], kurang }] };
  axios.post.mockImplementation((url, isi) => (isi?.setuju_kurang ? Promise.resolve({ data: {} })
    : Promise.reject({ response: { status: 409, data: { detail: { code: "KURANG_MUAT", message: "Muatan kurang", kurang } } } })));
  askConfirm.mockResolvedValueOnce(true).mockResolvedValueOnce(false).mockResolvedValue(true);      // berangkat? ya, kurang? muat dulu; lalu ya dan ya
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />);
  expect(q("rinci-kurang-1").textContent).toMatch(/Belum dimuat.*Kain A 50 kg.*roll R-9 \(belum diambil\)/);
  await klik("perjalanan-berangkat"); await wait(20);
  expect(askConfirm).toHaveBeenCalledWith(expect.objectContaining({ confirmLabel: "Tetap berangkat" }));
  expect(axios.post).toHaveBeenCalledTimes(1); expect(q("perjalanan-rinci-galat")).toBeNull();
  await klik("perjalanan-berangkat"); await wait(20);
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/perjalanan/pjl1/berangkat", { tahap: "berangkat", setuju_kurang: true });
});

test("kiriman yang ditahan dikeluarkan dari truk dengan alasan; yang suratnya sudah berlaku tidak", async () => {
  const siap = { surat_jalan: [], surat: { nomor: "SJ-2", berlaku: false, roll: 1, jumlah: [] }, rolls: [ROL(9)] };
  const ditahan = { id: "m2", urut: 2, ada: true, order_id: "so2", rencana_id: "rk2", versi: 4, order_number: "SO-2", customer_name: "Toko Dua", entity_id: "ent_ksc", barang: [], ...siap };
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, photos: [{ id: "f1" }], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" }, muatan: [PERJALANAN.muatan[0], ditahan] };
  const sebab = "Tagihannya lewat 21 hari dari jatuh tempo.";
  axios.post.mockImplementation((url) => (url.endsWith("/berangkat") ? Promise.reject({ response: { status: 409, data: { detail: { code: "KIRIMAN_DITAHAN", message: "Satu kiriman ditahan.", muatan: [{ muatan_id: "m2", order_number: "SO-2", sebab }] } } } }) : Promise.resolve({ data: {} })));
  askConfirm.mockResolvedValue(true); askReason.mockResolvedValue("Tagihannya belum dibayar");
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  expect(q("rinci-keluarkan-1")).toBeNull();                      // yang sudah bersurat jalan tidak dikeluarkan begitu saja
  await klik("perjalanan-berangkat"); await wait(20);
  expect(q("perjalanan-ditahan").textContent).toContain(`SO-2 ditahan. ${sebab}`);
  await klik("perjalanan-keluarkan-2"); await wait(20);
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/perjalanan/pjl1/muatan/m2/keluarkan", { alasan: "Tagihannya belum dibayar" });
});

test("gudang bergerbang: surat jalan diterbitkan dulu, baru truknya berangkat", async () => {
  const muatan = [{ ...PERJALANAN.muatan[0], surat_jalan: [], surat: { nomor: "SJ-1", berlaku: false, roll: 2, jumlah: [] }, rolls: [{ ...ROL(1), dimuat: true }, { ...ROL(2), dimuat: true }] }];
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, lewat_gerbang: true, muatan, tombol: { aksi: "surat_jalan", label: "Terbitkan surat jalan", boleh: true, sebab: "" } };
  axios.post.mockResolvedValue({ data: {} }); askConfirm.mockResolvedValue(true);
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  expect(q("rinci-surat-1").textContent).toMatch(/SJ-1.*Berlaku sesudah diterbitkan.*2 roll/); await klik("rinci-lihat-roll-1"); expect(q("rinci-roll-1").textContent).toMatch(/RL-1.*RL-2/);
  expect(q("perjalanan-berangkat").textContent).toBe("Terbitkan surat jalan"); expect(q("perjalanan-foto")).toBeNull();
  await klik("perjalanan-berangkat"); await wait(20);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan/pjl1/berangkat", { tahap: "surat_jalan", setuju_kurang: false, roll_ids: ["r1", "r2"] });      // roll yang tampil
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/logistics/perjalanan/pjl1"] = { ...jawab["/logistics/perjalanan/pjl1"], photos: [{ id: "f1" }], muatan: [{ ...muatan[0], surat: { ...muatan[0].surat, berlaku: true } }], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" } };
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  await klik("perjalanan-berangkat"); await wait(20);
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/perjalanan/pjl1/berangkat", { tahap: "berangkat", setuju_kurang: false });      // suratnya sudah berlaku: rollnya sudah keluar dari daftar muat
});

/** Bentuk server (`perjalanan_service.rinci`): yang dikirim ulang ada di `surat_jalan`, yang baru di `surat`, dan `kurang` belum tahu roll barunya sudah dipilih. */
const ULANG_DAN_BARU = { ...PERJALANAN.muatan[0], surat_ulang: ["SJ-41"], surat: { nomor: "SJ-50", berlaku: false, roll: 1, jumlah: [{ qty: 30, unit: "yard" }] }, rolls: [{ ...ROL(3), dimuat: true }],
  surat_jalan: [{ id: "sh41", shipment_no: "SJ-41", qty_text: "60 yard", qty_rolls: 2, dikirim_ulang: true, barang: [{ product_name: "Kain A", qty: 60, unit: "yard" }] }],
  kurang: [{ product_id: "p1", product_name: "Kain A", qty: 30, unit: "yard", rolls: [{ roll_no: "RL-3", diambil: true, panjang: 30 }] }] };

test("yang gagal dikirim ulang bersama barang baru: dua surat jalan tampil dan ditandai, jumlahnya benar, dan roll yang sudah dipilih bukan belum dimuat", async () => {
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, photos: [{ id: "f1" }], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" }, muatan: [ULANG_DAN_BARU] };
  askConfirm.mockResolvedValue(false);
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  expect(q("perjalanan-gudang").textContent).toContain("2 surat jalan, 3 roll");
  expect(q("rinci-sj-sh41").textContent).toMatch(/SJ-41, 60 yard, 2 roll.*Dikirim ulang/); expect(q("rinci-surat-1").textContent).toMatch(/SJ-50.*Barang baru.*1 roll/);
  expect(q("rinci-cetak-1") || q("rinci-lihat-roll-1")).not.toBeNull(); expect(q("rinci-kurang-1")).toBeNull();
  await klik("perjalanan-berangkat"); await wait(20);
  expect(askConfirm.mock.calls.at(-1)[0].message).toBe("2 surat jalan, 3 roll. Barang yang baru keluar dari stok dan penjualannya dicatat hari ini. Yang dikirim ulang sudah tercatat.");
});

test("belum dimuat: dikurangi roll yang sudah dipilih untuk surat barunya; surat yang sudah berlaku tidak dihitung dua kali", () => {
  const [a] = belumDimuat({ ...ULANG_DAN_BARU, kurang: [{ ...ULANG_DAN_BARU.kurang[0], qty: 80, rolls: [{ roll_no: "RL-3" }, { roll_no: "RL-4" }] }] });
  expect([a.qty, a.rolls.map((r) => r.roll_no)]).toEqual([50, ["RL-4"]]);
  expect(belumDimuat({ ...PERJALANAN.muatan[0], kurang: ULANG_DAN_BARU.kurang })).toHaveLength(1);
  const berlaku = { ...ULANG_DAN_BARU, surat: { ...ULANG_DAN_BARU.surat, berlaku: true }, surat_jalan: [...ULANG_DAN_BARU.surat_jalan, { id: "sh50", shipment_no: "SJ-50", qty_rolls: 1 }] };
  expect(suratMuatan(berlaku).siap).toBeNull(); expect(isiPengiriman({ muatan: [berlaku] })).toBe("2 surat jalan, 3 roll");
});

test("dibawa lagi saja, tanpa barang baru: satu surat jalan dan tidak dikatakan keluar dari stok lagi", async () => {
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, photos: [{ id: "f1" }], tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" }, muatan: [{ ...ULANG_DAN_BARU, surat: null, rolls: [], kurang: [] }] };
  askConfirm.mockResolvedValue(false);
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  expect(q("rinci-surat-1")).toBeNull(); expect(q("rinci-muatan-1").textContent).not.toContain("Rollnya belum dipilih");
  await klik("perjalanan-berangkat"); await wait(20);
  expect(askConfirm.mock.calls.at(-1)[0].message).toBe("1 surat jalan, 2 roll. Surat jalannya sudah berlaku.");
});

test("truk sewaan dan sopir tanpa akun cukup diketik", async () => {
  jawab["/logistics/kendaraan"] = [{ id: "v1", plate: "D 1 AB", status: "available" }]; jawab["/logistics/drivers"] = [{ id: "u1", name: "Pak Asep" }];
  axios.post.mockResolvedValue({ data: { number: "JLN-1" } });
  await pasang(<PerjalananForm kiriman={[BARIS]} onClose={() => {}} onSaved={() => {}} />);
  await ubah("perjalanan-plat", "D 9 ZZ"); await ubah("perjalanan-nama-sopir", "Pak Ujang");
  expect(document.body.textContent.match(/tidak muncul di HP sopirnya/g)).toHaveLength(1);
  await klik("perjalanan-form-submit");
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan", expect.objectContaining({ vehicle_id: "", vehicle_plate: "D 9 ZZ", driver_user_id: "", driver_name: "Pak Ujang" }));
});

test("gagal kirim: dibawa truk lain dengan surat jalan yang sama, atau surat jalannya dibatalkan", async () => {
  jawab["/logistics/kendaraan"] = [{ id: "v2", plate: "D 2 CD", status: "available" }]; jawab["/logistics/drivers"] = [{ id: "u2", name: "Pak Budi" }];
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, status: "selesai", warehouse_id: "w9", tombol: {}, muatan: [{ ...PERJALANAN.muatan[0], rencana_id: "rk1", versi: 5, keadaan: "gagal", hasil: { keadaan: "gagal", alasan: "Toko tutup", lanjutan: "" },
    barang: [{ line_id: "p1", product_name: "Kain A", qty: 60, unit: "yard" }], surat_jalan: [{ ...PERJALANAN.muatan[0].surat_jalan[0], bisa_dibatalkan: true }] }] };
  axios.post.mockResolvedValue({ data: { number: "JLN-2" } }); askReason.mockResolvedValue("Kembali ke gudang");
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />);
  expect(q("rinci-gagal-1").textContent).toMatch(/Toko tutup/); expect(q("rinci-sj-batal-sh1")).not.toBeNull();
  await klik("rinci-ulang-tombol-1"); await wait(20);
  expect(q("perjalanan-form")).not.toBeNull(); expect(q("perjalanan-muatan-1-roll")).toBeNull();      // surat lamanya dibawa utuh
  await ubah("perjalanan-tanggal", "2030-01-03"); await ubah("perjalanan-kendaraan", "v2"); await ubah("perjalanan-sopir", "u2");
  await klik("perjalanan-form-submit"); await wait(20);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan", expect.objectContaining({ warehouse_id: "w9", vehicle_id: "v2", alasan: "Kirim ulang: Toko tutup", muatan: [{ order_id: "so1", rencana_id: "rk1", versi: 5 }] }));
});

test("diambil pelanggan: pengirimannya memegang kode, dan menyerahkannya dengan mencocokkan kode itu", async () => {
  jawab["/logistics/perjalanan/pjl1"] = { ...PERJALANAN, mode: "diambil", kode_ambil: "AB12CD", muatan: [{ ...PERJALANAN.muatan[0], surat_jalan: [], surat: { nomor: "SJ-1", berlaku: false, roll: 2, jumlah: [] }, rolls: [ROL(1), ROL(2)] }],
    tombol: { aksi: "serahkan", label: "Serahkan", boleh: true, sebab: "" } };
  axios.post.mockResolvedValue({ data: {} }); askConfirm.mockResolvedValue(true);
  await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />); await wait(20);
  expect(q("pickup-code").textContent).toBe("AB12CD"); expect(q("perjalanan-berangkat")).toBeNull();
  await ubah("pickup-input-code", "AB12CD"); await ubah("pickup-input-name", "Ibu Sari"); await klik("pickup-submit"); await wait(20);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/perjalanan/pjl1/serahkan", { kode: "AB12CD", nama_pengambil: "Ibu Sari", no_identitas: "", catatan: "", tahap: "serahkan" });
});

test("truk yang gagal kirim tetap bisa dicatat ongkirnya sesudah surat jalannya dibatalkan", async () => {
  const gagal = { ...PERJALANAN, status: "selesai", tombol: {}, muatan: [{ ...PERJALANAN.muatan[0], keadaan: "gagal", surat_jalan: [] }] };
  for (const bisa of [true, false]) {
    jawab["/logistics/perjalanan/pjl1"] = { ...gagal, bisa_catat_ongkir: bisa };
    await pasang(<PerjalananRinci id="pjl1" currentUser={LOGISTIK} canManage canUpdate onClose={() => {}} />);
    if (bisa) { await klik("perjalanan-menu"); expect(q("perjalanan-ongkir")).not.toBeNull(); } else expect(q("perjalanan-menu")).toBeNull();
    act(() => root.unmount()); document.body.innerHTML = "";
  }
});

test("papan: kiriman gagal menyebut jumlah yang gagal, dan yang belum pernah berangkat dipisah", async () => {
  const b = BARIS.baris[0];
  jawab["/logistics/rencana"] = { items: [{ ...BARIS, keadaan: "gagal", gagal: { baris: [{ ...b, qty: 30.75 }], lain: [{ ...b, qty: 69.25 }] } }], total: 1, page: 1, page_size: 25, pilihan: {} };
  jawab["/logistics/kendaraan"] = []; jawab["/logistics/drivers"] = [];
  await pasang(<RencanaKirimPanel canManage />); await wait(20);
  const isi = q("rencana-tabel").textContent;
  expect(isi).toMatch(/Gagal: 30,75 yard Kain A/); expect(isi).toMatch(/Belum berangkat: 69,25 yard Kain A/); expect(isi).not.toMatch(/100 yard|Kain A 100/);
});

test("daftar ambil menandai roll yang belum bertag", async () => {
  const roll = { bin: "A-01", product_name: "Kain A", order_number: "SO-1", customer_name: "Toko Maju", length: 60, unit: "yard", potong: false, picked: false };
  axios.post.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/check") ? { ready: false, rows: [] } : { orders: [{ order_id: "so1" }], lain: 0, warehouses: [{ warehouse_id: "w1", warehouse_name: "Gudang Kopo A",
    roll_count: 2, picked_count: 1, rolls: [{ ...roll, roll_id: "r1", roll_no: "R-1", tagged: true }, { ...roll, roll_id: "r2", roll_no: "R-2", tagged: false, picked: true }],
    tanpa_roll: [{ order_id: "so1", sku: "KA", product_name: "Kain A", order_number: "SO-1", customer_name: "Toko Maju", qty: 5, unit: "yard" }] }] } }));
  await pasang(<DaftarAmbil kiriman={[{ order_id: "so1", rencana_id: "rk1" }]} onClose={() => {}} />); await wait(20);
  expect(q("daftar-ambil-roll-w1").textContent).toMatch(/R-2/);
  expect([...document.querySelectorAll('[data-testid^="tanpa-tag-"]')].map((x) => x.dataset.testid)).toEqual(["tanpa-tag-r2"]);
  expect(q("tanpa-tag-r2").textContent).toBe("Tanpa tag");
});

test("tagihan ongkir yang terhenti disebut dan diteruskan dengan satu tombol", async () => {
  const nota = { id: "dn1", number: "DN-1", net: 120000, ppn: 0, di_faktur: true };
  for (const [belum, isi] of [["tagih", { baris_id: "b1" }], ["batal", { baris_id: "b1", alasan: "Salah toko" }]]) {
    axios.post.mockClear(); axios.post.mockResolvedValue({ data: ONGKIR });
    jawab["/logistics/ongkir/okr1"] = { ...ONGKIR, tagih_aktif: true, rincian: [{ ...ONGKIR.rincian[0], nota: { ...nota, belum_tuntas: belum, ...(belum === "batal" ? { batal: { alasan: "Salah toko" } } : {}) } }] };
    await pasang(<OngkirRinci id="okr1" currentUser={LOGISTIK} onClose={() => {}} />);
    expect(q("ongkir-rinci-SO-1").textContent).toMatch(belum === "batal" ? /Pembatalannya belum selesai/ : /Tagihannya belum selesai/);
    await klik("ongkir-lanjut-SO-1"); await wait(20);
    expect(axios.post).toHaveBeenCalledWith(`/api/logistics/ongkir/okr1/tagih${belum === "batal" ? "/batal" : ""}`, isi);
    act(() => root.unmount()); document.body.innerHTML = "";
  }
});

// Putaran 4
test("kiriman tanpa perjalanan: ongkirnya dicatat dari rinciannya, hanya oleh yang boleh dan bila memang ada ongkirnya", async () => {
  const kirim = { id: "lg1", number: "LG-1", status: "failed", status_label: "Gagal kirim", mode: "expedition", mode_label: "Ekspedisi", order_id: "so1", order_number: "SO-1", customer_name: "Toko Maju", shipment_nos: ["SJ-1"],
    fail_reason: "Toko tutup", boleh_diurus: true, photos: [], positions: [], timeline: [] };
  const buka = (x, atur) => { jawab["/logistics/deliveries/lg1"] = { ...kirim, ...x }; return pasang(<DeliveryDetailModal id="lg1" canManage={atur} canUpdate canOpenOrder={false} currentUser={LOGISTIK} onClose={() => {}} onChanged={() => {}} />); };
  for (const [bisa, atur] of [[false, true], [true, false]]) {
    await buka({ bisa_catat_ongkir: bisa }, atur); await wait(10);
    expect(q("logistics-detail-status")).not.toBeNull(); expect(q("logistics-ongkir")).toBeNull();
    act(() => root.unmount()); document.body.innerHTML = "";
  }
  jawab["/logistics/ongkir/rancang"] = { sumber: { number: "LG-1", pengangkut: "Dakota" }, amount: 25000, tercatat: [{ id: "okr1", amount: 25000 }], baris: [
    { id: "b1", order_number: "SO-1", customer_name: "Toko Maju", shipment_nos: ["SJ-1"], qty: 50, amount: 25000, ditanggung: "kn" }] };
  axios.post.mockResolvedValue({ data: [] });
  await buka({ bisa_catat_ongkir: true, mode: "self_pickup", status: "completed" }, true); await wait(10);
  await klik("logistics-ongkir"); await wait(20);
  expect(q("ongkir-tercatat").textContent).toMatch(/sudah dicatat Rp\s?25\.000/);
  await klik("ongkir-form-submit"); await wait(10);
  expect(axios.post).toHaveBeenCalledWith("/api/logistics/ongkir", expect.objectContaining({ jenis: "pengiriman", sumber_id: "lg1", amount: 25000 }));
});

test("ongkir pesanan yang dibatalkan tidak bisa ditagihkan; truk yang gagal ditandai", async () => {
  jawab["/logistics/ongkir/okr1"] = { ...ONGKIR, tagih_aktif: true, perlu_tagih: false, rincian: [{ ...ONGKIR.rincian[0], pesanan_batal: true, gagal: true }, { ...ONGKIR.rincian[0], id: "b2", order_number: "SO-2", pesanan_batal: false, gagal: false }] };
  await pasang(<OngkirRinci id="okr1" currentUser={LOGISTIK} onClose={() => {}} />);
  expect(q("ongkir-tagihkan-SO-1")).toBeNull(); expect(q("ongkir-rinci-SO-1").textContent).toMatch(/Gagal kirim.*Pesanannya dibatalkan, jadi ongkirnya menjadi biaya kita/);
  expect(q("ongkir-tagihkan-SO-2")).not.toBeNull(); expect(q("ongkir-rinci-SO-2").textContent).not.toMatch(/Gagal kirim|dibatalkan/);
});
