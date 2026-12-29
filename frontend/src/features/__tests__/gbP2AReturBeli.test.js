// P2-A — roll retur lewat pemasok ditahan sejak disetujui: pesanan yang terdampak diberitahukan saat menyetujui, retur yang belum
// dikirim bisa dibatalkan, dan pemilih roll menyebut roll yang sudah ada di retur lain.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PurchaseReturns from "../purchasing/PurchaseReturns";
import RollPickerModal from "../purchasing/RollPickerModal";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {}, setAuthToken: () => {}, setActiveEntity: () => {}, rememberDocEntities: () => {},
  docEntityHeaders: () => ({}), default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../kerja/Obrolan", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../../services/confirmService", () => ({ __esModule: true, askReason: jest.fn(), askConfirm: jest.fn(), askText: jest.fn(), askChoice: jest.fn(), subscribeConfirm: () => () => {} }));
const axios = require("../../services/apiClient").default;
const { askConfirm } = require("../../services/confirmService");

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms = 20) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(); };
let root; let jawab = {};
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); }); await tunggu();
};
beforeEach(() => {
  jest.clearAllMocks(); jawab = {};
  axios.get.mockImplementation((url) => Promise.resolve({ data: jawab[url] ?? [], headers: {} }));
  axios.post.mockResolvedValue({ data: {} });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

/** Kalimatnya di dalam jendela rincian, bukan di halaman di belakangnya. */
const diJendela = (...kalimat) => {
  expect(q("return-detail-panel").contains(q("return-detail-panel-error"))).toBe(true);
  const teks = q("return-detail-panel-error").textContent.replace(/\u00a0/g, " ");
  kalimat.forEach((k) => expect(teks).toContain(k));
  expect(q("pret-error")).toBe(null);
};

const USER = { name: "Admin", permissions: { purchase_return: ["view", "create", "approve"] } };
const RETUR = { id: "r1", number: "RB-1", status: "pending_approval", supplier_flow: true, supplier_status: "requested_supplier", supplier_name: "Pabrik",
  entity_id: "ent_ksc", created_at: "2030-01-01T00:00:00+00:00", items: [{ product_id: "p1", sku: "K1", quantity: 50, unit: "yard", price: 1000, subtotal: 50000, roll_ids: ["a"] }] };
const buka = async (retur) => {
  jawab = { "/api/purchase-returns": { items: [retur], total: 1 }, [`/api/purchase-returns/${retur.id}`]: retur,
    [`/api/purchase-returns/${retur.id}/janji-terdampak`]: { pesanan: [{ number: "SO-7", qty: 50, unit: "yard" }] } };
  await pasang(<PurchaseReturns currentUser={USER} selectedEntity="ent_ksc" focusId={retur.id} />);
  if (!q("return-detail-panel")) await klik(q(`return-row-${retur.id}`) || [...document.querySelectorAll("td,button,div")].filter((e) => e.textContent === "RB-1").pop());
};

test("menyetujui retur lewat pemasok menyebut rollnya ditahan dan pesanan yang terdampak", async () => {
  askConfirm.mockResolvedValue(false);
  await buka(RETUR);
  await klik(q("return-detail-approve"));
  const { message } = askConfirm.mock.calls[0][0];
  expect(message).toContain("Rollnya ditahan untuk retur ini");
  expect(message).toContain("SO-7");
  expect(axios.post).not.toHaveBeenCalled();
});

test("retur yang disetujui tetapi belum dikirim bisa dibatalkan, tanpa kalimat jurnal", async () => {
  await buka({ ...RETUR, status: "approved" });
  expect(q("pr-reversal-box").textContent).toContain("sebelum dikirim melepas roll itu");
  await klik(q("pr-reverse-btn"));
  expect(document.body.textContent).toContain("Barangnya belum dikirim");
  expect(document.body.textContent).not.toContain("Jurnal dibalik");
});

test("pemilih roll menyebut roll yang sudah ada di retur lain", async () => {
  jawab = { "/api/purchase-returns/source-rolls": { rolls: [], di_retur_lain: [{ roll_no: "R-9", retur: "RB-1" }] } };
  await pasang(<RollPickerModal open productId="p1" initialSelected={[]} onClose={() => {}} onConfirm={() => {}} />);
  expect(q("roll-picker-di-retur-lain").textContent).toContain("R-9 (RB-1)");
});

// PP-12 — yang dibukukan = yang dilihat: nilainya ikut dikirim, dan nilai yang sudah lain dimuat dulu sebelum disetujui lagi.
test("nilai yang tampil ikut dikirim saat menyetujui, dan nilai barunya dimuat bila sudah berubah", async () => {
  askConfirm.mockResolvedValue(true);
  const lama = { ...RETUR, supplier_flow: false, total_amount: 1000000, grand_total: 1110000 };
  await buka(lama);
  axios.post.mockImplementationOnce(() => {
    const baru = { ...lama, total_amount: 1009000, grand_total: 1119990 };
    jawab["/api/purchase-returns"] = { items: [baru], total: 1 }; jawab["/api/purchase-returns/r1"] = baru;
    return Promise.reject({ response: { status: 409, data: { detail: { code: "angka_berubah", message: "Nilai retur RB-1 berubah sejak dibuka. Periksa nilainya, lalu setujui lagi." } } } });
  });
  await klik(q("return-detail-approve")); await tunggu(60);
  expect(axios.post.mock.calls[0]).toEqual(["/api/purchase-returns/r1/approve", { notes: "", nilai_dilihat: 1110000 }]);
  diJendela("Periksa nilainya, lalu setujui lagi", "Nilai dengan PPN sebelumnya Rp 1.110.000, sekarang Rp 1.119.990.");
  expect(q("return-detail-value").textContent.replace(/\D/g, "")).toBe("1009000");
  await klik(q("return-detail-approve")); await tunggu(60);
  expect(axios.post.mock.calls[1][1]).toEqual({ notes: "", nilai_dilihat: 1119990 });
});

test("pemasok menerima: nilai yang tampil ikut dikirim, dan nilai barunya dimuat bila sudah berubah", async () => {
  const lama = { ...RETUR, status: "approved", supplier_status: "shipped_supplier", total_amount: 280000, grand_total: 310800 };
  await buka(lama);
  axios.post.mockImplementationOnce(() => {
    const baru = { ...lama, total_amount: 290000, grand_total: 321900 };
    jawab["/api/purchase-returns"] = { items: [baru], total: 1 }; jawab["/api/purchase-returns/r1"] = baru;
    return Promise.reject({ response: { status: 409, data: { detail: { code: "angka_berubah", message: "Nilai retur RB-1 berubah sejak dibuka. Periksa nilainya, lalu catat lagi." } } } });
  });
  await klik(q("rma-accept-btn")); await tunggu(60);
  expect(axios.post.mock.calls[0]).toEqual(["/api/purchase-returns/r1/supplier-accept", { outcome: "ap_credit", refund_account_code: "", rejected_rolls: [], nilai_dilihat: 310800 }]);
  diJendela("Periksa nilainya, lalu catat lagi", "Nilai dengan PPN sebelumnya Rp 310.800, sekarang Rp 321.900.");
  expect(q("return-detail-value").textContent.replace(/\D/g, "")).toBe("290000");
  await klik(q("rma-accept-btn")); await tunggu(60);
  expect(axios.post.mock.calls[1][1].nilai_dilihat).toBe(321900);
  expect(q("return-detail-panel-error")).toBe(null);   // berhasil: penolakan tadi tidak tertinggal
});

test("penolakan lain juga terbaca di jendelanya, dan hilang saat jendelanya ditutup; aksi dari daftar melapor di halaman", async () => {
  const beda = { response: { status: 400, data: { detail: "Retur ini tidak bisa dicatat: PO A atas nama Pabrik B, bukan Pabrik." } } };
  askConfirm.mockResolvedValue(true);
  await buka({ ...RETUR, supplier_flow: false, grand_total: 55500 });
  axios.post.mockRejectedValue(beda);
  await klik(q("return-detail-approve")); await tunggu(60);
  diJendela("PO A atas nama Pabrik B");
  await klik(q("return-detail-panel-close"));
  expect([q("return-detail-panel"), q("pret-error")]).toEqual([null, null]);
  await klik(q("return-approve-r1")); await tunggu(60);
  expect(q("pret-error").textContent).toContain("PO A atas nama Pabrik B");
});

test("petugas gudang tanpa izin menyetujui mencatat barangnya berangkat, tetapi tidak menjawab atas nama pemasok", async () => {
  const lihat = async (r) => {
    jawab = { "/api/purchase-returns": { items: [r], total: 1 }, [`/api/purchase-returns/${r.id}`]: r };
    await pasang(<PurchaseReturns currentUser={{ name: "Gudang", permissions: { purchase_return: ["view", "create"] } }} selectedEntity="ent_ksc" />);
    await klik(q(`return-row-${r.id}`));
  };
  await lihat({ ...RETUR, status: "approved" });
  expect(q("rma-ship-btn").textContent).toContain("Kirim ke pemasok");
  expect(q("return-detail-approve")).toBe(null);
  act(() => root.unmount()); document.body.innerHTML = "";
  await lihat({ ...RETUR, status: "approved", supplier_status: "shipped_supplier" });
  expect([q("rma-actions"), q("rma-accept-btn")]).toEqual([null, null]);
});
