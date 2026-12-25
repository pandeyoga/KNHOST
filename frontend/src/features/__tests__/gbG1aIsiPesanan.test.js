// G1-A — isi pesanan khusus (catatan, spesifikasi, warna Pustaka & warna bebas, foto) tampil utuh di layar penerimanya,
// di komputer dan HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OrderBriefPanel, { OrderBriefPhotos, WantedColors, colorText, sampleColors } from "../../components/OrderBrief";
import ReferenceGallery from "../design/ReferenceGallery";
import SpecialOrderItemsPanel from "../sales/SpecialOrderItemsPanel";
import { MobileDesignRequests, MobilePoWatch, MobilePurchaseRequisitions, MobileRndSamples } from "../sales/mobile/MobileMdViews";
import { MobileSpecialOrderDetail } from "../sales/mobile/MobileSalesFlows";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {},
}));
// Pemilih bawaan (cmdk/radix) tidak dimuat di uji ini.
jest.mock("cmdk", () => {
  const Kosong = () => null;
  return { Command: Object.assign(() => null, { Input: Kosong, List: Kosong, Empty: Kosong, Group: Kosong, Separator: Kosong, Item: Kosong }) };
});
jest.mock("../../hooks/useBlobUrl", () => ({ ...jest.requireActual("../../hooks/useBlobUrl"), useBlobUrl: (url) => ({ src: url, status: "ok" }) }));

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const urls = (awalan) => [...document.body.querySelectorAll(`[data-testid^="${awalan}"][data-url]`)].map((x) => x.getAttribute("data-url"));
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
}
const klik = async (el) => { await act(async () => { el.click(); }); await act(async () => {}); };
const jawab = (peta) => mockGet.mockImplementation((url) => {
  const k = Object.keys(peta).sort((a, b) => b.length - a.length).find((x) => url.endsWith(x));
  return Promise.resolve({ data: k ? peta[k] : [] });
});
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; mockGet.mockReset(); });

const PUSTAKA = { color_id: "c1", code: "KN-01", name: "Biru Dongker", hex: "#1A2B3C", pantone_code: "19-4052 TCX", note: "" };
const BEBAS = { color_id: "", code: "", name: "Merah Bata Toko", hex: "#AA3322", pantone_code: "", note: "lebih tua sedikit" };
const ISI = { special_order_id: "od1", special_order_number: "SORD-1", customer_name: "Toko A", line_no: 2, title: "Batik daun",
  quantity: 120, unit: "meter", target_date: "2027-06-30",
  notes: [{ key: "warna_baru", label: "Catatan warna baru", text: "samakan swatch" },
    { key: "pesanan", label: "Catatan pesanan", text: "pelanggan lama", internal: true }],
  specs: [{ label: "Gramasi", value: "135 gsm" }], colors: [PUSTAKA, BEBAS],
  references: [{ id: "f1", filename: "swatch.png", content_type: "image/png" }, { id: "f2", filename: "pola.pdf", content_type: "application/pdf" }] };

test("nama warna: Pustaka berkode, warna bebas tanpa titik menggantung, kosong → garis", () => {
  expect(colorText(PUSTAKA)).toBe("KN-01 · Biru Dongker");
  expect(colorText(BEBAS)).toBe("Merah Bata Toko");
  expect(colorText({ hex: "#AA3322" })).toBe("#AA3322");
  expect(colorText({ pantone_code: "18-1444 TCX" })).toBe("Pantone 18-1444 TCX");
  expect(colorText(null)).toBe("—");
});

test("warna yang diminta: Pantone, hex, catatan, dan tanda belum ada di Pustaka", async () => {
  await mount(<WantedColors colors={[PUSTAKA, BEBAS]} testId="w" />);
  expect(teks(q("w-0"))).toContain("Pantone 19-4052 TCX");
  expect(teks(q("w-0"))).not.toContain("belum ada di Pustaka");
  expect(teks(q("w-1"))).toContain("#AA3322");
  expect(teks(q("w-1"))).toContain("lebih tua sedikit");
  expect(teks(q("w-1"))).toContain("belum ada di Pustaka");
});

test("panel isi pesanan: catatan berjudul, spesifikasi, jumlah, tenggat, warna, foto lewat alamat dokumennya", async () => {
  await mount(<OrderBriefPanel briefs={[ISI]} fileUrl={(id) => `/api/purchase-orders/po1/order-references/${id}`} testId="isi" />);
  const t = teks(q("isi"));
  ["SORD-1", "Toko A", "barang ke-2", "Batik daun", "Catatan warna baru", "samakan swatch", "Catatan pesanan", "135 gsm", "120", "meter",
    "30 Jun 2027", "Biru Dongker", "Merah Bata Toko"].forEach((x) => expect(t).toContain(x));
  expect(urls("isi-photos")).toEqual(["/api/purchase-orders/po1/order-references/f1", "/api/purchase-orders/po1/order-references/f2"]);
});

