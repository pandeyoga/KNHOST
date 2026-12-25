/** P1-A — retur antar-PT yang sudah disetujui: bisa dibatalkan, rollnya bisa diganti, dan tugas gudang yang ditolak bisa dibuat lagi. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import IntercoReturnsPanel from "../interco/IntercoReturnsPanel";
import { perluTugasGudang } from "../interco/intercoApi";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../utils/moneyRequest", () => ({ __esModule: true, ...jest.requireActual("../../../utils/moneyRequest"), moneyPost: (...a) => mockPost(...a) }));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../sales/ReturnChainPanel", () => () => null);
jest.mock("../../sales/ReturnRollsPanel", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const dasar = { id: "r1", number: "ICR-1", role: "returner", status: "approved", origin_number: "ICT-1", items: [], seller_entity_id: "a", buyer_entity_id: "b",
  tahanan_transfer_id: "trn_1", warehouse_transfer_id: "", warehouse_transfer_status: "" };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await act(async () => {}); };
let root;
async function pasang(r, props = {}) {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<IntercoReturnsPanel rows={[r]} canWrite canCancelApproved canChangeRolls activeEntityId="b" {...props} />); });
}
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset(); });

test("disetujui dan belum berangkat: Batalkan, Ganti roll, dan Buat tugas gudang", async () => {
  await pasang(dasar);
  expect(q("interco-ret-task-r1")).not.toBeNull();
  for (const x of ["cancel", "ganti"]) expect(q(`interco-ret-${x}-r1`)).toBeNull();   // di baris daftar hanya satu aksi
  await klik(q("interco-ret-r1"));
  for (const x of ["cancel", "ganti", "task"]) expect(q(`interco-ret-${x}-r1`)).not.toBeNull();
  await klik(q("interco-ret-cancel-r1"));
  expect(document.body.textContent).toContain("Jurnal retur dibalik di buku kedua PT");
});

test("tanpa izin menyetujui tidak ada Batalkan; tugas gudang yang masih menunggu tidak bisa dibuat dua kali", async () => {
  await pasang({ ...dasar, warehouse_transfer_id: "trn_1", warehouse_transfer_code: "TRF-1", warehouse_transfer_status: "waiting_approval" }, { canCancelApproved: false });
  await klik(q("interco-ret-r1"));
  expect(q("interco-ret-cancel-r1")).toBeNull();
  expect(q("interco-ret-task-r1")).toBeNull();
  expect(q("interco-ret-ganti-r1")).not.toBeNull();
});

test("tugas gudang yang ditolak atau ditutup bisa dibuat lagi", () => {
  for (const s of ["rejected", "cancelled"]) expect(perluTugasGudang({ ...dasar, warehouse_transfer_id: "t", warehouse_transfer_status: s })).toBe(true);
  expect(perluTugasGudang({ ...dasar, status: "completed", warehouse_transfer_id: "t", warehouse_transfer_status: "completed" })).toBe(false);
});

test("ganti roll: yang ditahan sudah tercentang, kurang dari jumlah retur tidak bisa disimpan, dan yang dikirim roll pilihannya", async () => {
  mockGet.mockResolvedValue({ data: { lines: [{ product_id: "p", sku: "K", product_name: "Kain", unit: "meter", quantity: 60, rolls: [
    { roll_id: "x1", roll_no: "R1", qty: 60, unit: "meter", dipakai: true }, { roll_id: "x2", roll_no: "R2", qty: 65, unit: "meter", dijanjikan_ke: [] }] }] } });
  mockPost.mockResolvedValue({ data: { tugas_ditutup: "TRF-1" } });
  const selesai = jest.fn();
  await pasang(dasar, { onRollsChanged: selesai });
  await klik(q("interco-ret-r1"));
  await klik(q("interco-ret-ganti-r1"));
  expect(q("interco-ret-roll-x1").checked).toBe(true);
  await klik(q("interco-ret-roll-x1"));
  expect(q("interco-ret-roll-simpan").disabled).toBe(true);
  await klik(q("interco-ret-roll-x2"));
  expect(q("interco-ret-roll-simpan").disabled).toBe(false);
  await klik(q("interco-ret-roll-simpan"));
  expect(mockPost.mock.calls[0].slice(0, 2)).toEqual(["/api/interco/returns/r1/ganti-roll", { items: [{ product_id: "p", roll_ids: ["x2"] }] }]);
  expect(selesai).toHaveBeenCalledWith(dasar, { tugas_ditutup: "TRF-1" });
});
