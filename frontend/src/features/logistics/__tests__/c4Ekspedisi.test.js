// C4 — ekspedisi berbeda dari armada sendiri: layanan per surat jalan, resi menyusul, ditandai sampai tanpa foto, dan tiga penanggung ongkir.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KurirOngkir from "../../pos/kiriman/KurirOngkir";
import DeliveryDetailModal from "../DeliveryDetailModal";
import SiapDimuat from "../SiapDimuat";
import EkspedisiMenunggu from "../rencana/KirimanEkspedisi";
import OngkirForm, { bagiOngkir } from "../rencana/OngkirForm";
import PerjalananRinci from "../rencana/PerjalananRinci";
import { kurirDiganti } from "../../../utils/rencanaKirim";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, rememberDocEntities: () => {}, docEntityOf: () => "" }));
jest.mock("../../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (props) => <input data-testid={props["data-testid"]} value={props.value || ""} onChange={(e) => props.onChange(e.target.value)} /> }));
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../kerja/Obrolan", () => () => null);
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askReason: jest.fn(), askConfirm: jest.fn() }));
jest.mock("../DeliveryPhoto", () => () => null);
jest.mock("../PositionMap", () => () => null);
jest.mock("../ManifestPanel", () => () => null);
const axios = require("../../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms = 20) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await wait(); };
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
  await wait();
};
const EKS = [{ id: "e1", nama: "Ekspedisi Contoh", layanan: [{ nama: "Reguler", perkiraan_hari: "2 sampai 3 hari" }, { nama: "Kilat", perkiraan_hari: "1 hari" }] }, { id: "e2", nama: "Cargo Lain", layanan: [] }];
beforeEach(() => {
  jest.clearAllMocks();
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  jawab = { "/logistics/ekspedisi": { items: EKS } };
  axios.get.mockImplementation((url) => { const k = Object.keys(jawab).find((x) => String(url).includes(x)); return Promise.resolve({ data: k ? jawab[k] : {}, headers: {} }); });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

test("sales: bayar langsung hanya ditawarkan untuk ekspedisi, dan kembali ke perusahaan bila kurirnya diganti", async () => {
  function Uji() {
    const [k, setK] = React.useState({ jenis: "ekspedisi", ekspedisi_id: "e1", layanan: "" });
    const [o, setO] = React.useState({ ditanggung: "kn" });
    return <><KurirOngkir kurir={k} ongkir={o} onKurir={setK} onOngkir={setO} ekspedisi={EKS} testId="k" /><i data-testid="hasil">{JSON.stringify([k.jenis, k.layanan, o.ditanggung])}</i></>;
  }
  await pasang(<Uji />);
  expect(q("k-ongkir").textContent).toMatch(/Pelanggan bayar langsung.*Kita tidak mencatat biaya/);
  expect([...q("k-layanan").options].map((x) => x.textContent)).toEqual(["-", "Reguler, 2 sampai 3 hari", "Kilat, 1 hari"]);
  await ubah("k-layanan", "Kilat"); await klik("k-ongkir-pelanggan_langsung");
  expect(q("hasil").textContent).toBe('["ekspedisi","Kilat","pelanggan_langsung"]');
  await ubah("k-jenis", "armada");
  expect(q("hasil").textContent).toBe('["armada","","kn"]'); expect(q("k-ongkir-pelanggan_langsung")).toBeNull();
});

test("mengisi yang tadinya kosong bukan mengganti pilihan sales", () => {
  expect(kurirDiganti({ jenis: "ekspedisi", ekspedisi_id: "", layanan: "" }, { jenis: "ekspedisi", ekspedisi_id: "e1", layanan: "Kilat" })).toBe(false);
  expect(kurirDiganti({ jenis: "ekspedisi", ekspedisi_id: "e1", layanan: "Reguler" }, { jenis: "ekspedisi", ekspedisi_id: "e1", layanan: "Kilat" })).toBe(true);
  expect(kurirDiganti({}, { jenis: "armada" })).toBe(false);
});

const ROL = (n) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, product_id: "p1", product_name: "Kain A", panjang: 30, satuan: "yard" });
const KIRIMAN = (n, layanan) => ({ kunci: `so${n}:rk1`, order_id: `so${n}`, rencana_id: "rk1", versi: 1, order_number: `SO-${n}`, customer_name: `Toko ${n}`, kota: "Bandung", tanggal: "2030-01-02", cara: "kirim",
  kurir: { jenis: "ekspedisi", ekspedisi_id: "e1", ekspedisi_nama: "Ekspedisi Contoh", layanan, sebutan: `Ekspedisi Contoh ${layanan}`, ongkir: { ditanggung: n === 2 ? "pelanggan_langsung" : "kn" } },
  asal: [], lengkap: true, ditunggu: "", siap: { roll: 1, jumlah: [{ qty: 30, unit: "yard" }] }, rolls: [ROL(n)], boleh: true, tahan: null, surat_lama: null });

