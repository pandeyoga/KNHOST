/**
 * PP-12 — form Buat tagihan pemasok: isinya terisi dari PO (diskon, PPN), hitungannya sama dengan server (angka yang sama diuji di
 * `backend/tests_mem/test_GB_PP12_tagihan_po.py`), satu faktur beberapa PO, satu barang dua harga, bukti, dan barang yang belum datang.
 */
import { act } from "react";
import { createRoot } from "react-dom/client";
import VendorBillCreateModal from "../VendorBillCreateModal";
import { barisDariPo, hitungTagihanPo, ppnDari, labelDitahan } from "../tagihanPo";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => {
  const api = { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } };
  return { __esModule: true, API: "/api", default: api };
});
jest.mock("../../../components/KNSelect", () => ({ __esModule: true, default: ({ value, onValueChange, options = [], "data-testid": id }) => (
  <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}>
    <option value="" />{options.filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>) }));
jest.mock("../../admin/po/POReceiptVariancePanel", () => ({ __esModule: true, default: () => null }));
jest.mock("../GrnDocVariance", () => ({ __esModule: true, default: () => null }));

const PPN = { efektif: 11, mode: "excluded", satuan: "dua_desimal", sebab: "" };
const TOL = { qty_pct: 0, price_pct: 5, value_rp: 50000, max_rp: 1000000 };
const teks = (v) => (v === "" || v == null ? "" : String(v));
const isiPo = (id, lain = {}, barang = {}) => ({
  po_id: id, po_number: `KSC/${id}`, supplier_id: "s1", supplier_name: "Latihan", entity_id: "ent_ksc", receipt_variances: [], tolerances: TOL, ppn: PPN,
  order_discount_percent: 0, wajib_lampiran: false,
  items: [{ po_line_id: "L1", line_no: 1, product_id: "p1", product_name: "Grey", sku: "G-1", ordered_qty: 1000, received_qty: 1000, already_billed_qty: 0,
    billable_received: 1000, po_price: 10000, po_net_price: 10000, discount_percent: 0, unit: "meter", satuan: [{ unit: "meter", faktor: 1 }], ...barang }], ...lain });
const hitung = (ctx, ubah = {}, opsi = {}) => hitungTagihanPo(ctx.items.map((it) => ({ ...barisDariPo(ctx, it, teks), ...ubah })),
  { tol: ctx.tolerances, diskonPesanan: ctx.order_discount_percent, ppn: ctx.ppn, ...opsi });

