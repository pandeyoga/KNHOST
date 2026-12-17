// RQC-T11 — tanda terima retur: teks, tautan WhatsApp, pencatatan saluran, ambil barang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

/* eslint-disable import/first */
import { receiptText, waLink } from "../sales/mobile/returns/qc2Text";
import MobileReturnPickup from "../sales/mobile/returns/MobileReturnPickup";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function ketik(el, value) {
  const set = Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set;
  await act(async () => { set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
}
const klik = (id) => act(async () => { q(id).click(); });

const TANDA = {
  receipt_no: "AMB-001", return_number: "RTN-1", customer_name: "Toko Sari", customer_phone: "0812-345", holder_label: "Sales · Ayu",
  taken_at: "2026-12-16T03:00:00+00:00",
  rolls: [{ roll_no: "R1", product_name: "Kain Uji RQC", qty: 100, unit: "yard", cut: false },
    { roll_no: "R2", product_name: "Kain Uji RQC", qty: 40, unit: "yard", cut: true }],
};

test("receiptText memuat nomor, toko, baris roll, tanda perkiraan untuk roll terpotong, pemegang dan jam WIB", () => {
  const t = receiptText(TANDA);
  expect(t).toContain("Tanda terima retur AMB-001");
  expect(t).toContain("Toko Sari");
  expect(t).toContain("Roll R1 · Kain Uji RQC · 100 yard");
  expect(t).not.toContain("Roll R1 · Kain Uji RQC · 100 yard (perkiraan");
  expect(t).toContain("Roll R2 · Kain Uji RQC · 40 yard (perkiraan, sudah dipotong)");
  expect(t).toContain("Diambil Sales · Ayu · 16 Des 2026, 10.00 WIB");   // 03:00 UTC = 10:00 WIB
});

test("waLink menormalkan nomor (0 → 62, buang tanda) dan menyandikan teks", () => {
  expect(waLink("0812-345", "a b")).toBe("https://wa.me/62812345?text=a%20b");
  expect(waLink("+62 812 345", "x")).toBe("https://wa.me/62812345?text=x");
});

let root; let host;
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); root = null; host?.remove(); mockGet.mockReset(); mockPost.mockReset(); });

async function sampaiTanda() {
  mockPost.mockResolvedValue({ data: { ok: true } });
  mockGet.mockResolvedValue({ data: TANDA });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MobileReturnPickup ret={{ id: "ret1", number: "RTN-1", roll_nos: ["R1", "R2"] }} mode="pickup" onBack={() => {}} onDone={() => {}} />); });
  await klik("m-rqc-pickup-all");
  await klik("m-rqc-holder-armada");
  expect(q("m-rqc-pickup-go").disabled).toBe(true);   // armada wajib nama
  await ketik(q("m-rqc-holder-name"), "Pak Dedi");
  await klik("m-rqc-pickup-go"); await flush();
}

test("Catat diambil → tanda terima tampil; Kirim WA membuka wa.me dan mencatat receipt-log {channel: wa}", async () => {
  const buka = jest.spyOn(window, "open").mockImplementation(() => null);
  await sampaiTanda();
  const ambil = mockPost.mock.calls.find(([u]) => u.endsWith("/qc2/pickup"));
  expect(ambil[1]).toMatchObject({ codes: ["R1", "R2"], holder_type: "armada", holder_name: "Pak Dedi" });
  expect(q("m-rqc-slip").textContent).toContain("Tanda terima retur AMB-001");
  await klik("m-rqc-slip-wa"); await flush();
  expect(buka.mock.calls[0][0]).toMatch(/^https:\/\/wa\.me\/62812345\?text=/);
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns/ret1/qc2/receipt-log", { channel: "wa" });
  buka.mockRestore();
});

test("Cetak memanggil window.print dan mencatat {channel: cetak}", async () => {
  window.print = jest.fn();
  await sampaiTanda();
  await klik("m-rqc-slip-print"); await flush();
  expect(window.print).toHaveBeenCalled();
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns/ret1/qc2/receipt-log", { channel: "cetak" });
});

test("Kembalikan ke pelanggan: catatan minimal 5 huruf, memanggil return-to-customer, galat server tampil", async () => {
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "BARANG_TIDAK_DI_TEMPAT", message: "Roll R1 tidak berada di gudang." } } } });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MobileReturnPickup ret={{ id: "ret1", number: "RTN-1", roll_nos: ["R1"] }} mode="return" onBack={() => {}} onDone={() => {}} />); });
  await klik("m-rqc-pickup-all");
  expect(q("m-rqc-pickup-go").disabled).toBe(true);
  await ketik(q("m-rqc-pickup-note"), "ditolak");
  await klik("m-rqc-pickup-go"); await flush();
  expect(mockPost.mock.calls[0][0]).toBe("/api/sales-returns/ret1/qc2/return-to-customer");
  expect(q("m-rqc-pickup-error").textContent).toContain("Roll R1 tidak berada di gudang.");
});
