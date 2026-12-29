// G4-A — memecah satu pesanan ke beberapa kiriman di checkout (komputer & HP memakai komponen yang sama) dan mengubahnya dari pesanan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CheckoutDrawer from "../CheckoutDrawer";
import KirimanPesanan, { bisaAturKiriman } from "../../orders/kiriman/KirimanPesanan";
import { dariServer, isianServer, kurangKiriman, mulaiPecah, pindahkanBarang, sisaBarang, tambahKiriman } from "../../../utils/rencanaKirim";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("../../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (props) => <input data-testid={props["data-testid"]} value={props.value || ""} disabled={props.disabled} onChange={(e) => props.onChange(e.target.value)} /> }));
jest.mock("../../crm/picker/TokoPicker", () => () => null);
jest.mock("../CreateCustomerModal", () => () => null);
jest.mock("../../../components/StoreCreditBadge", () => () => null);
jest.mock("../SalesTeamEditor", () => ({ SalesTeamEditor: () => null, salesTeamError: () => "", customerDefaultTeam: () => [], useSalesTeamRules: () => ({ can_set_team: false }) }));
jest.mock("../CheckoutPaymentDestination", () => () => null);
jest.mock("../../../hooks/useEffectivePrices", () => ({ ...jest.requireActual("../../../hooks/useEffectivePrices"), useEffectivePrices: () => ({ priceMap: {}, error: "", retry: () => {} }),
  pickPrice: () => ({ price: 100, has_special: false, source: "entity" }), sourceMeta: () => ({ label: "", fg: "#000" }) }));
jest.mock("../../../context/EntityScopeContext", () => ({ useEntityScope: () => ({ canWrite: true, writeBlockHint: "" }) }));
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askChoice: jest.fn(), askText: jest.fn(), askConfirm: jest.fn() }));

const axios = require("../../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = (id) => act(async () => { q(id).click(); });
const ubah = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
let root;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await wait(5);
};
const TOKO = { id: "c1", name: "Toko Maju", entity_id: "ent_ksc", addresses: [
  { id: "a1", label: "Toko", address: "Jl. Braga 1", city: "Bandung", recipient_name: "Bu Rina", phone: "08123456789" },
  { id: "a2", label: "Cabang", address: "Jl. Sudirman 9", city: "Jakarta", recipient_name: "Pak Dedi", phone: "08129999999" }] };
const SITES = [{ id: "s1", name: "Soreang", city_key: "bandung", city_name: "Bandung" }];
const EKS = { id: "eks1", nama: "JNE", aktif: true, layanan: [{ nama: "Reguler" }] };
beforeEach(() => {
  jest.clearAllMocks(); sessionStorage.clear();
  axios.post.mockImplementation(() => Promise.resolve({ data: { lines: [] } }));
  axios.get.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/warehouse-sites") ? { sites: SITES }
    : String(url).includes("/logistics/ekspedisi") ? { items: [EKS] } : {} }));
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

const BARANG = [{ line_id: "A", nama: "Kain A", unit: "yard", jumlah: 50 }, { line_id: "B", nama: "Kain B", unit: "yard", jumlah: 50 }, { line_id: "C", nama: "Kain C", unit: "roll", jumlah: 20, roll: true }];

