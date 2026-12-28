/** VP-3 — satu warna dari beberapa pemasok bagi yang berjualan: satu pilihan, versinya bernomor, jumlahnya tidak dijumlah diam-diam. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../services/apiClient";
import PilihVersi, { TandaVersi, versiKurang, versiTerpilih } from "../../components/VersiWarna";
import { sumFigures } from "../../components/StockFigures";
import { groupByTemplate, satukanVersi } from "../../utils/variants";
import { terapkanVersi, usePilihanVersi } from "../pos/pilihanVersi";
import { hargaKartu } from "../pos/hargaKartu";
import OrderVersiWarna from "../orders/OrderVersiWarna";
import { susunPermintaan, perluPenyetujuVersi } from "../orders/perubahan/perubahanApi";
import { barangKeranjang } from "../../utils/rencanaKirim";
import { jawab, pertanyaan } from "../mobile/antrean/isianAntrean";
import * as konfirmasi from "../../services/confirmService";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), defaults: { headers: { common: {} } } } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async (kali = 3) => { for (let i = 0; i < kali; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 40)); }); };
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(); };
let root; let wadah;
const tampil = async (el) => {
  if (!root) { wadah = document.createElement("div"); document.body.appendChild(wadah); root = createRoot(wadah); }
  await act(async () => { root.render(el); }); await tunggu();
};
beforeEach(() => { axios.get.mockReset(); axios.post.mockReset(); });
afterEach(async () => { await act(async () => root?.unmount()); root = undefined; document.body.innerHTML = ""; });

const angka = (qty, rolls = 1) => ({ stock_figures: { unit: "yard", low_stock_qty: 10, local: { qty, rolls }, global: { qty, rolls }, own: { qty, rolls } } });
const v = (id, versi, warna, qty, lain = {}) => ({ id, template_id: "t", name: `KATUN ${warna}`, color: warna, variant_attrs: { color: warna }, versi_pemasok: versi,
  kelompok_jual: `t:${warna}`, available_qty: qty, entity_available_qty: qty, roll_count: 1, price: 30000, base_unit: "yard", versi_warna: { nomor: versi, jumlah: 2 }, ...angka(qty), ...lain });

test("warna dari dua pemasok jadi satu pilihan, versinya tetap terpisah", () => {
  const isi = [v("a", 1, "MERAH", 800), v("b", 2, "MERAH", 450), v("c", 1, "BIRU", 10)];
  const [g] = groupByTemplate(isi);
  expect(g.variants.map((x) => [x.id, x.versi?.map((y) => y.id)])).toEqual([["a", ["a", "b"]], ["c", undefined]]);
  expect([g.variants[0].available_qty, g.totalAvailable, g.totalRolls]).toEqual([800, 1260, 3]);   // pilihannya tidak menjumlah; angka artikel memuat semuanya
  expect(sumFigures(g.variants).global).toMatchObject({ qty: 1260, rolls: 3 });
  expect(hargaKartu(g, { a: { price: 100 }, b: { price: 120 }, c: { price: 100 } })).toMatchObject({ effMin: 100, effMax: 120 });
});

test("satu pemasok: daftar pilihannya sama persis", () => {
  const isi = [v("a", 1, "MERAH", 8), v("c", 1, "BIRU", 10), { id: "x", template_id: "t2", name: "LAMA", available_qty: 1 }];
  expect(satukanVersi(isi)).toEqual(isi);
});

test("yang melihat mutu: mutu berbeda bukan versi yang sama", () => {
  const isi = [v("a", 1, "MERAH", 8, { grade: "A" }), v("b", 2, "MERAH", 9, { grade: "A" }), v("c", 1, "MERAH", 3, { grade: "B" })];
  expect(satukanVersi(isi).map((x) => [x.grade, x.versi?.length || 1])).toEqual([["A", 2], ["B", 1]]);
  const tanpa = groupByTemplate(isi.map(({ grade, ...x }) => x))[0].variants;      // mutunya disembunyikan server
  expect(tanpa).toHaveLength(1);
  expect(tanpa[0].versi.map((x) => (x.merged_members || [x]).map((m) => m.id))).toEqual([["a", "c"], ["b"]]);
});

const BARIS = { product_id: "a", product_ids: ["a", "b"], key: "t:MERAH", unit: "yard", text: "2 versi warna: 800 yard dan 450 yard. Warnanya bisa sedikit beda.", price_differs: false,
  versions: [{ versi: 1, label: "Versi 1", product_id: "a", siap: 800, datang: 0, price: 30000, product: { id: "a", name: "KATUN MERAH", base_unit: "yard", versi_warna: { nomor: 1, jumlah: 2 } } },
    { versi: 2, label: "Versi 2", product_id: "b", siap: 450, datang: 0, price: 31000, product: { id: "b", name: "KATUN MERAH", base_unit: "yard", price: 31000, versi_warna: { nomor: 2, jumlah: 2 } } }],
  chosen: { product_id: "b", versi: 2, reason: "Versi ini yang terakhir dikirim ke toko ini." } };
const usul = (isi) => isi.map(([product_id, quantity]) => ({ product_id, quantity }));
const RENCANA = { lines: [BARIS], problems: [{ code: "VERSI_TIDAK_CUKUP", key: "t:MERAH", product_id: "a", text: "KATUN MERAH 1.000 yard: versi 1 ada 800 yard dan versi 2 ada 450 yard.",
  proposals: { split: usul([["a", 1000]]), wait: usul([["a", 1000]]), approved_mix: usul([["a", 800], ["b", 200]]) } }],
options: [{ key: "split", label: "Bagi kiriman", help: "" }, { key: "approved_mix", label: "Toko sudah setuju campur versi", help: "" }], note: "" };

test("versi yang dipakai: pilihan orangnya, lalu saran server", () => {
  const [warna] = satukanVersi([v("a", 1, "MERAH", 800), v("b", 2, "MERAH", 450)]);
  expect(versiTerpilih(warna, null).id).toBe("a");
  expect(versiTerpilih(warna, { baris: BARIS }).id).toBe("b");
  expect(versiTerpilih(warna, { baris: BARIS }, 1).id).toBe("a");
  const satu = v("c", 1, "BIRU", 1, { versi_warna: undefined });
  expect(versiTerpilih(satu, null)).toBe(satu);
});

test("teks jumlah tiap versi, sebab sarannya, dan peringatan bila kurang", async () => {
  const pilih = jest.fn();
  await tampil(<PilihVersi jawaban={{ baris: BARIS, masalah: null }} nomor={2} onPilih={pilih} />);
  expect(q("versi-warna-teks").textContent).toContain("800 yard dan 450 yard");
  expect(q("versi-warna-sebab").textContent).toContain("terakhir dikirim");
  await klik("versi-warna-1");
  expect(pilih).toHaveBeenCalledWith(1);
  await tampil(<PilihVersi jawaban={{ baris: BARIS, masalah: RENCANA.problems[0] }} nomor={1} onPilih={pilih} qty={1000} />);
  expect(q("versi-warna-kurang").textContent).toContain("Versi 1 hanya 800 yard");
  await tampil(<PilihVersi jawaban={{ baris: { ...BARIS, versions: BARIS.versions.slice(0, 1) } }} nomor={1} onPilih={pilih} />);
  expect(q("versi-warna")).toBeNull();
  await tampil(<><TandaVersi barang={{}} testId="t0" /><TandaVersi barang={BARIS.versions[1].product} testId="t1" /></>);
  expect(q("t0")).toBeNull();
  expect(q("t1").textContent).toContain("Versi 2");
});

const CART = [{ product: { id: "z", name: "LAIN", base_unit: "yard" }, quantity: 5, unit: "yard" }, { product: { id: "a", name: "KATUN MERAH", base_unit: "yard", image: "x.png", versi_warna: { nomor: 1, jumlah: 2 } }, quantity: 1000, unit: "yard" }];

test("pilihan diterapkan ke keranjang yang ditampilkan dan dikirim", () => {
  expect(terapkanVersi(CART, RENCANA, "")).toBe(CART);
  expect(terapkanVersi(CART, RENCANA, "split").map((i) => [i.product.id, i.quantity])).toEqual([["z", 5], ["a", 1000]]);
  const c = terapkanVersi(CART, RENCANA, "approved_mix");
  expect(c.map((i) => [i.product.id, i.quantity, i.asal_id])).toEqual([["z", 5, undefined], ["a", 800, undefined], ["b", 200, "a"]]);
  expect(c[2].product).toMatchObject({ price: 31000, image: "x.png", versi_warna: { nomor: 2 } });
  const meter = terapkanVersi([{ ...CART[1], quantity: 914.4, unit: "meter" }], RENCANA, "approved_mix");
  expect(meter.map((i) => [i.quantity, i.unit])).toEqual([[731.52, "meter"], [182.88, "meter"]]);
});

function Uji({ cart }) {
  const x = usePilihanVersi({ open: true, cart });
  return <p data-testid="uji">{x.cart === cart ? "sama" : "beda"} {String(x.wajib)}</p>;
}

test("keranjang satu versi tidak menghubungi server", async () => {
  await tampil(<Uji cart={[CART[0]]} />);
  await tunggu(12);
  expect(axios.post).not.toHaveBeenCalled();
  expect(q("uji").textContent).toContain("sama false");
});

describe("detail pesanan", () => {
  const user = { permissions: { finance_amendment: ["propose"], order: ["update"] } };
  const order = { id: "so1", status: "reserved", items: [{ product_id: "a", versi_warna: 1, reserved_qty: 80, unit: "yard" }, { product_id: "b", versi_warna: 2, reserved_qty: 20, unit: "yard" }] };
  const setuju = { id: "v1", jenis: "campur", product_ids: ["a", "b"], versi: [1, 2], product_name: "KATUN MERAH", approved_by: "Bu Rina", by: "Andi", at: "2026-12-28T03:00:00+00:00", note: "" };
  test("pesanan tanpa versi tidak memuat apa pun", async () => {
    await tampil(<OrderVersiWarna order={{ id: "x", items: [{ product_id: "a" }] }} user={user} />);
    expect(wadah.innerHTML).toBe("");
    expect(axios.get).not.toHaveBeenCalled();
  });

  test("sisa ditawarkan versi lain dengan nama orang toko", async () => {
    axios.get.mockResolvedValue({ data: { can_record: true, approvals: [], held: [], locked: "", waiting: [{ product_id: "a", product_name: "KATUN MERAH", versi: 1, qty: 20, unit: "yard", text: "20 yard menunggu versi 1. Versi 2 ada 45 yard.",
      others: [{ product_id: "b", versi: 2, label: "Versi 2", siap: 45 }] }] } });
    axios.post.mockResolvedValue({ data: { status: "berlaku", message: "Persetujuan dicatat." } });
    jest.spyOn(konfirmasi, "askText").mockResolvedValue("Bu Rina");
    await tampil(<OrderVersiWarna order={order} user={user} />);
    await klik("order-versi-tawarkan-2");
    expect(axios.post).toHaveBeenCalledWith("/api/sales-orders/so1/versi-approval", { product_id: "a", to_product_id: "b", approved_by: "Bu Rina" });
    expect(q("order-versi-pesan").textContent).toContain("Persetujuan dicatat.");
  });

  test("persetujuan dicabut dengan versi yang dipertahankan dan alasannya", async () => {
    axios.get.mockResolvedValue({ data: { can_record: true, approvals: [setuju], held: [], waiting: [], locked: "" } });
    axios.post.mockResolvedValue({ data: { status: "berlaku", message: "Persetujuan dicabut." } });
    jest.spyOn(konfirmasi, "askChoice").mockResolvedValue("a");
    jest.spyOn(konfirmasi, "askText").mockResolvedValue("Warnanya beda");
    await tampil(<OrderVersiWarna order={order} user={user} />);
    await klik("order-versi-cabut-v1");
    expect(axios.post).toHaveBeenCalledWith("/api/sales-orders/so1/versi-approval/v1/cabut", { reason: "Warnanya beda", keep_product_id: "a" });
    axios.get.mockResolvedValue({ data: { can_record: false, approvals: [setuju], held: [], waiting: [], locked: "" } });
    await tampil(<OrderVersiWarna order={{ ...order, updated_at: "2" }} user={{ permissions: {} }} />);
    expect(q("order-versi-cabut-v1")).toBeNull();
    expect(q("order-versi-riwayat-v1").textContent).toContain("Bu Rina (toko) setuju KATUN MERAH memakai versi 1 dan versi 2");
  });
});

test("ubah pesanan mengirim nama orang toko hanya bila cukup", () => {
  const isi = { order: { items: [] }, header: {}, baris: {}, tambah: [], rollKotaLain: "", alasan: "", catatan: "" };
  expect(susunPermintaan({ ...isi, penyetuju: "Bu" }).versi_approval).toBeUndefined();
  expect(susunPermintaan({ ...isi, penyetuju: " Bu Rina " }).versi_approval).toEqual({ approved_by: "Bu Rina" });
  expect(perluPenyetujuVersi({ response: { data: { detail: { code: "VERSI_PERLU_SETUJU", message: "x" } } } })).toMatchObject({ message: "x" });
  expect(perluPenyetujuVersi({ response: { data: { detail: "x" } } })).toBeNull();
});

test("pesanan dari HP yang ditolak dijawab di antrean", () => {
  const it = { data: { items: [{ product_id: "a", quantity: 5 }] }, galat: { kode: "VERSI_TIDAK_CUKUP", opsi: [{ key: "split" }] } };
  expect([pertanyaan(it), pertanyaan({ galat: { ...it.galat, kode: "SINGLE_LOT_NOT_ENOUGH" } }), pertanyaan({ galat: { kode: "VERSI_CAMPUR" } })]).toEqual(["versi", "", ""]);
  expect(jawab({ data: it.data }, "versi", { key: "approved_mix", approved_by: " Bu Rina " }).data).toMatchObject({ versi_choice: "approved_mix", versi_approval: { approved_by: "Bu Rina" } });
  expect(jawab({ data: it.data }, "versi", { key: "split" }).data).toMatchObject({ versi_choice: "split", versi_approval: null });
});

test("roll pilihan yang keburu diambil: antrean punya jawaban yang maju, baris lain tidak berubah", async () => {
  const opsi = [{ key: "roll_lain", product_id: "a", label: "Pakai roll lain, jumlahnya sama", help: "Gudang yang memilih rollnya.", sebab: "Roll RL-1 sudah tidak tersedia." }];
  const items = [{ product_id: "a", quantity: 60, purchase_mode: "roll", roll_lines: [{ roll_id: "r1", take_qty: 60 }] }, { product_id: "z", quantity: 9, purchase_mode: "roll", roll_lines: [{ roll_id: "r9", take_qty: 9 }] }];
  const it = { key: "k1", label: "Pesanan CV Kaos", url: "/api/sales-orders", baris: ["MAUVE", "LINEN"], data: { items }, galat: { kode: "ROLL_PILIHAN_DITOLAK", detail: "Hapus MAUVE dari keranjang.", opsi } };
  expect(pertanyaan(it)).toBe("roll");
  expect(jawab({ data: it.data }, "roll", { key: "roll_lain" }, opsi).data).toEqual({ items: [{ product_id: "a", quantity: 60 }, items[1]] });
  const AntreanIsianModal = require("../mobile/antrean/AntreanIsianModal").default;
  const kotak = document.createElement("div"); document.body.appendChild(kotak);
  const akar = createRoot(kotak);
  await act(async () => { akar.render(<AntreanIsianModal item={it} onClose={() => {}} />); });
  const ambil = (id) => document.querySelector(`[data-testid="${id}"]`);
  expect(ambil("antrean-isian-sebab").textContent).toBe("Roll RL-1 sudah tidak tersedia.");
  expect(document.body.textContent).not.toMatch(/keranjang|ubah jumlahnya/);
  expect(ambil("antrean-isian-kirim").disabled).toBe(true);
  await act(async () => { ambil("antrean-pilihan-roll_lain").click(); });
  expect(ambil("antrean-isian-kirim").disabled).toBe(false);
  await act(async () => { akar.unmount(); }); kotak.remove();
});

test("versi yang tidak cukup sendirian tidak disuruh menggenapkan roll dulu; yang cukup tetap", () => {
  const j = { baris: BARIS, masalah: RENCANA.problems[0] };
  expect([versiKurang(j, 1, 1000), versiKurang(j, 1, 800), versiKurang({ baris: BARIS, masalah: null }, 1, 1000), versiKurang(null, 0, 5)]).toEqual([true, false, false, false]);
  // kedua layar rincian memakainya sebelum membuka "Genapkan ke roll utuh"
  const fs = require("fs"), path = require("path");
  ["components/ProductQuickView.jsx", "features/sales/mobile/MobileQuickView.jsx"].forEach((f) =>
    expect(fs.readFileSync(path.join(__dirname, "../..", f), "utf8")).toMatch(/if \(!versiKurang\([^)]*\) && adaDiPt && rollCount > 0/));
});

test("membagi kiriman: dua baris warna yang sama dibedakan versinya", () => {
  const b = (id, n) => ({ product: { id, name: "CERUTY MAUVE", base_unit: "yard", versi_warna: { nomor: n, jumlah: 2 } }, quantity: 5 });
  expect(barangKeranjang([b("a", 1), b("b", 2), { product: { id: "c", name: "LINEN" }, quantity: 1 }]).map((x) => x.nama)).toEqual(["CERUTY MAUVE, Versi 1", "CERUTY MAUVE, Versi 2", "LINEN"]);
});

test("pesanan dalam meter yang dibagi dua versi: jumlah seluruhnya tidak bergeser 0,01", () => {
  const produk = (id) => ({ id, name: "MAUVE", base_unit: "yard", kelompok_jual: "t:1", versi_warna: { nomor: 1, jumlah: 2 } });
  const f = 1.0936133;
  const m = { product_id: "a", key: "t:1", versi: [{ product_id: "a", siap: 506 }, { product_id: "b", siap: 150 }],
    proposals: { approved_mix: [{ product_id: "a", quantity: 506 }, { product_id: "b", quantity: Math.round((550 * f - 506) * 100) / 100 }] } };
  const rencana = { problems: [m], options: [{ key: "approved_mix" }], lines: [{ key: "t:1", product_ids: ["a", "b"], versions: [{ product_id: "a", product: produk("a") }, { product_id: "b", product: produk("b") }] }] };
  const hasil = terapkanVersi([{ product: produk("a"), quantity: 550, unit: "meter" }], rencana, "approved_mix");
  expect(hasil.map((x) => x.product.id)).toEqual(["a", "b"]);
  expect(Math.round(hasil.reduce((s, x) => s + x.quantity, 0) * 100) / 100).toBe(550);
  expect(hasil[0].quantity * f).toBeLessThanOrEqual(506);
});
