// G2-A — daftar pelanggan cukup sampai kota; alamat boleh banyak, diminta saat pertama kali mengirim.
// Pemilih alamat (satu untuk semua layar), form pendaftaran, pengelola alamat (komputer & HP), pilih alamat saat mengirim.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import CustomerFormModal from "../../CustomerFormModal";
import AlamatPelanggan from "../AlamatPelanggan";
import PilihAlamatKirim from "../PilihAlamatKirim";
import CheckoutDrawer from "../../../pos/CheckoutDrawer";
import { setAccessContext } from "../../../../config/roles";
import { alamatAktif, alamatKirim, alamatSiapKirim, alamatTagih, alamatUtama, kekuranganAlamat } from "../../../../utils/alamatPelanggan";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
const mockTanya = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: jest.fn(), defaults: { headers: { common: {} } },
  },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockTanya(...a), askReason: jest.fn() }));
jest.mock("../../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled} onChange={(e) => p.onValueChange?.(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("@/components/KNDatePicker", () => ({ __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} /> }));
jest.mock("../../../../context/EntityScopeContext", () => ({
  __esModule: true, useEntityScope: () => ({ canWrite: true, writeBlockHint: "", entities: [] }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push({ root, host });
  await act(async () => { root.render(el); });
  await flush();
}
async function isi(el, value) {
  const proto = { SELECT: HTMLSelectElement, TEXTAREA: HTMLTextAreaElement }[el.tagName] || HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
}
async function klik(el) { await act(async () => { el.click(); }); await flush(); }

const WILAYAH = {
  // G1-D — ambil sendiri butuh satu tempat ambil; kota dengan satu lokasi terisi sendiri
  "/warehouse-sites": { sites: [{ id: "s_rcm", name: "Rancamalang", city_key: "bandung", city_name: "Bandung" }] },
  "/wilayah/countries": [{ code: "ID", name: "Indonesia" }],
  "/wilayah/provinces": [{ code: "32", name: "Jawa Barat" }],
  "/wilayah/regencies": [{ code: "3273", name: "Kota Bandung" }, { code: "3216", name: "Kabupaten Bekasi" }],
  "/wilayah/districts": [{ code: "327301", name: "Sukasari", postal_codes: ["40151", "40152"] }],
};
const jawab = (peta = {}) => mockGet.mockImplementation((url) => {
  const semua = { ...WILAYAH, ...peta };
  const k = Object.keys(semua).sort((a, b) => b.length - a.length).find((x) => url.includes(x));
  return Promise.resolve({ data: k ? semua[k] : [] });
});
beforeEach(() => { jawab(); mockTanya.mockResolvedValue(true); setAccessContext({ role: "x", permissions: { customer: ["view", "create", "update"] } }); });
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = [];
  [mockGet, mockPost, mockPatch, mockTanya].forEach((m) => m.mockReset());
});

const KOTA = { province: "Jawa Barat", province_code: "32", city: "Kota Bandung", city_code: "3273" };
const TOKO = { id: "a_toko", label: "Toko", recipient_name: "Rina", phone: "6281", address: "Jl. Braga 1", ...KOTA, is_primary: true };
const GUDANG = { id: "a_gudang", label: "Gudang", recipient_name: "Dedi", phone: "6282", address: "Jl. Industri 9", ...KOTA };
const LAMA = { id: "a_lama", label: "Lama", address: "Jl. Tutup 3", city: "Kota Bandung", archived_at: "2026-01-01T00:00:00Z" };
const PLG = { id: "cus_a", name: "Toko Rina", pic_name: "Rina", phone: "6281", entity_id: "ent_ksc", ...KOTA, addresses: [] };
const MGR = { id: "u_mgr", name: "Mira", role: "manager", permissions: { customer: ["view", "create", "update"], order: ["view", "create"] } };

describe("pemilih alamat", () => {
  const c = { ...PLG, addresses: [LAMA, GUDANG, TOKO] };
  test("utama, kirim, dan tagih; yang diarsipkan tidak pernah terpilih", () => {
    expect(alamatAktif(c).map((a) => a.id)).toEqual(["a_gudang", "a_toko"]);
    expect(alamatUtama(c).id).toBe("a_toko");
    expect(alamatUtama({ addresses: [LAMA, GUDANG] }).id).toBe("a_gudang");
    expect(alamatKirim(c, "a_gudang").id).toBe("a_gudang");
    expect(alamatKirim(c, "a_lama").id).toBe("a_toko");
    expect(alamatTagih(c).id).toBe("a_toko");
    expect(alamatTagih({ addresses: [TOKO, { ...GUDANG, is_billing: true }] }).id).toBe("a_gudang");
    expect(alamatUtama({ addresses: [] })).toBeNull();
    expect(alamatUtama(null)).toBeNull();
  });
  test("kekurangan alamat; penerima dan telepon boleh ikut PIC", () => {
    expect(kekuranganAlamat(TOKO, PLG)).toEqual([]);
    expect(kekuranganAlamat({ city: "Kota Bandung", address: "-" }, PLG)).toEqual(["alamat jalan"]);
    expect(kekuranganAlamat({ address: "Jl. Braga 1", city: "" }, {})).toEqual(["kota", "nama penerima", "telepon penerima"]);
    expect(alamatSiapKirim(c, "a_gudang")).toBe(true);
    expect(alamatSiapKirim(PLG, "")).toBe(false);
  });
});

describe("pendaftaran sampai kota", () => {
  const form = (p = {}) => <CustomerFormModal open editTarget={null} currentUser={MGR} salesUsers={[{ id: "u_sls", name: "Ayu" }]}
    selectedEntity="ent_ksc" onClose={() => {}} onSaved={jest.fn()} {...p} />;
  test("cukup nama, PIC, HP, dan kota; jalan dan kode pos tidak diminta", async () => {
    mockPost.mockResolvedValue({ data: { ...PLG } });
    await mount(form());
    expect(q("customer-address")).toBeNull();
    expect(q("customer-loc-postal-quick")).toBeNull();
    expect(q("customer-loc-district")).toBeNull();
    await isi(q("customer-name"), "Toko Rina"); await isi(q("customer-pic"), "Rina"); await isi(q("customer-phone"), "0812");
    await isi(q("customer-assigned-sales"), "u_sls");
    await klik(q("customer-form-submit"));
    expect(teks(q("customer-form-modal-missing"))).toBe("Lengkapi: kota.");
    expect(mockPost).not.toHaveBeenCalled();
    await isi(q("customer-loc-province"), "32"); await isi(q("customer-loc-city"), "3273");
    await klik(q("customer-form-submit"));
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/customers");
    expect(body).toMatchObject({ city: "Kota Bandung", city_code: "3273", province_code: "32" });
    expect(body.address || "").toBe("");
  });
  test("mengubah kota pelanggan tidak menyentuh alamat kirim", async () => {
    mockPatch.mockResolvedValue({ data: PLG });
    await mount(form({ editTarget: { ...PLG, segment: "Retail", assigned_sales_id: "u_sls", addresses: [TOKO, GUDANG] } }));
    await isi(q("customer-loc-city"), "3216");
    await klik(q("customer-form-submit"));
    expect(mockPatch).toHaveBeenCalledTimes(1);
    const [url, body] = mockPatch.mock.calls[0];
    expect(url).toBe("/api/customers/cus_a");
    expect(body.data).toMatchObject({ city: "Kabupaten Bekasi", city_code: "3216" });
    expect(body.data).not.toHaveProperty("addresses");
    expect(mockPost).not.toHaveBeenCalled();
  });
});

describe("pengelola alamat", () => {
  test("tambah: nama alamat, penerima, HP, jalan, kota, catatan; kecamatan dan kode pos boleh kosong", async () => {
    const onUbah = jest.fn();
    mockPost.mockResolvedValue({ data: { ...PLG, addresses: [TOKO] } });
    await mount(<AlamatPelanggan customer={PLG} onUbah={onUbah} testId="alamat" />);
    expect(teks(q("alamat"))).toMatch(/Belum ada alamat/);
    await klik(q("alamat-tambah"));
    expect(q("alamat-form-penerima").value).toBe("Rina");                 // terisi dari PIC
    await isi(q("alamat-form-nama"), "Gudang"); await isi(q("alamat-form-jalan"), "Jl. Industri 9"); await isi(q("alamat-form-catatan"), "Masuk dari belakang");
    await klik(q("alamat-form-simpan"));
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/customers/cus_a/addresses");
    expect(body).toMatchObject({ label: "Gudang", recipient_name: "Rina", address: "Jl. Industri 9", city: "Kota Bandung", notes: "Masuk dari belakang" });
    expect(onUbah).toHaveBeenCalled();
    expect(q("alamat-form")).toBeNull();
  });
  test("ubah + jadikan utama kirim + dipakai untuk faktur", async () => {
    mockPatch.mockResolvedValue({ data: PLG }); mockPost.mockResolvedValue({ data: PLG });
    await mount(<AlamatPelanggan customer={{ ...PLG, addresses: [TOKO, GUDANG] }} onUbah={() => {}} testId="alamat" />);
    expect(teks(q("alamat-a_toko"))).toMatch(/Utama kirim/);
    await klik(q("alamat-ubah-a_gudang"));
    await isi(q("alamat-form-jalan"), "Jl. Industri 10");
    await klik(q("alamat-form-utama")); await klik(q("alamat-form-tagih"));
    await klik(q("alamat-form-simpan"));
    expect(mockPatch.mock.calls[0][0]).toBe("/api/customers/cus_a/addresses/a_gudang");
    expect(mockPatch.mock.calls[0][1]).toMatchObject({ address: "Jl. Industri 10" });
    expect(mockPost.mock.calls.map((x) => x[0])).toEqual(["/api/customers/cus_a/addresses/a_gudang/primary", "/api/customers/cus_a/addresses/a_gudang/billing"]);
  });
  test("arsipkan bertanya dulu; yang diarsipkan bisa dipulihkan", async () => {
    mockPost.mockResolvedValue({ data: PLG });
    await mount(<AlamatPelanggan customer={{ ...PLG, addresses: [TOKO, GUDANG, LAMA] }} onUbah={() => {}} testId="alamat" />);
    expect(q("alamat-arsip-a_toko")).toBeNull();                         // alamat utama tidak bisa diarsipkan
    expect(q("alamat-a_lama")).toBeNull();
    mockTanya.mockResolvedValueOnce(false);
    await klik(q("alamat-arsip-a_gudang"));
    expect(mockPost).not.toHaveBeenCalled();
    await klik(q("alamat-arsip-a_gudang"));
    expect(mockPost.mock.calls[0][0]).toBe("/api/customers/cus_a/addresses/a_gudang/archive");
    await klik(q("alamat-lihat-arsip"));
    await klik(q("alamat-pulihkan-a_lama"));
    expect(mockPost.mock.calls[1][0]).toBe("/api/customers/cus_a/addresses/a_lama/restore");
  });
  test("tanpa izin ubah pelanggan: hanya baca", async () => {
    setAccessContext({ role: "x", permissions: { customer: ["view"] } });
    await mount(<AlamatPelanggan customer={{ ...PLG, addresses: [TOKO, GUDANG] }} onUbah={() => {}} testId="alamat" />);
    expect(teks(q("alamat-a_gudang"))).toMatch(/Jl\. Industri 9/);
    ["alamat-tambah", "alamat-ubah-a_gudang", "alamat-arsip-a_gudang"].forEach((id) => expect(q(id)).toBeNull());
  });
});

function Pilih({ awal, spy = () => {} }) {
  const [c, setC] = useState(awal); const [id, setId] = useState("");
  spy(c, id);
  return <PilihAlamatKirim customer={c} value={id} onChange={setId} onCustomer={setC} testId="kirim" />;
}
describe("pilih alamat saat mengirim", () => {
  test("belum ada alamat → ditambah di tempat, langsung terpilih", async () => {
    const spy = jest.fn();
    mockPost.mockResolvedValue({ data: { ...PLG, addresses: [TOKO] } });
    await mount(<Pilih awal={PLG} spy={spy} />);
    expect(teks(q("kirim"))).toMatch(/belum punya alamat kirim/);
    await klik(q("kirim-tambah"));
    await isi(q("kirim-form-jalan"), "Jl. Braga 1");
    await klik(q("kirim-form-simpan"));
    expect(q("kirim-form")).toBeNull();
    expect(spy.mock.calls.at(-1)[1]).toBe("a_toko");
    expect(teks(q("kirim-rincian"))).toMatch(/Jl\. Braga 1/);
  });
  test("dua alamat: utama terpilih, bisa diganti; alamat kurang diminta dilengkapi", async () => {
    const spy = jest.fn();
    await mount(<Pilih awal={{ ...PLG, addresses: [{ ...GUDANG, address: "" }, TOKO, LAMA] }} spy={spy} />);
    expect(spy.mock.calls.at(-1)[1]).toBe("a_toko");
    expect([...q("kirim-pilih").options].map((o) => o.value)).toEqual(["", "a_gudang", "a_toko"]);
    expect(q("kirim-kurang")).toBeNull();
    await isi(q("kirim-pilih"), "a_gudang");
    expect(teks(q("kirim-kurang"))).toMatch(/alamat jalan/);
    await klik(q("kirim-lengkapi"));
    expect(q("kirim-form-nama").value).toBe("Gudang");
  });
  test("tanpa izin ubah pelanggan: diberi tahu siapa yang melengkapi", async () => {
    setAccessContext({ role: "x", permissions: {} });
    await mount(<Pilih awal={PLG} />);
    expect(q("kirim-tambah")).toBeNull();
    expect(teks(q("kirim"))).toMatch(/Minta Admin Sales/);
  });
});

describe("checkout", () => {
  const PRODUK = { id: "p1", name: "Ceruty", sku: "C1", base_unit: "yard", price: 1000 };
  function Checkout({ awal }) {
    const [c, setC] = useState(awal); const [a, setA] = useState("");
    return <CheckoutDrawer open onClose={() => {}} cart={[{ product: PRODUK, quantity: 10, unit: "yard" }]} setCart={() => {}}
      selectedCustomer={c} setSelectedCustomer={setC} selectedAddress={a} setSelectedAddress={setA}
      onSubmitOrder={jest.fn()} settings={{ tax: { is_pkp: false } }} paymentTerms={[]} selectedEntity="ent_ksc" user={MGR} />;
  }
  test("pelanggan sampai kota: kirim diminta alamat, ambil sendiri tidak", async () => {
    jest.useFakeTimers();
    try {
      mockPost.mockResolvedValue({ data: { lines: [] } });
      await mount(<Checkout awal={PLG} />);
      expect(q("checkout-next").disabled).toBe(false);                    // langkah 1 tidak lagi menuntut alamat
      await klik(q("checkout-next"));
      await act(async () => { jest.advanceTimersByTime(1000); }); await flush();
      await klik(q("checkout-next"));
      expect(q("checkout-step-3")).not.toBeNull();
      expect(teks(q("checkout-alamat"))).toMatch(/belum punya alamat kirim/);
      expect(q("checkout-submit").disabled).toBe(true);
      expect(teks(q("checkout-submit"))).toBe("Lengkapi alamat kirim");
      await klik(q("fulfillment-ambil"));
      expect(q("checkout-alamat")).toBeNull();
      await isi(q("pickup-date-input"), "2099-01-02");
      await act(async () => { jest.advanceTimersByTime(1000); }); await flush();   // stok kota itu diperiksa ulang
      expect(q("checkout-submit").disabled).toBe(false);
    } finally { jest.useRealTimers(); }
  });
});