test("Buat pengiriman: ekspedisi dan layanan tiap surat jalan sudah terisi dari sales; diganti harus beralasan; resi tidak diminta", async () => {
  jawab["/logistics/kendaraan"] = []; jawab["/logistics/drivers"] = []; jawab["/logistics/retur-jemput"] = [];
  jawab["/logistics/siap-dimuat"] = { tempat: [{ warehouse_id: "w9", gudang: "Gedung Transit", kiriman: [KIRIMAN(1, "Reguler"), KIRIMAN(2, "Kilat")] }] };
  axios.post.mockResolvedValue({ data: { id: "pjl1", number: "JLN-1" } });
  await pasang(<SiapDimuat canManage onBuka={() => {}} />);
  await klik("siap-pilih-so1:rk1"); await klik("siap-pilih-so2:rk1");
  await ubah("perjalanan-tanggal", "2030-01-02");
  expect([q("perjalanan-ekspedisi").value, q("perjalanan-muatan-1-layanan").value, q("perjalanan-muatan-2-layanan").value]).toEqual(["e1", "Reguler", "Kilat"]);
  expect(q("perjalanan-resi")).toBeNull(); expect(q("perjalanan-alasan")).toBeNull(); expect(q("perjalanan-muatan-2").textContent).toMatch(/dibayar penerima ke kurir/); expect(q("siap-buat").disabled).toBe(false);
  await ubah("perjalanan-muatan-1-layanan", "Kilat");
  expect(q("siap-buat").disabled).toBe(true); expect(q("siap-panel").textContent).toMatch(/layanan SO-1 berbeda dari permintaannya/);
  await ubah("perjalanan-alasan", "Reguler penuh"); await klik("siap-buat");
  expect(axios.post.mock.calls[0][1]).toMatchObject({ mode: "expedition", ekspedisi_id: "e1", alasan: "Reguler penuh", muatan: [{ order_id: "so1", layanan: "Kilat" }, { order_id: "so2", layanan: "Kilat" }] });
});

const SURAT = (n, kirim) => ({ id: `s${n}`, shipment_no: `SJ-${n}`, qty_text: "30 yard", qty_rolls: 1, barang: [], bisa_dibatalkan: false, kirim: { id: `lg${n}`, status: "in_transit", tracking_no: "", sampai: "", bisa_resi: true, ...kirim } });
const MUATAN = (n, kirim) => ({ id: `m${n}`, urut: n, order_id: `so${n}`, order_number: `SO-${n}`, customer_name: `Toko ${n}`, entity_name: "KSC", keadaan: "dikirim", layanan: "Reguler", ditanggung: n === 2 ? "pelanggan_langsung" : "kn", surat_jalan: [SURAT(n, kirim)], rolls: [], kurang: [], barang: [] });
const SERAHAN = { id: "pjl1", number: "JLN-1", mode: "expedition", mode_label: "Ekspedisi", status: "berangkat", status_label: "Dibawa kurir", armada: "Ekspedisi Contoh", tanggal: "2030-01-02", berangkat_pada: "2030-01-02T08:00:00+00:00", tombol: { aksi: "", label: "", boleh: false, sebab: "" },
  photos: [], jemput: [], surat_batal: [], bisa_catat_ongkir: true, ongkir: "belum", muatan: [MUATAN(1, { tracking_no: "CONTOH-1" }), MUATAN(2)] };

