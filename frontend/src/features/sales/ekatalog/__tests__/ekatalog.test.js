// G8-A — layar E-katalog: daftar (kepala tabel saat kosong, klik baris = rincian), form (dengan harga menunggu pelanggan, isi yang
// dikirim, bertanya sebelum ditutup), rincian (bagikan, jejak, cabut), dan tombol di etalase menurut izin.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import EkatalogView from "../EkatalogView";
import TombolEkatalog from "../TombolEkatalog";
import { setAccessContext } from "../../../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockTanya = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../services/confirmService", () => ({ askConfirm: (...a) => mockTanya(...a) }));
jest.mock("../../../../components/EntityScopeBanner", () => () => null);
jest.mock("../../../../utils/feedback", () => ({ __esModule: true, default: () => {}, notifySuccess: () => {} }));
jest.mock("../../../crm/picker/TokoPicker", () => ({ value, onPick }) => (
  <button type="button" data-testid="toko-uji" onClick={() => onPick({ id: "cus1", name: "Toko Maju" })}>{value ? value.name : "pilih"}</button>));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const BARIS = { id: "ekt1", judul: "Kain kemeja", customer_id: "cus1", customer_name: "Toko Maju", sales_name: "Ani", dengan_harga: true,
  jumlah_artikel: 1, jumlah_warna: 2, status: "aktif", berlaku_sampai: "2099-01-31T16:59:59+00:00", created_at: "2098-12-31T00:00:00Z",
  tautan: "https://kn.test/api/katalog/tok", kontak_wa: "6281211112222", dibuka: { kali: 3, pengunjung: 2, terakhir: "2099-01-02T03:00:00Z" } };
const RINCIAN = { ...BARIS, keadaan_per: "2098-12-31T00:00:00Z", catatan: "",
  barang: [{ kunci: "b1", nama: "Katun Jepang", kategori: "Woven", harga: "Rp 47.500 / yard", dilihat: 2, dipilih: 1,
    warna: [{ kunci: "w1", nama: "Hitam", stok: "Tersedia" }, { kunci: "w2", nama: "Putih", stok: "Perkiraan datang Maret" }] }],
  kunjungan: [{ pertama: "2099-01-01T03:00:00Z", terakhir: "2099-01-02T03:00:00Z", kali: 2, tanya: true, dilihat: ["Katun Jepang"],
    dipilih: ["Katun Jepang Hitam"] }] };
const PILIHAN = { bagian: [{ kode: "unggulan", label: "Produk unggulan", jumlah: 4 }, { kode: "terlaris", label: "Paling laris", jumlah: 0 }],
  kategori: [{ kode: "Woven", label: "Woven", jumlah: 14 }], berlaku_hari: 30, berlaku_sampai: "2099-01-31T16:59:59+00:00",
  maks_artikel: 60, boleh_harga: true, kontak: { nama: "Ani", wa: "081211112222" } };
const BARANG = { items: [{ artikel: "tpl1", nama: "Katun Jepang", kategori: "Woven", jumlah_warna: 2, tersedia: 1,
  warna: [{ id: "p1", nama: "Hitam", stok: "Tersedia" }, { id: "p2", nama: "Putih", stok: "Perkiraan datang Maret" }] }],
total: 1, page: 1, page_size: 8, has_more: false };
const amplop = (items) => ({ items, total: items.length, page: 1, page_size: 20, has_more: false });

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const ketik = async (id, teks) => {
  const el = q(id);
  const setel = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  await act(async () => { setel.call(el, teks); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const pengguna = (aksi) => ({ id: "u1", role: "sales", permissions: { ekatalog: aksi } });
const SEMUA = ["view", "create", "update"];
let daftar; let rincian;

beforeEach(() => {
  daftar = [BARIS]; rincian = RINCIAN;
  mockTanya.mockResolvedValue(true);
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/ekatalog/pilihan")) return Promise.resolve({ data: PILIHAN });
    if (url.endsWith("/ekatalog/barang")) return Promise.resolve({ data: BARANG });
    if (url.endsWith("/ekatalog/ekt1")) return Promise.resolve({ data: rincian });
    return Promise.resolve({ data: amplop(daftar) });
  });
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/cabut") ? { ...RINCIAN, status: "dicabut", tautan: "x",
    dicabut_at: "2099-01-03T00:00:00Z", dicabut_oleh: "Ani" } : RINCIAN }));
});
afterEach(async () => {
  await act(async () => { roots.forEach((r) => r.unmount()); });
  roots = []; document.body.innerHTML = ""; jest.clearAllMocks();
});

test("daftar kosong: kepala tabel tetap ada, dan tombol buat hanya bagi yang berizin", async () => {
  daftar = [];
  await mount(<EkatalogView currentUser={pengguna(["view"])} selectedEntity="ent_ksc" />);
  const teks = q("ekatalog-view").textContent;
  ["Judul", "Pelanggan", "Dibuka", "Berlaku sampai", "Status"].forEach((k) => expect(teks).toContain(k));
  expect(teks).toContain("Belum ada katalog");
  expect(q("ekatalog-buat")).toBeNull();
});

