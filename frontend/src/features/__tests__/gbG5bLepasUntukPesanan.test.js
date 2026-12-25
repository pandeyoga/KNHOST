// G5-B — "Lepas Reservasi Sebagian": penerimanya disebut sebelum disimpan, dan bisa dipilih untuk toko yang mendesak.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn(), mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askConfirm: jest.fn(), askReason: jest.fn(), askChoice: jest.fn(), askText: jest.fn() }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));

import ReleaseRollsModal, { terlewati } from "../orders/ReleaseRollsModal";
import { notifySuccess } from "../../utils/feedback";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const jeda = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (el) => { await act(async () => { el.click(); }); await jeda(300); };
const ketik = async (el, v) => {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  await act(async () => { Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await jeda(300);
};
const B = { so_id: "sb", number: "SO-2", customer_name: "Toko B", qty: 150 };
const C = { so_id: "sc", number: "SO-3", customer_name: "Toko C", qty: 200, butuh: 200, created_at: "2026-12-20T02:00:00+00:00" };
const DATA = { dilepas: 200, sisa: 50, bawaan: [B], pilihan: [{ ...B, butuh: 150, created_at: "2026-12-01T02:00:00+00:00" }, C] };
const order = { id: "sa", number: "SO-1", allocations: [{ product_id: "p", warehouse_name: "Gudang A", rolls: [{ roll_id: "r1", roll_no: "R-1", lot: "L1", length: 200 }] }] };
const item = { product_id: "p", product_name: "Katun", unit: "meter", reserved_qty: 200, backorder_qty: 0 };
let root, selesai;
beforeEach(async () => {
  mockGet.mockResolvedValue({ data: DATA }); selesai = jest.fn();
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<ReleaseRollsModal order={order} item={item} onClose={() => {}} onDone={selesai} />); });
});
afterEach(async () => {
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  [mockGet, mockPost, notifySuccess].forEach((m) => m.mockReset());
});

test("bawaan: nama pesanan yang menunggu paling lama tertulis sebelum disimpan, lalu dikirim tanpa pilihan", async () => {
  expect(mockGet).not.toHaveBeenCalled();
  await klik(q("release-roll-r1"));
  expect(mockGet).toHaveBeenCalledWith("/api/sales-orders/sa/items/p/release-rolls/tujuan", expect.objectContaining({ params: { roll_ids: "r1", q: "" } }));
  const teks = q("release-untuk-bawaan-nama").textContent;
  expect(teks).toContain("SO-2 · Toko B: 150 meter"); expect(teks).toContain("50 meter menjadi stok bebas");
  expect(q("release-rolls-confirm").disabled).toBe(true);
  mockPost.mockResolvedValue({ data: {} });
  await ketik(q("release-rolls-reason"), "toko lain menunggu");
  await klik(q("release-rolls-confirm"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/sa/items/p/release-rolls", { roll_ids: ["r1"], reason: "toko lain menunggu", untuk_pesanan: "" });
  expect(selesai).toHaveBeenCalled(); expect(notifySuccess).not.toHaveBeenCalled();
});

test("pesanan pilihan: dicari, dipilih, yang terlewati disebut, dan hasilnya diberitakan", async () => {
  await klik(q("release-roll-r1"));
  await ketik(q("release-untuk-cari"), "toko c");
  expect(mockGet).toHaveBeenLastCalledWith(expect.any(String), expect.objectContaining({ params: { roll_ids: "r1", q: "toko c" } }));
  await klik(q("release-untuk-sc"));
  expect(q("release-untuk-lewat").textContent).toContain("SO-2 menunggu lebih lama");
  mockGet.mockResolvedValue({ data: { ...DATA, pilihan: [] } });
  await ketik(q("release-untuk-cari"), "zzz");
  expect(q("release-untuk-sc").checked).toBe(true);        // yang sudah dipilih tidak hilang dari daftar
  mockPost.mockResolvedValue({ data: { dialihkan: { id: "sc", number: "SO-3", qty: 200 } } });
  await ketik(q("release-rolls-reason"), "harus menjahit minggu ini");
  await klik(q("release-rolls-confirm"));
  expect(mockPost.mock.calls[0][1]).toEqual({ roll_ids: ["r1"], reason: "harus menjahit minggu ini", untuk_pesanan: "sc" });
  expect(notifySuccess).toHaveBeenCalledWith("1 roll dilepas untuk SO-3", "200 meter sudah masuk ke SO-3.");
});

test("yang terlewati hanya yang tidak kebagian lagi", () => {
  const t = { dilepas: 300, bawaan: [{ so_id: "a", qty: 100 }, { so_id: "b", qty: 100 }] };
  expect(terlewati(t, { so_id: "c", qty: 150 }).map((o) => o.so_id)).toEqual(["b"]);
  expect(terlewati(t, { so_id: "a", qty: 100 })).toEqual([]);
  expect(terlewati(t, null)).toEqual([]);
});

test("daftar penerima gagal dimuat: sebabnya tertulis, melepas ke antrean tetap bisa", async () => {
  mockGet.mockRejectedValue({ response: { status: 409, data: { detail: "Roll hanya bisa dilepas sebelum pesanannya dikonfirmasi." } } });
  await klik(q("release-roll-r1"));
  expect(q("release-rolls-untuk-error").textContent).toContain("sebelum pesanannya dikonfirmasi");
  await ketik(q("release-rolls-reason"), "alasan yang cukup");
  expect(q("release-rolls-confirm").disabled).toBe(false);
});