test("rincian: langkahnya diserahkan, resi, sampai; resi diisi per surat jalan; ditandai sampai tanpa foto", async () => {
  jawab["/logistics/perjalanan/pjl1"] = SERAHAN;
  axios.post.mockResolvedValue({ data: { tersimpan: ["lg2"], gagal: [] } });
  await pasang(<PerjalananRinci id="pjl1" currentUser={{ role: "warehouse_admin" }} canManage canUpdate onClose={() => {}} />);
  expect(q("perjalanan-langkah-2").textContent).toMatch(/1 dari 2 terisi/); expect(q("perjalanan-langkah-1").dataset.jadi).toBe("ya");
  expect(q("rinci-resi-s1").textContent).toMatch(/CONTOH-1/); expect(q("rinci-layanan-2").textContent).toMatch(/Layanan Reguler, ongkir pelanggan bayar langsung/);
  expect(q("perjalanan-biaya").textContent).toMatch(/Belum diisi, menunggu tagihan ekspedisi/); expect(q("perjalanan-ongkir").textContent).toBe("Isi biaya");
  await ubah("rinci-resi-s2-isian", " CONTOH-2 "); await klik("rinci-resi-s2-simpan");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/kiriman-ekspedisi/resi", { isian: [{ id: "lg2", resi: "CONTOH-2", dilihat: "" }] });
  await klik("perjalanan-sampai"); await klik("sampai-pilih-lg1");      // toko 1 belum tiba
  expect(q("sampai-form-submit").textContent).toMatch(/Tandai sampai/); await klik("sampai-form-submit");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/kiriman-ekspedisi/sampai", expect.objectContaining({ ids: ["lg2"], penerima: "" }));
});

test("resi yang keburu diisi orang lain: disebut, dan yang diketik tidak hilang", async () => {
  jawab["/logistics/perjalanan/pjl1"] = SERAHAN;
  axios.post.mockResolvedValue({ data: { tersimpan: [], gagal: [{ id: "lg2", surat_jalan: "SJ-2", pesan: "Resinya sudah diisi orang lain: LAIN-9." }] } });
  await pasang(<PerjalananRinci id="pjl1" currentUser={{ role: "warehouse_admin" }} canManage canUpdate onClose={() => {}} />);
  await ubah("rinci-resi-s2-isian", "CONTOH-2"); await klik("rinci-resi-s2-simpan");
  expect(q("rinci-resi-s2-galat").textContent).toMatch(/SJ-2: Resinya sudah diisi orang lain: LAIN-9/); expect(q("rinci-resi-s2-isian").value).toBe("CONTOH-2");
});

test("daftar kiriman ekspedisi: beberapa resi disimpan sekali tekan, yang tiba dicentang lalu ditandai bersama", async () => {
  const baris = (n, isi = {}) => ({ id: `lg${n}`, number: `LG-${n}`, perjalanan_id: "pjl1", perjalanan: "JLN-1", shipment_nos: [`SJ-${n}`], customer_name: `Toko ${n}`, courier_name: "Ekspedisi Contoh", service_level: "Reguler", status: "in_transit", departed_at: "2030-01-02T08:00:00+00:00", tracking_no: "", perkiraan_sampai: "2030-01-05", dibayar_langsung: false, tanpa_biaya: true, ingat: [], ...isi });
  jawab["/logistics/kiriman-ekspedisi"] = { items: [baris(1), baris(2, { ingat: ["sampai"], dibayar_langsung: true }), baris(3, { tracking_no: "ADA-3" })], total: 3, page: 1, page_size: 50, counts: { semua: 3, resi: 2, telat: 1, biaya: 0 } };
  axios.post.mockResolvedValue({ data: { tersimpan: ["lg1", "lg2"], gagal: [] } });
  await pasang(<EkspedisiMenunggu />);
  expect(q("ekspedisi-menunggu-isi").textContent).toBe("3 surat jalan dibawa kurir, 2 belum ada resinya, 1 lewat perkiraan sampainya.");
  await klik("ekspedisi-buka"); await wait(400);
  expect(q("ekspedisi-resi-lg3")).toBeNull(); expect(q("ekspedisi-biaya-lg2")).toBeNull(); expect(q("kiriman-ekspedisi").textContent).toMatch(/Dibayar pelanggan langsung/);
  await ubah("ekspedisi-resi-lg1", "A-1"); await ubah("ekspedisi-resi-lg2", "A-2");
  expect(q("ekspedisi-simpan-resi").textContent).toMatch(/Simpan 2 resi/); await klik("ekspedisi-simpan-resi");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/kiriman-ekspedisi/resi", { isian: [{ id: "lg1", resi: "A-1", dilihat: "" }, { id: "lg2", resi: "A-2", dilihat: "" }] });
  await klik("ekspedisi-pilih-lg1"); await klik("ekspedisi-pilih-lg3"); await klik("ekspedisi-tandai"); await klik("sampai-form-submit");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/kiriman-ekspedisi/sampai", expect.objectContaining({ ids: ["lg1", "lg3"] }));
});

