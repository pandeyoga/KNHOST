// PP-03 — satu truk, satu daftar roll, satu surat jalan di komputer: Barang Keluar, aksi roll, dan pindah gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PanelAmbilKirim from "../outbound/PanelAmbilKirim";
import AksiRollAmbil from "../muat/AksiRollAmbil";
import TransferDetailModal from "../transfer/TransferDetailModal";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn(); const mockYa = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../services/confirmService", () => ({ ...jest.requireActual("../../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: (...a) => mockYa(...a) }));
jest.mock("../../logistics/SuratJalanMuatanList", () => () => null);
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../PickListPanel", () => () => null);
jest.mock("../TaskTakeoverButton", () => ({ __esModule: true, TaskTakeoverButton: () => null }));
jest.mock("../../../components/RowMenu", () => ({ items }) => <>{items.filter(Boolean).map((x) => <button key={x.key} type="button" data-testid={x.testId} onClick={x.onClick}>{x.label}</button>)}</>);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => { [mockGet, mockPost, mockTanya, mockYa].forEach((m) => m.mockReset()); window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  setAccessContext({ role: "gudang_uji", permissions: { wms: ["*"], transfer: ["*"] } }); });
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });

const R = (n) => ({ id: `r${n}`, roll_no: `RL-${n}`, product_id: "a", panjang: 50, satuan: "yard", lot: "" });
const ST = { sumber: "semua", perjalanan_id: "p1", truk: [{ perjalanan_id: "p1", number: "JLN-1", armada: "D 1 AA", tanggal: "2026-12-28" }], rolls: [R(1), R(2)], calon: [], jatah: {}, sj_terbit: [], untagged_rolls: [], ditolak: [], roll_susulan: [] };
const TUGAS = { id: "t1", order_id: "so1", order_number: "SO-1", warehouse_id: "w1", product_id: "a", product_name: "Kain A", unit: "yard", quantity: 200, picked_qty: 100, shipped_qty: 0, status: "packing" };
const SCAN = { code: "", setCode() {}, resolve() {}, info: null, camera: false };
const user = { id: "u", permissions: { wms: ["*"] } };
const panel = (kirim, t = TUGAS) => <PanelAmbilKirim task={t} user={user} submitting={false} namaBarang={{ a: "Kain A" }} scan={SCAN} onDispatchBatch={kirim} />;

test("Barang Keluar: satu tombol kirim untuk seluruh isi truk, juga bila pesanannya satu barang; Kirim semua dan Kirim sebagian hilang", async () => {
  mockGet.mockResolvedValue({ data: ST, headers: {} }); const kirim = jest.fn();
  await pasang(panel(kirim));
  expect(q("dispatch-all-t1")).toBeNull(); expect(q("dispatch-partial-t1")).toBeNull(); expect(q("dispatch-qty-input")).toBeNull();
  expect(q("outbound-isi-ringkas").textContent).toMatch(/2 roll naik truk ini.*100 yard/); expect(q("dispatch-batch-t1").textContent).toBe("Kirim 2 roll");
  await klik("dispatch-batch-t1");
  expect(kirim).toHaveBeenCalledWith({ rolls: ST.rolls, truk: ST.truk[0], perjalanan_id: "p1" });
});

test("dua truk: belum dipilih = tidak bisa dikirim; memilih truk meminta isi truk itu", async () => {
  const dua = [...ST.truk, { perjalanan_id: "p2", number: "JLN-2", armada: "D 2 BB", tanggal: "2026-12-29" }];
  mockGet.mockImplementation((_u, o) => Promise.resolve({ headers: {}, data: o?.params?.perjalanan_id === "p2" ? { ...ST, truk: dua, perjalanan_id: "p2", sumber: "belum_dipilih", rolls: [], calon: [R(1), R(2)], jatah: { a: 50 } }
    : { ...ST, truk: dua, perjalanan_id: "", pilih_truk: true, rolls: [], calon: [] } }));
  await pasang(panel(jest.fn()));
  expect(q("dispatch-batch-t1").disabled).toBe(true); expect(q("dispatch-sebab").textContent).toMatch(/Pilih truknya/); expect(q("loading-check-panel")).toBeNull();
  expect(q("outbound-isi-truk")).not.toBeNull();
});

test("surat jalan truk ini sudah terbit: isinya tidak bisa diubah dan tidak bisa terbit dua kali", async () => {
  mockGet.mockResolvedValue({ headers: {}, data: { ...ST, rolls: [], sj_terbit: ["SJ-7"], calon: [R(3)] } });
  await pasang(panel(jest.fn()));
  expect(q("outbound-isi-terbit").textContent).toMatch(/SJ-7.*1 roll lain ikut truk berikutnya/); expect(q("dispatch-panel")).toBeNull(); expect(q("outbound-isi-daftar")).toBeNull();
});

test("pindaian yang salah dibatalkan dengan alasan; roll rusak ditahan lalu diganti", async () => {
  mockTanya.mockResolvedValueOnce("salah ambil rak").mockResolvedValueOnce("sobek di tengah"); mockPost.mockResolvedValue({ data: { roll_no: "RL-1", ganti: [{ roll_no: "RL-8" }], pending: 0 } });
  const segar = jest.fn();
  await pasang(<AksiRollAmbil r={{ id: "r1", roll_no: "RL-1", picked: true, length_remaining: 50 }} task={TUGAS} onBerubah={segar} testId="aksi" />);
  await klik("aksi-batal-RL-1"); expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/tasks/t1/scan-pick/batal", { roll_id: "r1", alasan: "salah ambil rak" });
  await klik("aksi-rusak-RL-1"); expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/so/so1/roll/r1/ganti", { rusak: "sobek di tengah" });
  expect(segar).toHaveBeenCalledTimes(2);
});

test("pindah gudang: roll yang tidak dicentang disebut dulu, lalu tetap di gudang asal", async () => {
  const t = { id: "tr1", code: "TRF-1", status: "staging", source_warehouse_name: "Kopo", dest_warehouse_name: "Cimahi", items: [{ product_id: "a", product_name: "Kain A", unit: "yard", rolls: [{ roll_id: "r1", roll_no: "RL-1", length: 50 }, { roll_id: "r2", roll_no: "RL-2", length: 50 }] }] };
  mockPost.mockResolvedValue({ data: { roll_ids: ["r1"] } }); mockYa.mockResolvedValueOnce(false).mockResolvedValueOnce(true); const maju = jest.fn();
  await pasang(<TransferDetailModal transfer={t} user={{ permissions: { transfer: ["*"] } }} onClose={() => {}} onUpdateStatus={maju} />);
  expect(q("transfer-muatan-ringkas").textContent).toMatch(/2 dari 2 roll/);
  await act(async () => { q("transfer-muatan-RL-2").querySelector("input").click(); }); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/tr1/muat", { lepas: ["r2"] }); expect(q("transfer-muatan-ringkas").textContent).toMatch(/1 dari 2 roll. 1 roll tetap di Kopo/);
  await klik("dispatch-button"); expect(maju).not.toHaveBeenCalled(); expect(mockYa.mock.calls[0][0].message).toContain("RL-2");
  await klik("dispatch-button"); expect(maju).toHaveBeenCalledWith("tr1", "dispatched", { roll_ids: ["r1"], setuju_kurang: true });
});
