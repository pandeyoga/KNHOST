// G1-fix (tinjauan akhir G1, izin & layar) — tombol dokumen mengikuti predikat cetak server.
//  Z-I2 — bilah aksi dokumen & panel Cetak Dokumen: tombol hanya bila izin aksi DAN jenisnya ada di `/pdf/doc-types`
//         per pengguna (izin lihat modul dokumen); 403 menampilkan kalimat server (bukan "Gagal memuat pratinjau.");
//         kartu Jejak Dokumen tanpa izin cetak menulis "tanpa akses cetak".
//  Z-I3 — aplikasi sopir & Meja Gudang meneruskan `currentUser` ke rincian pengiriman: sopir (izin `logistics` saja)
//         tidak melihat Pratinjau/Unduh/Kirim WA manifest, tetapi tetap bisa membuka isi manifest.
//  Z-M  — syarat aksi cetak meja = syarat dokumen pesanan (tanpa `wms.view`); form templat lama tidak menawarkan
//         `surat_jalan` (dipensiunkan, 410).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import fs from "fs";
import path from "path";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));
jest.mock("../documents/ESignModal", () => () => null);
jest.mock("../documents/WhatsAppModal", () => () => null);
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={() => {}}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});

import DocumentActionsBar from "../documents/DocumentActionsBar";
import RelatedDocsPanel from "../documents/RelatedDocsPanel";
import ManifestPanel from "../logistics/ManifestPanel";
import TraceGraph from "../documents/trace/TraceGraph";
import { ORDER_PRINT_DOCS } from "../documents/orderPrintDocs";
import { resetDocTypesCache } from "../documents/docTypesAccess";
import { adminSalesQueues, SYARAT_AKSI_LAMA } from "../sales_admin/deskRowActions";
import DocTemplateForm, { DOC_TYPE_LABEL, EMPTY_TEMPLATE } from "../admin/DocTemplateForm";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await tick();
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});

// Jenis yang dikirim server untuk preset sales (`order.view` + `document.print`, tanpa `wms.view`): Surat Pengambilan
// (modul gudang) tidak ada; Rekap Pengiriman kini modul pesanan (keputusan lead).
const JENIS_SALES = [
  { doc_type: "sales_order", label: "Pesanan Penjualan", esignable: true, module: "order", can_print: true },
  { doc_type: "delivery_note", label: "Rekap Pengiriman", esignable: false, module: "order", can_print: true },
  { doc_type: "invoice", label: "Faktur Komersial", esignable: true, module: "order", can_print: true },
];
const SALES = { id: "usr_sales", role: "sales", permissions: { order: ["view"], document: ["view", "print"],
  document_delivery: ["view", "send"], esign: ["view", "sign"], logistics: ["view"] } };
const SOPIR = { id: "usr_sopir", role: "driver", permissions: { logistics: ["view", "update"] } };
const TOLAK = { response: { status: 403, data: { detail: "Anda belum punya akses untuk melihat Operasi Gudang. Minta "
  + "Admin menambahkan akses 'Gudang'." } } };

beforeEach(() => {
  resetDocTypesCache();
  mockGet.mockImplementation((url) => {
    if (url.includes("/pdf/doc-types")) return Promise.resolve({ data: JENIS_SALES });
    return Promise.resolve({ data: {} });
  });
});

test("Z-I2: panel Cetak Dokumen pesanan untuk sales — Surat Pengambilan (modul gudang) tidak tampil", async () => {
  await mount(<RelatedDocsPanel docs={ORDER_PRINT_DOCS} sourceId="so1" number="SO-1" currentUser={SALES} />);
  expect(q("related-doc-picking_list")).toBeNull();
  expect(q("related-doc-delivery_note")).not.toBeNull();
  expect(q("related-doc-invoice")).not.toBeNull();
  expect(q("doc-actions-delivery_note").querySelector('[data-testid="doc-act-preview"]')).not.toBeNull();
});

test("Z-I2: jenis yang tidak dikirim server → bilah tanpa Pratinjau/Unduh/WA walau izin cetak dipegang", async () => {
  await mount(<DocumentActionsBar docType="picking_list" sourceId="so1" label="Surat Pengambilan" esignable={false}
    currentUser={SALES} />);
  ["doc-act-preview", "doc-act-download", "doc-act-wa"].forEach((id) => expect(q(id)).toBeNull());
});

test("Z-I2: pemanggil lama tanpa currentUser tetap melihat tombol (server menegakkan)", async () => {
  await mount(<DocumentActionsBar docType="picking_list" sourceId="so1" label="Surat Pengambilan" esignable={false} />);
  expect(q("doc-act-preview")).not.toBeNull();
});

test("Z-I2: pratinjau 403 menampilkan kalimat server", async () => {
  mockGet.mockImplementation((url) => {
    if (url.includes("/pdf/doc-types")) return Promise.resolve({ data: JENIS_SALES });
    if (url.includes("/pdf/render/")) return Promise.reject(TOLAK);
    return Promise.resolve({ data: {} });
  });
  await mount(<DocumentActionsBar docType="invoice" sourceId="so1" label="Faktur Komersial" esignable
    currentUser={SALES} autoCheckSignature={false} />);
  await act(async () => { q("doc-act-preview").click(); });
  for (let i = 0; i < 3; i += 1) await tick();
  const panel = q("doc-act-preview-panel");
  expect(panel.textContent).toContain("Anda belum punya akses untuk melihat Operasi Gudang");
  expect(panel.textContent).not.toContain("Gagal memuat pratinjau.");
});

