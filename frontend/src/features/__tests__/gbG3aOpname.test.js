// G3-A — opname yang terhenti di tengah: barang yang stoknya sudah disesuaikan tidak punya isian lagi, dan finalisasi per roll
// diulang dari keadaan terbaru (roll temuan yang sudah dibuat tidak dikirim lagi).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import CycleCount from "../inventory/CycleCount";
import RollCountPanel from "../inventory/RollCountPanel";
import WaitingQueueBoard from "../../components/WaitingQueueBoard";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../components/ProductSelect", () => ({ onSelect, triggerTestId }) => <button data-testid={triggerTestId} onClick={() => onSelect({ id: "p1" })} />);
jest.mock("../../components/BinSelect", () => () => null);
jest.mock("../../components/KNSelect", () => {
  const M = ({ onValueChange, "data-testid": tid }) => <button data-testid={tid} onClick={() => onValueChange("ent_ksc")} />;
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askReason: async () => "Rak terbakar", askConfirm: async () => true }));
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../rfid/CetakUlangDialog", () => ({ CetakUlangButton: () => null }));
jest.mock("../../components/ExportMenu", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let host;
let root;
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);   // rincian opname = jendela di <body> (G7-L3)
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
let jawab;
beforeEach(() => {
  Element.prototype.scrollIntoView = jest.fn();   // jsdom tidak punya; kotak galat baku menggulung dirinya ke layar
  localStorage.setItem("kn_user", JSON.stringify({ permissions: { inventory: ["*"] } }));
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab[url] ?? [], headers: {} }));
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); localStorage.clear(); });

test("opname lama per barang yang dibuka kembali: hitungannya hanya catatan, sisanya dihitung per roll", async () => {   // PP-18, A03 (dulu barang yang belum disesuaikan punya isian)
  const item = (id, x) => ({ id, product_name: id, sku: id, expected_qty: 50, actual_qty: null, status: "pending", ...x });
  const sesi = { id: "cc1", status: "open", warehouse_id: "w1", items: [
    item("i1", { actual_qty: 45, status: "counted", adjustment: { status: "applied", requested: -5, applied: -5 } }), item("i2", {})] };
  jawab = { "/api/cycle-count/sessions": [sesi], "/api/cycle-count/sessions/cc1": sesi };
  await pasang(<CycleCount token="t" warehouses={[]} userRole="manager" focusSessionId="cc1" />);
  expect(q("cc-item-i1").textContent).toContain("45");
  expect(q("cc-item-i2").textContent).toContain("Belum dihitung");
  expect([q("cc-actual-qty-i1"), q("cc-actual-qty-i2"), q("cc-add-item-button")]).toEqual([null, null, null]);
  expect(q("roll-count-panel")).not.toBeNull();
});

test("opname lama per barang yang belum menyentuh stok tidak punya tombol Setujui; yang salah dibuat bisa dibatalkan", async () => {
  const sesi = { id: "cc3", status: "submitted", warehouse_id: "w1", items: [{ id: "i1", product_name: "Katun", expected_qty: 50, actual_qty: 45, status: "counted" }] };
  jawab = { "/api/cycle-count/sessions": [sesi], "/api/cycle-count/sessions/cc3": sesi };
  await pasang(<CycleCount token="t" warehouses={[]} userRole="manager" focusSessionId="cc3" />);
  expect(q("cc-approve-button")).toBeNull(); expect(q("cc-reopen-button")).not.toBeNull(); expect(q("cc-per-barang-ditutup").textContent).toContain("Tekan Hitung ulang");
  await act(async () => root.unmount()); root = createRoot(host);
  jawab["/api/cycle-count/sessions/cc3"] = { ...sesi, status: "open", items: [] };
  await pasang(<CycleCount token="t" warehouses={[]} userRole="manager" focusSessionId="cc3" />);
  expect(q("cc-batal-button")).not.toBeNull();
});