describe("hitungan sama dengan server", () => {
  test.each([
    ["diskon barang", {}, { discount_percent: 10, po_net_price: 9000 }, 9990000, 990000],
    ["diskon pesanan", { order_discount_percent: 10 }, { po_net_price: 9000 }, 9990000, 990000],
    ["keduanya", { order_discount_percent: 5 }, { discount_percent: 10, po_net_price: 8550 }, 9490500, 940500],
    ["harga termasuk PPN", { ppn: { ...PPN, mode: "included" } }, { po_net_price: 10000 / 1.11 }, 10000000, 990990.99],
    ["PT bukan PKP", { ppn: { ...PPN, efektif: 0, sebab: "PT ini bukan PKP" } }, {}, 10000000, 0],
  ])("%s", (_n, kepala, barang, total, ppn) => {
    const h = hitung(isiPo("po1", kepala, barang));
    expect([h.total, h.ppn, h.overall]).toEqual([total, ppn, "matched"]);
  });

  test.each([[10000001, "matched"], [10040000, "matched"], [10400000, "matched"], [10600000, "warning"], [9300000, "warning"]])("faktur %d lawan PO 10.000.000 → %s", (harga, hasil) => {
    const ctx = isiPo("po1", {}, { billable_received: 1, received_qty: 1, po_price: 10000000, po_net_price: 10000000 });
    expect(hitung(ctx, { price: teks(harga) }).overall).toBe(hasil);
  });

  test("persennya kecil, rupiahnya di atas batas → minta persetujuan", () => {
    const h = hitung(isiPo("po1", {}, { billable_received: 6000, received_qty: 6000, po_price: 27500, po_net_price: 27500 }), { price: "28500" });
    expect([h.overall, h.lewatMaks, h.selisihTotal]).toEqual(["warning", true, 6000000]);
  });

  test("satuan faktur beda dari PO: nilainya menurut faktur, jumlahnya cocok", () => {
    const ctx = isiPo("po1", {}, { unit: "yard", po_price: 9144, po_net_price: 9144, satuan: [{ unit: "yard", faktor: 1 }, { unit: "meter", faktor: 1 / 0.9144 }] });
    const h = hitung(ctx, { satuan_faktur: "meter", billed_qty: "914.4", price: "10000" });
    expect([h.gross, h.overall]).toEqual([9144000, "matched"]);
  });

  test("pembulatan satuan bukan kelebihan; lewat dari itu tetap kelebihan", () => {
    const ctx = isiPo("po1", {}, { unit: "yard", billable_received: 333.33, received_qty: 333.33, po_price: 9144, po_net_price: 9144,
      satuan: [{ unit: "yard", faktor: 1 }, { unit: "meter", faktor: 1 / 0.9144 }] });
    expect(hitung(ctx, { satuan_faktur: "meter", billed_qty: "304.8", price: "10000" }).overall).toBe("matched");
    expect(hitung(ctx, { satuan_faktur: "meter", billed_qty: "304.9", price: "10000" }).overall).toBe("warning");
  });

  test("barang gratis di PO yang difaktur berharga → minta persetujuan", () => {
    const h = hitung(isiPo("po1", {}, { discount_percent: 100, po_net_price: 0 }), { discount_percent: "0" });
    expect([h.overall, h.rows[0].gratisDiPo, h.selisihTotal]).toEqual(["warning", true, 10000000]);
  });

  test("faktur dipecah: selisihnya dijumlah bersama faktur PO ini yang sebelumnya", () => {
    const ctx = isiPo("po1", {}, { po_price: 100000, po_net_price: 100000 });
    const lima = { billed_qty: "50", price: "105000" };
    expect(hitung(ctx, lima, { sebelumnya: { po1: 750000 } }).overall).toBe("matched");
    expect(hitung(ctx, lima, { sebelumnya: { po1: 1000000 } })).toMatchObject({ overall: "warning", lewatMaks: true, selisihTotal: 1250000 });
    expect(hitung(ctx, { ...lima, price: "100000.02" }, { sebelumnya: { po1: 1000000 } }).overall).toBe("matched");   // beda pembulatan saja
  });

  test("batas PPN dibulatkan ke rupiah penuh", () => {
    expect(ppnDari(417050, PPN)).toEqual({ hitungan: 45875.5, batas: 45876 });
    expect(ppnDari(10000000, PPN)).toEqual({ hitungan: 1100000, batas: 1100000 });
  });
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let roots = [];
const flush = async () => { for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
async function isi(id, v) {
  const el = q(id);
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, String(v));
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
}
let PO;
const jadi = jest.fn();
beforeEach(() => {
  jest.clearAllMocks();
  PO = { po1: isiPo("po1"), po2: isiPo("po2", {}, { billable_received: 500, received_qty: 500 }) };
  mockGet.mockImplementation((url) => Promise.resolve({ data: PO[url.split("/")[3]] || {} }));
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/submit") ? { id: "vb1", status: "posted" } : { id: "vb1", bill_number: "VB-1" } }));
});
afterEach(() => { roots.forEach((r) => act(() => r.unmount())); roots = []; document.body.innerHTML = ""; });
async function buka(prop = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  const pos = ["po1", "po2"].map((id) => ({ id, po_number: `KSC/${id}`, supplier_id: "s1", supplier_name: "Latihan", entity_id: "ent_ksc" }));
  await act(async () => { root.render(<VendorBillCreateModal open pos={pos} selectedEntity="ent_ksc" onClose={() => {}} onCreated={jadi} {...prop} />); });
  await flush();
}

describe("form Buat tagihan pemasok", () => {
  test("dibuka dari PO: terisi, dan yang terkirim hanya isi fakturnya (tanpa cara pencocokan)", async () => {
    await buka({ poAwal: "po1" });
    expect(q("vb-item-price-0").value.replace(/\D/g, "")).toBe("10000");
    expect(q("vb-match-mode")).toBeNull();
    await isi("vb-invoice-input", "INV-1");
    await klik("vb-submit-now");
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/vendor-bills");
    expect(body).toMatchObject({ po_id: "po1", supplier_invoice_no: "INV-1", submit_now: true, items: [{ product_id: "p1", po_id: "po1", po_line_id: "L1", billed_qty: 1000, price: 10000 }] });
    expect(body).not.toHaveProperty("match_mode");
    expect(jadi).toHaveBeenCalledTimes(1);
  });

  test("diskon PO tidak dikirim ulang; dikosongkan = ikut PO; hanya yang diketik beda yang terkirim", async () => {
    PO.po1 = isiPo("po1", {}, { discount_percent: 10, po_net_price: 9000 });
    await buka({ poAwal: "po1" });
    for (const [ketik, terkirim] of [["", undefined], ["0", 0], ["12", 12]]) {
      await isi("vb-item-disc-0", ketik);
      expect(q("vb-overall-match").textContent).toMatch(ketik === "" ? /Cocok bersih/ : ketik === "0" ? /persetujuan|selisih/i : /./);
      await klik("vb-save-draft");
      const body = mockPost.mock.calls.pop()[1];
      expect(body.items[0].discount_percent).toBe(terkirim);
      expect(body).not.toHaveProperty("order_discount_percent");
      await isi("vb-po-select", "po1");
    }
  });

  test("satu faktur untuk dua PO, dan satu barang dua harga", async () => {
    await buka({ poAwal: "po1" });
    await isi("vb-po-tambah", "po2");
    expect(q("vb-item-row-1")).not.toBeNull();
    await isi("vb-item-billed-0", 900);
    await klik("vb-item-split-0");
    await isi("vb-item-billed-1", 100);
    await isi("vb-item-price-1", 9800);
    expect(q("vb-overall-match").textContent).toMatch(/Cocok bersih/);
    await klik("vb-submit-now");
    expect(mockPost.mock.calls[0][1].items.map((i) => [i.po_id, i.billed_qty, i.price])).toEqual([["po1", 900, 10000], ["po1", 100, 9800], ["po2", 500, 10000]]);
  });

  test("barang belum datang: hanya bisa disimpan sebagai draf, dengan jalan keluarnya", async () => {
    PO.po1 = isiPo("po1", {}, { billable_received: 0, received_qty: 0 });
    await buka({ poAwal: "po1" });
    await act(async () => { q("vb-item-include-0").click(); });
    await isi("vb-item-billed-0", 1000);
    expect(q("vb-belum-datang").textContent).toMatch(/belum diterima gudang.*draf.*Uang Muka Pemasok/);
    expect(q("vb-submit-now").disabled).toBe(true);
    await klik("vb-save-draft");
    expect(mockPost.mock.calls[0][1].submit_now).toBe(false);
  });

  test("PPN di atas batas ditolak sebelum terkirim", async () => {
    await buka({ poAwal: "po1" });
    await isi("vb-ppn", 11000000);
    expect(q("vb-ppn-lewat").textContent).toMatch(/1\.100\.000/);
    await klik("vb-submit-now");
    expect(mockPost).not.toHaveBeenCalled();
  });

  test("bukti: disimpan sebagai draf, diunggah, lalu dikirim; yang gagal di tengah menyebut drafnya", async () => {
    PO.po1 = isiPo("po1", { wajib_lampiran: true });
    const galat = jest.fn();
    await buka({ poAwal: "po1", onError: galat });
    await klik("vb-submit-now");
    expect(mockPost).not.toHaveBeenCalled();   // PT mewajibkan bukti
    const pilih = async () => {
      Object.defineProperty(q("vb-bukti"), "files", { configurable: true, value: [new File(["x"], "faktur.png", { type: "image/png" })] });
      await act(async () => { q("vb-bukti").dispatchEvent(new Event("change", { bubbles: true })); });
      await flush();
    };
    await pilih();
    await klik("vb-submit-now");
    expect(mockPost.mock.calls.map((c) => c[0])).toEqual(["/api/vendor-bills", "/api/vendor-bills/vb1/attachments", "/api/vendor-bills/vb1/submit"]);
    expect(mockPost.mock.calls[0][1].submit_now).toBe(false);
    mockPost.mockClear();
    mockPost.mockImplementation((url) => (url.endsWith("/attachments") ? Promise.reject({ response: { data: { detail: "Berkas terlalu besar." } } }) : Promise.resolve({ data: { id: "vb2", bill_number: "VB-2" } })));
    await isi("vb-po-select", "po1");
    await pilih();
    await klik("vb-submit-now");
    expect(galat.mock.calls.pop()[0]).toBe("Tersimpan sebagai draf VB-2, belum terkirim: Berkas terlalu besar.");
  });
});

test("tagihan yang ditahan karena pemasoknya bukan pemasok PO-nya tidak disebut lebih tagih", () => {
  expect(labelDitahan({ match_exceptions: [{ type: "qty_over_billed" }] })).toBe("Lebih tagih");
  expect(labelDitahan({ match_exceptions: [{ type: "supplier_mismatch", detail: "PO A atas nama B, bukan C" }] })).toBe("Beda pemasok");
});