describe("pembagian barang", () => {
  test("contoh pemilik: A ke alamat A, B ke alamat B, C diambil sendiri", () => {
    let k = mulaiPecah(BARANG, { address_id: "a1", tanggal: "2030-01-02" });
    k = pindahkanBarang(BARANG, k, "B", k[1].kunci);
    k = pindahkanBarang(BARANG, k, "C", k[1].kunci);
    k = tambahKiriman(BARANG, k);
    k = pindahkanBarang(BARANG, k, "C", k[2].kunci);
    k = k.map((x, i) => (i === 1 ? { ...x, address_id: "a2", tanggal: "2030-01-05" } : i === 2 ? { ...x, cara: "ambil", lokasi_ambil: "s1", tanggal: "2030-01-07" } : x));
    expect(kurangKiriman(BARANG, k, { customer: TOKO, hariIni: "2030-01-01" })).toEqual([]);
    expect(isianServer(BARANG, k).map((x) => [x.cara, x.address_id, x.lokasi_ambil, x.tanggal, x.baris])).toEqual([
      ["kirim", "a1", "", "2030-01-02", [{ line_id: "A", qty: 50 }]],
      ["kirim", "a2", "", "2030-01-05", [{ line_id: "B", qty: 50 }]],
      ["ambil", "", "s1", "2030-01-07", [{ line_id: "C", qty: 20 }]]]);
  });

  test("yang kurang disebut per barang dan per kiriman", () => {
    const k = mulaiPecah(BARANG, { address_id: "a1" });
    k[0].jumlah = { A: "30", B: "60", C: "5" }; k[1].cara = "ambil";
    const kurang = kurangKiriman(BARANG, k, { customer: TOKO }).join("\n");
    expect(kurang).toMatch(/Kain A: 20 yard belum masuk kiriman mana pun/);
    expect(kurang).toMatch(/Kain B: kelebihan 10 yard/);
    expect(kurang).toMatch(/Kain C dibeli per roll/);
    expect(kurang).toMatch(/Kiriman 2: isi barangnya/);
    expect(kurang).toMatch(/Kiriman 2: pilih tempat ambil/);
    expect(sisaBarang(BARANG, k)).toEqual({ A: 20, B: -10, C: 15 });
  });

  test("bolak-balik server tidak mengubah isinya", () => {
    const asal = [{ id: "rk1", cara: "kirim", address_id: "a1", tanggal: "2030-01-02", kurir: { jenis: "ekspedisi", ekspedisi_id: "eks1", layanan: "" },
      ongkir: { ditanggung: "pelanggan", perkiraan: 25000 }, baris: [{ line_id: "A", qty: 12.5 }] }];
    const [x] = isianServer(BARANG, dariServer(asal));
    expect(x).toMatchObject({ id: "rk1", cara: "kirim", address_id: "a1", tanggal: "2030-01-02", kurir: { jenis: "ekspedisi", ekspedisi_id: "eks1" },
      ongkir: { ditanggung: "pelanggan", perkiraan: 25000 }, baris: [{ line_id: "A", qty: 12.5 }] });
  });
});

describe("Checkout", () => {
  const buka = async () => {
    const kirim = jest.fn();
    const keranjang = [{ product: { id: "p1", name: "Kain A", sku: "A", base_unit: "yard", price: 100 }, quantity: 100, unit: "yard" }];
    await pasang(<CheckoutDrawer open onClose={() => {}} cart={keranjang} setCart={() => {}} selectedCustomer={TOKO} setSelectedCustomer={() => {}}
      selectedAddress="a1" setSelectedAddress={() => {}} onSubmitOrder={kirim} city="bandung" />);
    await wait(480); await klik("checkout-next"); await klik("checkout-next"); await wait(10);
    return kirim;
  };

  test("bawaan satu kiriman: langsung bisa dipesan tanpa isian tambahan", async () => {
    const kirim = await buka();
    expect(q("checkout-satu-kiriman").textContent).toMatch(/Satu kiriman untuk semua barang/);
    await klik("checkout-submit");
    expect(kirim.mock.calls[0][0].rencana_kirim).toEqual([]);
  });

  test("kurir dan ongkir yang diminta ikut dalam satu kiriman", async () => {
    const kirim = await buka();
    await ubah("checkout-kurir-jenis", "armada"); expect(q("checkout-kurir-ongkir-pelanggan_langsung")).toBeNull(); await klik("checkout-kurir-ongkir-pelanggan");
    await klik("checkout-submit");
    expect(kirim.mock.calls[0][0].rencana_kirim).toMatchObject([{ cara: "kirim", address_id: "a1", kurir: { jenis: "armada" }, ongkir: { ditanggung: "pelanggan" }, baris: [{ line_id: "p1", qty: 100 }] }]);
  });

  test("pecah kiriman: tombol pesan menunggu pembagian lengkap, bisa dikembalikan ke satu kiriman", async () => {
    const kirim = await buka();
    await klik("checkout-pecah-buka");
    expect(q("checkout-submit").disabled).toBe(true);
    expect(q("checkout-submit").textContent).toMatch(/Lengkapi kirimannya/);
    await ubah("checkout-kiriman-1-qty-p1", "60");
    expect(q("checkout-kiriman-kurang").textContent).toMatch(/40 yard belum masuk/);
    await klik("checkout-kiriman-2-sisa");
    await ubah("checkout-kiriman-2-cara", "ambil"); await ubah("checkout-kiriman-2-tanggal", "2030-02-03");
    expect(q("checkout-kiriman-kurang")).toBeNull();
    await klik("checkout-submit");
    expect(kirim.mock.calls[0][0].rencana_kirim.map((r) => [r.cara, r.lokasi_ambil, r.baris[0].qty])).toEqual([["kirim", "", 60], ["ambil", "s1", 40]]);
    await klik("checkout-gabung");
    expect(q("checkout-satu-kiriman")).not.toBeNull();
  });
});