test("PP-18: banyak roll hilang ditandai sekaligus, hitungan sebelumnya terbaca, pindaian salah bisa dibuang", async () => {
  jawab = { "/api/cycle-count/sessions/cc4/roll-reconcile": { enabled: true, node_id: "", node_label: "Seluruh gudang", expected_rolls: 3, scanned_rolls: 1, duplicates: 0, counts: {}, labels: {}, di_bengkel: 2,
    lines: [{ id: "s1", roll_id: "r1", roll_no: "RL-1", code: "RL-1", kinds: ["qty_diff"], measured_qty: 24, live_qty: 25, unit: "meter", riwayat: [{ measured_qty: 22, by: "Andi" }] }],
    missing: [{ roll_id: "r2", roll_no: "RL-2", qty: 50 }, { roll_id: "r3", roll_no: "RL-3", qty: 50 }] } };
  mockPost.mockResolvedValue({ data: {} });
  await pasang(<RollCountPanel session={{ id: "cc4", status: "open", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
  expect(q("roll-line-adj-r1").textContent).toContain("Dihitung 2 kali. Sebelumnya 22 oleh Andi."); expect(q("roll-count-scope").textContent).toContain("2 roll di perbaikan");
  await klik("roll-line-buang-r1"); await klik("roll-hilang-semua-tombol");
  expect(mockPost.mock.calls.map(([u, b]) => [u.split("/cc4/")[1], b])).toEqual([["roll-scans/s1/hapus", undefined], ["roll-missing-recount", { roll_ids: ["r2", "r3"], note: "Rak terbakar" }]]);
});

test("PP-18 (PG-325): papan beranda menanyakan alasan barang tanpa harga pokok, lalu meneruskan persetujuannya", async () => {
  mockPost.mockRejectedValueOnce({ response: { status: 400, data: { detail: { code: "alasan_biaya_nol", message: "Kode LBL-9: produk tanpa biaya acuan" } } } }).mockResolvedValue({ data: { status: "approved" } });
  jawab = {};
  const baris = { id: "cc5", number: "Opname A5", action: { label: "Setujui", path: "/cycle-count/sessions/cc5/approve" } };
  await pasang(<WaitingQueueBoard testIdBase="papan" rowTestIdBase="baris" board={{ count: 1, shown: 1, rows: [baris] }} onActed={() => {}} />);
  await klik("baris-act-cc5");
  expect(mockPost.mock.calls.map(([, b]) => b.zero_cost_reason)).toEqual([undefined, "Rak terbakar"]);
});

test("finalisasi per roll yang gagal di tengah diulang dengan sisanya saja", async () => {
  const baris = (id, x) => ({ id, code: id, kinds: ["unknown"], measured_qty: 5, ...x });
  const rec = (...lines) => ({ enabled: true, node_label: "Rak A", expected_rolls: 0, scanned_rolls: 2, duplicates: 0, counts: {}, labels: {}, missing: [], lines });
  const url = "/api/cycle-count/sessions/cc2/roll-reconcile";
  jawab = { [url]: rec(baris("s1"), baris("s2")) };
  await pasang(<RollCountPanel session={{ id: "cc2", status: "open", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
  for (const id of ["s1", "s2"]) { await klik(`unknown-roll-product-${id}`); await klik(`unknown-roll-owner-${id}`); }
  mockPost.mockImplementationOnce(() => {
    jawab[url] = rec(baris("s1", { adjustment: { status: "applied" } }), baris("s2"));
    return Promise.reject({ response: { status: 409, data: { detail: "Penutupan opname terhenti di tengah." } } });
  });
  mockPost.mockResolvedValue({ data: {} });
  await klik("roll-finalize-button");
  expect(q("roll-count-error").textContent).toContain("terhenti di tengah");
  await klik("roll-finalize-button");
  expect(mockPost.mock.calls.map(([, b]) => b.new_rolls.map((x) => x.scan_id))).toEqual([["s1", "s2"], ["s2"]]);
});

test("PP-18 (PG-962, 963): gudang petugas satu gudang langsung terisi, dan kirimannya berkunci supaya dua klik tidak membuat dua opname", async () => {
  jawab = { "/api/location-scope": { warehouse_ids: ["w2"], home_warehouse_ids: [] } }; mockPost.mockResolvedValue({ data: { id: "cc6" } });
  await pasang(<CycleCount token="t" warehouses={[{ id: "w1", name: "Jakarta" }, { id: "w2", name: "Woven" }]} userRole="warehouse" />);
  await klik("new-cycle-count-button"); await klik("cc-create-session-button");
  const [url, isi, atur] = mockPost.mock.calls[0];
  expect([url, isi.warehouse_id, Boolean(atur.headers["Idempotency-Key"])]).toEqual(["/api/cycle-count/sessions", "w2", true]);
});