test("dokumen tanpa isi pesanan khusus tidak menampilkan apa pun", async () => {
  await mount(<div data-testid="kosong"><OrderBriefPanel briefs={undefined} fileUrl={() => ""} /><OrderBriefPhotos briefs={[]} fileUrl={() => ""} /><WantedColors colors={[]} /></div>);
  expect(q("kosong").innerHTML).toBe("");
});

test("warna sample: warna yang sudah diperbarui MD di depan, warna lain dari pesanan tetap ikut", () => {
  const baru = { ...PUSTAKA, pantone_code: "19-4053 TCX" };
  expect(sampleColors({ color_target: baru, order_briefs: [ISI] })).toEqual([baru, BEBAS]);
  expect(sampleColors({ color_target: {}, order_briefs: [ISI] })).toEqual([PUSTAKA, BEBAS]);
  expect(sampleColors({ color_target: PUSTAKA })).toEqual([PUSTAKA]);
});

test("referensi desain berupa PDF tampil sebagai berkas, bukan gambar rusak", async () => {
  await mount(<ReferenceGallery requestId="d1" files={ISI.references} />);
  expect(q("dsr-references-open-f1").getAttribute("data-url")).toBe("/api/design-requests/d1/references/f1");
  expect(q("dsr-references-item-f2").querySelector("img, [data-image-failed]")).toBeNull();
  expect(teks(q("dsr-references-item-f2"))).toContain("pola.pdf");
});

test("rincian pesanan khusus (komputer): warna tiap item tampil", async () => {
  await mount(<SpecialOrderItemsPanel order={{ id: "od1", status: "draft", items: [{ id: "i1", line_no: 1, description: "Batik", quantity: 5, unit: "meter",
    request_types: ["printing"], source_type_label: "Motif baru", color_targets: [PUSTAKA, BEBAS] }] }} />);
  expect(teks(q("special-order-item-colors-1"))).toContain("Biru Dongker");
  expect(teks(q("special-order-item-colors-1"))).toContain("Merah Bata Toko");
});

test("rincian pesanan khusus (HP): warna item & warna spesifikasi tampil, spesifikasi kosong tidak memunculkan kotak", async () => {
  jawab({ "/special-orders/od1": { id: "od1", number: "SORD-1", status: "draft", spec: { fabric_type: "", color_targets: [] },
    items: [{ id: "i1", description: "Batik", quantity: 5, unit: "meter", color_targets: [BEBAS] }] } });
  await mount(<MobileSpecialOrderDetail id="od1" onBack={() => {}} />);
  expect(teks(q("m-od-item-0"))).toContain("Merah Bata Toko");
  expect(q("m-od-spec")).toBeNull();
});

test("permintaan desain (HP): warna lengkap dan foto referensi tampil", async () => {
  jawab({ "/design-requests/d1": { id: "d1", number: "DSR-1", status: "submitted", brief: "x", color_targets: [PUSTAKA, BEBAS], references: ISI.references } });
  await mount(<MobileDesignRequests focusId="d1" />);
  expect(teks(q("m-dsr-colors"))).toContain("lebih tua sedikit");
  expect(urls("m-dsr-ref-thumb")).toEqual(["/api/design-requests/d1/references/f1", "/api/design-requests/d1/references/f2"]);
});

test("sample & labdip (HP): brief, warna, dan foto pesanan tampil", async () => {
  jawab({ "/rnd/samples/s1": { id: "s1", number: "SMP-1", status: "sent", title: "Labdip", brief: "Catatan spesifikasi: tidak luntur",
    color_target: BEBAS, order_briefs: [{ ...ISI, colors: [BEBAS] }], rounds: [], participants: [] } });
  await mount(<MobileRndSamples focusId="s1" />);
  expect(teks(q("m-smp-brief"))).toContain("tidak luntur");
  expect(teks(q("m-smp-colors"))).toContain("Merah Bata Toko");
  expect(urls("m-smp-order")).toEqual(["/api/rnd/samples/s1/order-references/f1", "/api/rnd/samples/s1/order-references/f2"]);
});

test("PR dan PO (HP): isi pesanan khusus bisa dibuka", async () => {
  // G7-L2 — kartu di HP membuka jendela rincian yang sama dengan komputer (dulu terlipat di dalam kartu).
  const PR = { id: "pr1", number: "PR-1", status: "approved", items: [], order_briefs: [ISI] };
  const PO1 = { id: "po1", po_number: "PO-1", status: "sent", items: [], order_briefs: [ISI] };
  jawab({ "/purchase-requisitions": [PR], "/purchase-requisitions/pr1": PR, "/purchase-orders": [PO1, { id: "po2", po_number: "PO-2", items: [] }], "/purchase-orders/po1": PO1 });
  await mount(<MobilePurchaseRequisitions focusId="pr1" />);
  expect(teks(q("pr-order-brief"))).toContain("samakan swatch");
  await mount(<MobilePoWatch />);
  expect(q("po-order-brief")).toBeNull();
  await klik(q("m-po-po1"));
  expect(teks(q("po-order-brief"))).toContain("samakan swatch");
  expect(urls("po-order-brief-photos")[0]).toBe("/api/purchase-orders/po1/order-references/f1");
});
