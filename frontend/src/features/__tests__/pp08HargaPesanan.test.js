// PP-08 sampai PP-10 — layar harga dan syarat pesanan: satu harga untuk semua PT, pesanan berjalan hanya diingatkan, antrean luring yang harganya
// berubah, termin toko beserta sumbernya, PPN di Ubah pesanan, dan beda omzet Capaian dengan pembukuan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => () => null);

/* eslint-disable import/first */
import { HargaSesudah, SetPriceModal } from "../sales/PricelistModals";
import { hargaBaris } from "../../hooks/useEffectivePrices";
import { TerminPesanan } from "../pos/SyaratPesanan";
import { kepalaBerubah, PajakUbah } from "../orders/perubahan/PengirimanUbah";
import { teksBedaCapaian } from "../incentive/CapaianView";
import { bentrok } from "../../utils/offlineQueue";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };   // eslint-disable-line no-await-in-loop
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await flush();
}
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
const isi = async (el, v) => {
  await act(async () => { Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await flush();
};
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });   // eslint-disable-line no-await-in-loop
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset();
});

const BARIS = { product_id: "p1", product_name: "Rayon", sku: "RY-1", base_unit: "yard", global_price: 20_000, entity_price: 21_000 };
const TIAP = { pt: [{ entity_id: "a", name: "KSC", price: 21_000, source: "entity", penanda: "epr1" }, { entity_id: "b", name: "Kanda", price: 20_000, source: "global", penanda: "" }],
  pesanan_berjalan: { total: 2, items: [{ id: "s1", number: "SO-1", customer_name: "Toko A", price: 19_000, unit: "yard" }] } };

test("Harga per PT: Semua PT dikirim sebagai satu simpanan, pesanan berjalan hanya diingatkan", async () => {
  mockGet.mockResolvedValue({ data: TIAP }); mockPost.mockResolvedValue({ data: {} });
  const simpan = jest.fn();
  await mount(<SetPriceModal row={BARIS} entityId="a" entityName="KSC" onClose={() => {}} onSaved={simpan} />);
  expect(q("pl-tiap-pt").textContent).toMatch(/Kanda \(ikut global\)/);
  expect(q("pl-pesanan-berjalan").textContent).toMatch(/2 pesanan berjalan tetap memakai harga yang sudah disepakati/);
  expect(q("pl-pesanan-berjalan").querySelector("input")).toBeNull();   // tidak ada yang bisa dicentang
  await klik([...q("pl-lingkup").querySelectorAll("button")].find((b) => /Semua PT/.test(b.textContent)));
  await klik(q("pl-setprice-save"));
  expect(mockPost.mock.calls[0][1]).toMatchObject({ product_id: "p1", entity_id: "a", sell_price: 21_000, semua_pt: true, dilihat: { sell_price: 21_000, penanda: { a: "epr1", b: "" } } });
  expect(simpan).toHaveBeenCalledWith(true);
});

test("Semua PT: harga PT lain diganti orang lain sesudah layar dibuka → tidak tersimpan, disebut, dan simpanan berikutnya memakai penanda terbaru", async () => {
  mockGet.mockResolvedValue({ data: TIAP });
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: "Harga Kanda sudah diubah Rina (10.05 WIB) sejak layar ini dibuka.",
    isian: [{ field: "harga_b", label: "Harga Kanda", oleh: "Rina", pada: "10.05 WIB" }], terkini: { harga_b: 52_000, penanda: { a: "epr1", b: "epr9" } } } } } }).mockResolvedValue({ data: {} });
  const simpan = jest.fn();
  await mount(<SetPriceModal row={BARIS} entityId="a" entityName="KSC" onClose={() => {}} onSaved={simpan} />);
  await klik(q("pl-setprice-save"));
  expect(simpan).not.toHaveBeenCalled();
  expect(document.body.textContent).toMatch(/Harga Kanda sudah diubah Rina/);
  expect(document.body.textContent).toMatch(/52\.000/);
  await klik([...document.body.querySelectorAll("button")].find((b) => /Tetap/.test(b.textContent)));
  await klik(q("pl-setprice-save"));
  expect(mockPost.mock.calls[1][1].dilihat.penanda).toEqual({ a: "epr1", b: "epr9" });
  expect(simpan).toHaveBeenCalled();
});