test("rincian satu kiriman ekspedisi: tanpa bukti foto, tanpa isian biaya kirim, dan armada sendiri tetap memintanya", async () => {
  const d = (isi) => ({ id: "lg1", number: "LG-1", mode: "expedition", mode_label: "Ekspedisi", status: "in_transit", status_label: "Dibawa kurir", customer_name: "Toko 1", order_number: "SO-1", shipment_nos: ["SJ-1"], courier_name: "Ekspedisi Contoh", service_level: "Reguler", tracking_no: "", departed_at: "2030-01-02T08:00:00+00:00", photos: [], positions: [], timeline: [], boleh_diurus: true, ...isi });
  jawab["/logistics/deliveries/lg1"] = d();
  await pasang(<DeliveryDetailModal id="lg1" canManage canUpdate onClose={() => {}} onChanged={() => {}} />);
  expect(q("logistics-act-sampai")).not.toBeNull(); expect(q("logistics-resi-isian")).not.toBeNull(); expect(q("logistics-langkah-2")).not.toBeNull();
  expect(q("logistics-receiver")).toBeNull(); expect(q("logistics-photos-pod")).toBeNull(); expect(q("logistics-edit-shipping_cost")).toBeNull(); expect(q("logistics-edit-tracking_no")).toBeNull();
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/logistics/deliveries/lg1"] = d({ mode: "own_fleet", vehicle_plate: "D 1", driver_name: "Udin" });
  await pasang(<DeliveryDetailModal id="lg1" canManage canUpdate onClose={() => {}} onChanged={() => {}} />);
  expect(q("logistics-act-delivered").disabled).toBe(true); expect(q("logistics-photos-pod")).not.toBeNull(); expect(q("logistics-act-sampai")).toBeNull();
});

test("ongkir: yang dibayar pelanggan langsung tidak mendapat bagian; semuanya langsung berarti tidak ada yang dicatat", async () => {
  expect(bagiOngkir(90000, [{ qty: 50, ditanggung: "kn" }, { qty: 50, ditanggung: "pelanggan" }, { qty: 50, ditanggung: "pelanggan_langsung" }])).toEqual([45000, 45000, 0]);
  const baris = (n, ditanggung) => ({ id: `b${n}`, order_number: `SO-${n}`, customer_name: `Toko ${n}`, shipment_nos: [`SJ-${n}`], qty: 50, amount: 0, ditanggung });
  jawab["/logistics/ongkir/rancang"] = { sumber: { number: "JLN-1", pengangkut: "Ekspedisi Contoh" }, amount: 0, tercatat: [], baris: [baris(1, "pelanggan_langsung")] };
  axios.post.mockResolvedValue({ data: [] });
  await pasang(<OngkirForm sumber={{ jenis: "perjalanan", id: "pjl1" }} onClose={() => {}} onSaved={() => {}} />);
  expect(q("ongkir-langsung").textContent).toMatch(/tidak ada yang dicatat/); await ubah("ongkir-total", "40000"); expect(q("ongkir-form-submit").disabled).toBe(true);
  await ubah("ongkir-penanggung-SO-1", "kn");      // ternyata kita yang membayar
  expect(q("ongkir-langsung")).toBeNull(); await klik("ongkir-form-submit");
  expect(axios.post.mock.calls[0][1]).toMatchObject({ amount: 40000, bagi: [{ id: "b1", amount: 40000, ditanggung: "kn" }] });
});