describe("Kiriman di rincian pesanan", () => {
  const RENCANA = { order_id: "so1", order_number: "SO-1", versi: "v1", dipecah: true, boleh_diubah: true, pelanggan: TOKO, kota: "bandung", lokasi_ambil: SITES,
    barang: [{ line_id: "p1", product_name: "Kain A", unit: "yard", quantity: 100 }],
    rencana: [{ id: "rk1", ke: 1, dari: 2, cara: "kirim", address_id: "a1", alamat_ringkas: "Jl. Braga 1, Bandung", tanggal: "2030-01-02", keadaan: "disiapkan", gudang_mulai: true, baris: [{ line_id: "p1", product_name: "Kain A", unit: "yard", qty: 60 }],
      surat_jalan: [{ shipment_no: "SJ-9" }], sisa: { baris: [{ line_id: "p1", product_name: "Kain A", unit: "yard", qty: 20 }] } },
    { id: "rk2", ke: 2, dari: 2, cara: "ambil", lokasi_ambil: "s1", tanggal: "2030-01-03", keadaan: "final", gudang_mulai: false, baris: [{ line_id: "p1", product_name: "Kain A", unit: "yard", qty: 40 }],
      final: { semula: "Dikirim ke Jakarta", alasan: "Toko minta ambil", oleh: "Logistik" } }] };
  beforeEach(() => {
    const lama = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (String(url).endsWith("/rencana-kirim") ? Promise.resolve({ data: RENCANA }) : lama(url)));
  });

  test("tiap kiriman menyebut tujuan, surat jalan, dan perubahan logistik", async () => {
    await pasang(<KirimanPesanan order={{ id: "so1", customer_id: "c1", status: "processing" }} bolehUbah={false} />);
    expect(q("kiriman-pesanan-1").textContent).toMatch(/Disiapkan gudang.*Jl\. Braga 1.*Surat jalan SJ-9.*Belum berangkat: Kain A 20 yard/);
    expect(q("kiriman-pesanan-2").textContent).toMatch(/Diubah logistik \(Logistik\): Toko minta ambil\. Semula Dikirim ke Jakarta/);
    expect(q("kiriman-pesanan-ubah")).toBeNull();
  });

  test("gagal kirim sebagian: yang gagal dan yang belum pernah berangkat disebut masing-masing", async () => {
    const kain = (qty) => [{ line_id: "p1", product_name: "Kain A", qty, unit: "yard" }];
    axios.get.mockResolvedValue({ data: { ...RENCANA, rencana: [{ ...RENCANA.rencana[0], keadaan: "gagal", baris: kain(100), sisa: { baris: kain(100) },
      gagal: { baris: kain(30.75), lain: kain(69.25) }, pengiriman: [{ id: "k1", fail_reason: "Toko tutup" }] }] } });
    await pasang(<KirimanPesanan order={{ id: "so1", customer_id: "c1", status: "processing" }} bolehUbah={false} />);
    const isi = q("kiriman-pesanan-1").textContent;
    expect(isi).toMatch(/Gagal kirim \(Toko tutup\): Kain A 30,75 yard/); expect(isi).toMatch(/Belum berangkat: Kain A 69,25 yard/); expect(isi).not.toMatch(/Belum berangkat: Kain A 100/);
  });

  test("yang sudah diterima dan yang masih di jalan ikut disebut, jadi jumlah semua barisnya sama dengan pesanannya", async () => {
    const kain = (qty) => [{ line_id: "p1", product_name: "Kain A", qty, unit: "yard" }];
    const angka = (isi) => [...isi.matchAll(/: Kain A ([\d,]+) yard/g)].reduce((a, m) => a + Number(m[1].replace(",", ".")), 0);
    const buka = async (r) => {
      axios.get.mockResolvedValue({ data: { ...RENCANA, rencana: [{ ...RENCANA.rencana[0], baris: kain(200), sampai: [], jalan: [], sisa: null, gagal: null, ...r }] } });
      await pasang(<KirimanPesanan order={{ id: "so1", customer_id: "c1", status: "processing" }} bolehUbah={false} />);
      const isi = q("kiriman-pesanan-1").textContent; act(() => root.unmount()); document.body.innerHTML = "";
      return isi;
    };
    let isi = await buka({ keadaan: "gagal", sampai: kain(50.5), jalan: kain(49.5), sisa: { baris: kain(100) }, gagal: { baris: kain(40), lain: kain(60) }, pengiriman: [{ id: "k1", fail_reason: "Toko tutup" }] });
    expect(isi).toMatch(/Sudah diterima: Kain A 50,5 yard.*Dalam perjalanan: Kain A 49,5 yard.*Gagal kirim \(Toko tutup\): Kain A 40 yard.*Belum berangkat: Kain A 60 yard/);
    expect(angka(isi)).toBe(200);
    isi = await buka({ keadaan: "jalan", jalan: kain(150), sampai: kain(50) });
    expect(isi).toMatch(/Sudah diterima: Kain A 50 yard/); expect(angka(isi)).toBe(200);
    isi = await buka({ keadaan: "jalan", jalan: kain(200) });      // seluruhnya di jalan: lencananya sudah menyebutnya
    expect(isi).not.toMatch(/Dalam perjalanan:/);
  });

  test("yang sudah disiapkan gudang terkunci; simpan mengirim versi yang dibaca", async () => {
    axios.put.mockResolvedValue({ data: RENCANA });
    await pasang(<KirimanPesanan order={{ id: "so1", customer_id: "c1", status: "processing" }} bolehUbah />);
    await klik("kiriman-pesanan-ubah"); await wait(10);
    expect(axios.get.mock.calls.some(([u]) => String(u).includes("/customers/"))).toBe(false);   // alamatnya ikut jawaban pesanan; `GET /customers/{id}` tidak ada
    expect(q("ubah-kiriman-isi-1-qty-p1").disabled).toBe(true);
    expect(q("ubah-kiriman-isi-2-qty-p1").disabled).toBe(false);
    await ubah("ubah-kiriman-isi-2-tanggal", "2030-01-09");
    await klik("ubah-kiriman-submit");
    expect(axios.put).toHaveBeenCalledWith("/api/sales-orders/so1/rencana-kirim", { versi: "v1", rencana: [expect.objectContaining({ id: "rk1" }), expect.objectContaining({ id: "rk2", tanggal: "2030-01-09" })] });
  });

  test("izin, jenis, dan status pesanan menentukan tombol Atur kiriman", () => {
    const bisa = (p) => p.boleh;
    expect(bisaAturKiriman({ boleh: true }, bisa, { status: "approved" })).toBe(true);
    expect(bisaAturKiriman({ boleh: false }, bisa, { status: "approved" })).toBe(false);
    expect(bisaAturKiriman({ boleh: true }, bisa, { status: "shipped" })).toBe(false);
    expect(bisaAturKiriman({ boleh: true }, bisa, { status: "approved", order_type: "sample" })).toBe(false);
  });
});