test("Harga bertanggal akhir: yang dipakai sesudahnya disebut sebelum disimpan", async () => {
  const pt = (h, sumber) => ({ price: 1, source: "entity", sesudah: { price: h, source: sumber } });
  mockGet.mockResolvedValue({ data: { pt: [{ entity_id: "a", name: "KSC", ...pt(20_000, "global") }, { entity_id: "b", name: "Kanda", ...pt(42_000, "entity") }] } });
  await mount(<HargaSesudah productId="p1" mulai="2026-12-29" sampai="2027-01-05" entityId="a" semua={false} unit="yard" />);
  expect(mockGet.mock.calls[0][1].params).toEqual({ product_id: "p1", mulai: "2026-12-29", sampai: "2027-01-05" });
  expect(q("pl-sesudah").textContent).toMatch(/dipakai harga global Rp\s20\.000 per yard, bukan harga PT yang berlaku sekarang/);
  document.body.innerHTML = "";
  await mount(<HargaSesudah productId="p1" mulai="2026-12-29" sampai="2027-01-05" entityId="a" semua unit="yard" />);
  expect(q("pl-sesudah").textContent).toMatch(/harga global Rp\s20\.000 di KSC, harga terjadwal berikutnya Rp\s42\.000 di Kanda/);
  document.body.innerHTML = "";
  await mount(<HargaSesudah productId="p1" mulai="2026-12-29" sampai="" entityId="a" semua={false} unit="yard" />);
  expect(q("pl-sesudah")).toBeNull();
});

test("Harga di bawah harga pokok: server minta alasan, isian alasannya muncul", async () => {
  mockGet.mockResolvedValue({ data: { pt: [] } });
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "DI_BAWAH_MODAL", message: "Harga di bawah harga pokok. Isi alasannya." } } } });
  await mount(<SetPriceModal row={BARIS} entityId="a" entityName="KSC" onClose={() => {}} onSaved={() => {}} />);
  expect(q("pl-input-alasan")).toBeNull();
  await klik(q("pl-setprice-save"));
  expect(q("pl-input-alasan")).not.toBeNull();
});

test("Antrean luring: harga yang berubah disetujui pemesannya, hanya baris itu yang membawa harga baru", () => {
  const it = { galat: { kode: "HARGA_BERUBAH", harga: [{ product_id: "p1", unit: "yard", lama: 20_000, baru: 22_000 }] } };
  const b = bentrok(it);
  expect([b.ya, b.tidak]).toEqual(["Setuju harga baru", "Hapus pesanan ini"]);
  expect(b.isi({ customer_id: "c", items: [{ product_id: "p1", unit: "yard", harga_dilihat: 20_000 }, { product_id: "p2", unit: "yard", harga_dilihat: 5 }] }, it.galat))
    .toEqual({ customer_id: "c", items: [{ product_id: "p1", unit: "yard", harga_dilihat: 22_000 }, { product_id: "p2", unit: "yard", harga_dilihat: 5 }] });
});

test("Antrean luring: termin dan PPN yang berubah disetujui dalam satu jawaban bersama harganya", () => {
  const syarat = { payment_term_code: "CASH", tanpa_ppn: false, kalimat: "Syarat toko ini sudah berubah." };
  const b = bentrok({ galat: { kode: "SYARAT_BERUBAH", harga: [], syarat } });
  expect(b.ya).toBe("Setuju syarat baru");
  const isiLama = { items: [{ product_id: "p1", unit: "yard", harga_dilihat: 5 }], syarat_dilihat: { payment_term_code: "NET14", tanpa_ppn: true } };
  expect(b.isi(isiLama, { harga: [], syarat })).toEqual({ ...isiLama, syarat_dilihat: { payment_term_code: "CASH", tanpa_ppn: false } });
  expect(bentrok({ galat: { kode: "HARGA_BERUBAH", harga: [{ product_id: "p1", unit: "yard", baru: 6 }], syarat } }).isi(isiLama, { harga: [{ product_id: "p1", unit: "yard", baru: 6 }], syarat }))
    .toEqual({ items: [{ product_id: "p1", unit: "yard", harga_dilihat: 6 }], syarat_dilihat: { payment_term_code: "CASH", tanpa_ppn: false } });
});