test("Z-I2: unduh PDF 403 (jawaban Blob) menampilkan kalimat server", async () => {
  const blob = new Blob([JSON.stringify(TOLAK.response.data)], { type: "application/json" });
  mockGet.mockImplementation((url) => {
    if (url.includes("/pdf/doc-types")) return Promise.resolve({ data: JENIS_SALES });
    if (url.includes("/pdf/render/")) return Promise.reject({ response: { status: 403, data: blob } });
    return Promise.resolve({ data: {} });
  });
  await mount(<DocumentActionsBar docType="invoice" sourceId="so1" label="Faktur Komersial" esignable
    currentUser={SALES} autoCheckSignature={false} />);
  await act(async () => { q("doc-act-download").click(); });
  for (let i = 0; i < 4; i += 1) await tick();
  expect(q("doc-actions-invoice").textContent).toContain("Anda belum punya akses untuk melihat Operasi Gudang");
});

test("Z-I2: kartu Jejak Dokumen tanpa izin cetak menulis 'tanpa akses cetak'", async () => {
  const node = { key: "shipment:s1", doc_type: "shipment", doc_id: "s1", number: "SJ-1", title: "Toko", status: "",
    pdf_doc_type: "", pdf_denied: true, amount: 0 };
  const trace = { groups: [{ doc_type: "shipment", label: "Surat Jalan", docs: [node] }], nodes: [node], edges: [] };
  await mount(<TraceGraph trace={trace} onAnchor={() => {}} onOpen={() => {}} />);
  expect(q("trace-pdf-noaccess-s1")).not.toBeNull();
  expect(q("trace-pdf-none-s1")).toBeNull();
});

test("Z-I3: sopir — manifest bisa dibuka, tanpa tombol Pratinjau/Unduh/Kirim WA", async () => {
  mockGet.mockImplementation((url) => {
    if (url.includes("/pdf/doc-types")) return Promise.reject({ response: { status: 403, data: { detail: "x" } } });
    if (url.includes("/manifest")) return Promise.resolve({ data: { number: "LG-1", mode_label: "Armada sendiri",
      totals: { orders: 1, shipments: 1, rolls: 2 }, orders: [] } });
    return Promise.resolve({ data: {} });
  });
  await mount(<ManifestPanel deliveryId="lg1" currentUser={SOPIR} />);
  ["doc-act-preview", "doc-act-download", "doc-act-wa", "doc-act-esign"].forEach((id) => expect(q(id)).toBeNull());
  await act(async () => { q("logistics-manifest-toggle").click(); });
  await tick();
  expect(q("logistics-manifest-body")).not.toBeNull();
});

test("Z-I3: aplikasi sopir dan Meja Gudang meneruskan currentUser ke rincian pengiriman", () => {
  const src = (f) => fs.readFileSync(path.join(__dirname, "..", f), "utf8");
  const blok = (s) => s.slice(s.indexOf("<DeliveryDetailModal"), s.indexOf("/>", s.indexOf("<DeliveryDetailModal")));
  expect(blok(src("mobile/MobileDriverApp.jsx"))).toMatch(/currentUser=\{props\.user\}/);
  expect(blok(src("desks/RoleDesk.jsx"))).toMatch(/currentUser=\{currentUser\}/);
});

test("Z-M: syarat aksi cetak meja = dokumen pesanan (tanpa wms.view)", () => {
  expect(SYARAT_AKSI_LAMA.print).toEqual([["document", "print"], ["order", "view"]]);
  const [q0] = adminSalesQueues([{ id: "siap_cetak", rows: [{ ref_id: "so1", action: "Cetak", action_kind: "print" }] }],
    { order: ["view"], document: ["print"] });
  expect(q0.rows[0].action_kind).toBe("print");
});

test("Z-M: form templat lama tidak menawarkan Surat Jalan (dipensiunkan)", async () => {
  expect(Object.keys(DOC_TYPE_LABEL)).toEqual(["invoice"]);
  expect(EMPTY_TEMPLATE.document_type).toBe("invoice");
  await mount(<DocTemplateForm values={{}} setValues={() => {}} />);
  const pilihan = [...q("admin-template-document_type-input").querySelectorAll("option")].map((o) => o.value);
  expect(pilihan).toEqual(["invoice"]);
  document.body.innerHTML = "";
  await mount(<DocTemplateForm values={{ document_type: "surat_jalan" }} setValues={() => {}} lockType />);
  const lama = [...q("admin-template-document_type-input").querySelectorAll("option")].map((o) => o.textContent);
  // G7-L6 — satu nama jenis dokumen untuk tabel dan isian (`namaJenisDokumen`).
  expect(lama).toContain("Surat Jalan (tidak dipakai lagi)");
});