test("klik baris membuka rincian: jejak dibuka, isi, dan tautan WhatsApp", async () => {
  const buka = jest.spyOn(window, "open").mockImplementation(() => null);
  await mount(<EkatalogView currentUser={pengguna(SEMUA)} selectedEntity="ent_ksc" />);
  const baris = [...document.body.querySelectorAll("tr, [role=button], li")].find((x) => x.textContent.includes("Kain kemeja") && !x.querySelector("th"));
  await act(async () => { baris.click(); }); await flush();
  const teks = q("ekatalog-rincian").textContent;
  expect(teks).toContain("Dibuka 3 kali oleh 2 orang");
  expect(teks).toContain("Menanyakan lewat WhatsApp: Katun Jepang Hitam");
  expect(teks).toContain("Rp 47.500 / yard");
  await klik("ekatalog-bagikan");
  const alamat = decodeURIComponent(buka.mock.calls[0][0]);
  expect(alamat).toContain("https://wa.me/?text=Kain kemeja");
  expect(alamat).toContain("https://kn.test/api/katalog/tok");
  buka.mockRestore();
});

test("cabut tautan bertanya dulu, lalu tautan hilang", async () => {
  await mount(<EkatalogView currentUser={pengguna(SEMUA)} selectedEntity="ent_ksc" />);
  await act(async () => { [...document.body.querySelectorAll("tr, li")].find((x) => x.textContent.includes("Kain kemeja")).click(); }); await flush();
  mockTanya.mockResolvedValueOnce(false);
  await klik("ekatalog-cabut");
  expect(mockPost).not.toHaveBeenCalled();
  await klik("ekatalog-cabut");
  expect(mockPost.mock.calls[0][0]).toBe("/api/ekatalog/ekt1/cabut");
  expect(q("ekatalog-tautan")).toBeNull();
  expect(q("ekatalog-bagikan")).toBeNull();
  expect(q("ekatalog-tanpa-tautan").textContent).toContain("Tautan dicabut");
});

test("akun tanpa izin harga jual: katalog berharga tanpa tautan, PDF, dan kolom harga", async () => {
  rincian = { ...RINCIAN, tautan: "", barang: RINCIAN.barang.map((b) => ({ ...b, harga: "" })) };
  await mount(<EkatalogView currentUser={pengguna(SEMUA)} selectedEntity="ent_ksc" />);
  await act(async () => { [...document.body.querySelectorAll("tr, li")].find((x) => x.textContent.includes("Kain kemeja")).click(); }); await flush();
  ["ekatalog-tautan", "ekatalog-bagikan", "ekatalog-pdf", "ekatalog-perbarui"].forEach((id) => expect(q(id)).toBeNull());
  expect(q("ekatalog-tanpa-tautan").textContent).toContain("harga jual");
});

test("form: isi yang dikirim mengikuti pilihan; dengan harga hanya sesudah pelanggan dipilih", async () => {
  await mount(<EkatalogView currentUser={pengguna(SEMUA)} selectedEntity="ent_ksc" bukaForm={{ customer: { id: "cus1", name: "Toko Maju" } }} />);
  expect(q("ekatalog-form").textContent).toContain("Harga mengikuti harga yang berlaku untuk pelanggan ini.");
  expect(q("ekatalog-bagian-terlaris").disabled).toBe(true);   // sorotan tanpa barang tidak bisa dipilih
  await ketik("ekatalog-judul", "Kain kemeja");
  await klik("ekatalog-bagian-unggulan");
  await klik("ekatalog-centang-tpl1");
  await klik("ekatalog-warna-tpl1");
  await klik("ekatalog-warna-pilih-p2");
  expect(q("ekatalog-terpilih").textContent).toContain("1 dari 2 warna");
  await act(async () => { [...q("ekatalog-form").querySelectorAll("button")].filter((b) => b.textContent.trim() === "Buat katalog").pop().click(); });
  await flush();
  expect(mockPost.mock.calls[0][0]).toBe("/api/ekatalog");
  expect(mockPost.mock.calls[0][1]).toEqual({ judul: "Kain kemeja", catatan: "", customer_id: "cus1", dengan_harga: false, kontak_nama: "Ani",
    kontak_wa: "081211112222", bagian: ["unggulan"], kategori: [], barang: [{ artikel: "tpl1", warna: ["p1"] }], entity_id: "ent_ksc" });
  expect(q("ekatalog-form")).toBeNull();
  expect(q("ekatalog-rincian")).not.toBeNull();   // langsung ke rincian untuk dibagikan
});

test("form tanpa pelanggan memberi tahu syarat harga, dan bertanya sebelum isian dibuang", async () => {
  await mount(<EkatalogView currentUser={pengguna(SEMUA)} selectedEntity="ent_ksc" />);
  await klik("ekatalog-buat");
  expect(q("ekatalog-form").textContent).toContain("Pilih pelanggan dulu untuk menampilkan harga.");
  // Dialog tidak boleh menjadi anak pembungkus daftar yang berjarak: lapisan penuhnya ikut bergeser 12 px.
  expect(q("ekatalog-view").contains(q("ekatalog-form"))).toBe(false);
  await klik("ekatalog-kategori-Woven");
  mockTanya.mockResolvedValueOnce(false);
  await act(async () => { [...q("ekatalog-form").querySelectorAll("button")].find((b) => b.textContent.trim() === "Batal").click(); });
  await flush();
  expect(mockTanya.mock.calls[0][0].title).toBe("Buang isian?");
  expect(q("ekatalog-form")).not.toBeNull();
});

test("tombol etalase: hanya bagi pemegang izin membuat katalog", async () => {
  const buka = jest.fn();
  setAccessContext({ role: "sales", permissions: { ekatalog: ["view"] } });
  await mount(<TombolEkatalog onOpen={buka} />);
  expect(q("etalase-ekatalog")).toBeNull();
  setAccessContext({ role: "sales", permissions: { ekatalog: SEMUA } });
  await mount(<TombolEkatalog onOpen={buka} />);
  await klik("etalase-ekatalog");
  expect(buka).toHaveBeenCalledTimes(1);
});