test("Harga baris keranjang: faktor enam angka seperti server, minimum dalam satuan dasar, harga hitungan server didahulukan", () => {
  const p = { id: "p1", base_unit: "yard", price: 40_000 };
  const peta = { p1: { price: 35_000, source: "special_approval", min_quantity: 100, entity_price: 40_000, global_price: 41_000 } };
  expect(hargaBaris({ product: p, unit: "meter", quantity: 92 }, peta).harga).toBe(Math.round(35_000 * 1.093613 * 100) / 100);   // 92 meter = 100,6 yard
  expect(hargaBaris({ product: p, unit: "meter", quantity: 91 }, peta).harga).toBe(43_744.52);                                       // 91 meter = 99,5 yard
  expect(hargaBaris({ product: p, unit: "yard", quantity: 5 }, { p1: { price: 1, source: "entity", harga_satuan: 39_999.5 } }).harga).toBe(39_999.5);
  expect(hargaBaris({ product: p, unit: "yard", quantity: 5 }).harga).toBe(40_000);
});

test("Termin: sumber dari kartu toko disebut; yang di luar kartu diberi peringatan", async () => {
  const s = { kode: "NET14", setKode: () => {}, pilihan: [{ code: "NET14", name: "Tempo 14 hari" }], uangMuka: 0, dipilih: false,
    bawaan: { code: "NET14", sumber_label: "kartu toko", catatan: "" }, terpilih: null };
  await mount(<TerminPesanan s={s} />);
  expect(q("payment-term-select-asal").textContent).toBe("Dari kartu toko.");
  expect(q("payment-term-select-catatan")).toBeNull();
  document.body.innerHTML = "";
  await mount(<TerminPesanan s={{ ...s, dipilih: true, terpilih: { code: "NET30", peringatan: "Kartu toko ini tidak membolehkan tempo." } }} />);
  expect(q("payment-term-select-catatan").textContent).toMatch(/tidak membolehkan tempo/);
});

test("Ubah pesanan: PPN hanya untuk PT PKP, alasannya ikut bersama perubahannya, dan terkunci sesudah faktur pajak terbit", async () => {
  const order = { id: "s1", tax_override: "", fulfillment_method: "kirim", is_pkp: true };
  function Host({ faktur }) {
    const [x, setX] = React.useState({});
    return <><PajakUbah order={order} isian={x} setIsian={setX} faktur={faktur} /><pre data-testid="jadi">{JSON.stringify(kepalaBerubah(order, x, "", { addresses: [] }))}</pre></>;
  }
  await mount(<Host />);
  expect(q("ubah-ppn-alasan")).toBeNull();
  await isi(q("ubah-ppn"), "non_ppn"); await isi(q("ubah-ppn-alasan"), "kawasan berikat");
  expect(JSON.parse(q("jadi").textContent)).toEqual({ tax_override: "non_ppn", tax_override_reason: "kawasan berikat" });
  await isi(q("ubah-ppn"), "ppn");
  expect(JSON.parse(q("jadi").textContent)).toEqual({});
  document.body.innerHTML = "";
  await mount(<Host faktur="FKT-9" />);
  expect(q("ubah-ppn").disabled).toBe(true);
  expect(q("ubah-ppn-terkunci").textContent).toMatch(/FKT-9 sudah terbit/);
  document.body.innerHTML = "";
  await mount(<PajakUbah order={{ ...order, is_pkp: false }} isian={{}} setIsian={() => {}} />);
  expect(q("ubah-pajak")).toBeNull();
});

test("Capaian: beda dengan pembukuan dijelaskan, dan diam bila sama atau disamarkan", () => {
  expect(teksBedaCapaian({ capaian_diff: -238_420 })).toMatch(/Rp\s238\.420 lebih kecil dari pembukuan/);
  expect([teksBedaCapaian({ capaian_diff: 0 }), teksBedaCapaian(null), teksBedaCapaian({ capaian_diff: "••••" })]).toEqual(["", "", ""]);
});
