// PP-03 — satu truk, satu daftar roll, satu surat jalan di komputer: Barang Keluar, aksi roll, dan pindah gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KirimMuatan from "../muat/KirimMuatan";
import PanelAmbilKirim, { siapKirim } from "../outbound/PanelAmbilKirim";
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
const LOGISTIK = { id: "u", permissions: { wms: ["*"], logistics: ["*"] } }; const GUDANG = { id: "g", permissions: { wms: ["*"] } };
const TERAKHIR = { mode: "own_fleet", vehicle_id: "", vehicle_plate: "D 77 UJ", driver_user_id: "", driver_name: "Pak Uji", halangan: "" };
const SUSUN = { terakhir: TERAKHIR, kurir: { jenis: "armada" }, tanggal: "2026-12-28", hari_ini: "2026-12-28", kabar: null };
const BELUM = { ...ST, perjalanan_id: "", truk: [], perlu_truk: true, susun: SUSUN, centang: ["r1", "r2", "r3"], rolls: [R(1), R(2), { ...R(3), product_id: "b", panjang: 30 }] };
const jawab = (st) => mockGet.mockImplementation((url) => Promise.resolve({ headers: {}, data: /loading-check$/.test(url) ? st : [] }));
const jendela = (user = LOGISTIK, x = {}) => <KirimMuatan task={TUGAS} user={user} namaBarang={{ a: "Kain A", b: "Kain B" }} onClose={() => {}} {...x} />;
const tombol = () => q("dispatch-batch-t1");
const ganti = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };

test("satu truk: truk terakhir dan semua roll sudah terpilih, dikelompokkan per barang; satu tekanan mengirim semuanya", async () => {
  jawab(BELUM); const jadi = { shipment_no: "SJ-9", lines: 2, shipments: [{ id: "s1", perjalanan_id: "p9" }], surat_jalan: [{ perjalanan_id: "p9", perjalanan_nomor: "JLN-9" }], sisa: [] };
  mockPost.mockResolvedValue({ data: jadi }); const kabar = jest.fn();
  await pasang(jendela(LOGISTIK, { onTerkirim: kabar }));
  expect(q("kirim-truk-terpilih").textContent).toBe("D 77 UJ · Pak Uji"); expect(q("kirim-isi-jumlah-a").textContent).toBe("2 roll, 100 yard."); expect(q("kirim-isi-jumlah-b").textContent).toBe("1 roll, 30 yard.");
  expect(q("kirim-cek").className).toBe("hidden"); expect(tombol().textContent).toBe("Kirim 3 roll");
  await ganti("kirim-isi-centang-RL-2"); expect(tombol().textContent).toBe("Kirim 2 roll"); expect(q("kirim-isi-jumlah-a").textContent).toBe("1 roll, 50 yard. 1 roll lain tidak ikut."); expect(mockPost).not.toHaveBeenCalled();
  await klik("dispatch-batch-t1");
  expect(mockPost).toHaveBeenCalledTimes(1); const [url, isi, o] = mockPost.mock.calls[0];
  expect(url).toBe("/api/outbound/so/so1/dispatch-batch"); expect(isi.roll_ids).toEqual(["r1", "r3"]); expect(isi.truk).toMatchObject({ mode: "own_fleet", vehicle_plate: "D 77 UJ", driver_name: "Pak Uji" }); expect(o.params).toEqual({ warehouse_id: "w1" });
  expect(kabar).toHaveBeenCalledWith(jadi); expect(q("kirim-berikutnya").textContent).toMatch(/foto muat.*Berangkat.*JLN-9/); expect(q("kirim-buka-perjalanan").textContent).toBe("Buka JLN-9");
});

test("truk bisa diganti atau diketik; tanpa truk dan sopir tombolnya menunggu", async () => {
  jawab({ ...BELUM, susun: { ...SUSUN, terakhir: { ...TERAKHIR, halangan: "Kendaraan D 77 UJ sedang di jalan sampai 29 Des 2026." } } });
  await pasang(jendela());
  expect(q("kirim-truk-halangan").textContent).toContain("sedang di jalan"); expect(tombol().disabled).toBe(true); expect(q("kirim-sebab").textContent).toMatch(/Pilih atau ketik truknya/);
  const ketik = async (id, v) => { const el = q(id); await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); await tunggu(); };
  await ketik("kirim-truk-plat", "D 5 EWA"); expect(q("kirim-sebab").textContent).toMatch(/nama sopirnya/);
  await ketik("kirim-truk-nama-sopir", "Pak Sewa"); expect(q("kirim-sebab")).toBeNull(); expect(tombol().disabled).toBe(false);
});

test("sudah disusun logistik: truk itu yang dipakai, dan melepas satu roll tersimpan di daftar truknya", async () => {
  jawab({ ...ST, centang: ["r1", "r2"] }); await pasang(jendela(GUDANG));
  expect(q("kirim-truk-satu").textContent).toMatch(/D 1 AA · JLN-1/); expect(q("kirim-truk-terpilih")).toBeNull();
  mockPost.mockResolvedValue({ data: { ditolak: [] } }); await ganti("kirim-isi-centang-RL-1");
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so1/loading-check/rolls", { warehouse_id: "w1", perjalanan_id: "p1", lepas: ["r1"] });
  mockPost.mockClear(); await klik("dispatch-batch-t1"); expect(mockPost.mock.calls[0][1]).toEqual({ roll_ids: ["r1", "r2"] }); expect(mockPost.mock.calls[0][2].params).toEqual({ warehouse_id: "w1", perjalanan_id: "p1" });
});

test("dua truk: belum dipilih = tidak bisa dikirim, dan tidak ada roll yang tercentang sendiri", async () => {
  const dua = [...ST.truk, { perjalanan_id: "p2", number: "JLN-2", armada: "D 2 BB", tanggal: "2026-12-29" }];
  jawab({ ...ST, truk: dua, perjalanan_id: "", pilih_truk: true, rolls: [], calon: [], centang: [] }); await pasang(jendela());
  expect(tombol().disabled).toBe(true); expect(q("kirim-sebab").textContent).toMatch(/Pilih truknya/); expect(q("kirim-truk-daftar")).not.toBeNull(); expect(q("kirim-isi")).toBeNull();
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  jawab({ ...ST, truk: dua, sumber: "belum_dipilih", rolls: [], calon: [R(1), R(2)], centang: [], jatah: { a: 50 } }); await pasang(jendela());
  expect(q("kirim-isi-jumlah-a").textContent).toBe("Belum ada yang dicentang dari 2 roll, jatah truk ini 50 yard."); expect(q("kirim-sebab").textContent).toMatch(/Centang dulu/);
});

test("tidak berwenang menyusun perjalanan: logistik dikabari sekali dan kabarnya terlihat", async () => {
  jawab(BELUM); mockPost.mockResolvedValue({ data: { pada: "2026-12-28T07:05:00+00:00", oleh: "Eko", roll: 3, penerima: 2 } });
  await pasang(jendela(GUDANG));
  expect(mockPost.mock.calls).toEqual([["/api/outbound/so/so1/kabari-logistik", { warehouse_id: "w1", rencana_id: "" }]]);
  expect(q("kirim-truk-kabar").textContent).toMatch(/Logistik sudah dikabari.*3 roll siap/); expect(tombol().disabled).toBe(true); expect(q("kirim-sebab").textContent).toMatch(/Menunggu bagian logistik/);
  await act(async () => { root.unmount(); }); document.body.innerHTML = ""; mockPost.mockClear();
  jawab({ ...BELUM, susun: { ...SUSUN, kabar: { pada: "2026-12-28T07:05:00+00:00", roll: 3, penerima: 2 } } }); await pasang(jendela(GUDANG));
  expect(mockPost).not.toHaveBeenCalled(); expect(q("kirim-truk-kabar").textContent).toMatch(/sudah dikabari/);
});

test("gudang wajib cek muat: tidak ada yang tercentang dari pengambilan, dan yang belum dicek tidak bisa dicentang tangan", async () => {
  jawab({ ...BELUM, wajib_cek: true, centang: [] }); await pasang(jendela());
  expect(q("kirim-isi-centang-RL-1").checked).toBe(false); expect(q("kirim-isi-centang-RL-1").disabled).toBe(true); expect(q("kirim-cek").className).toBe("order-2"); expect(q("lc-start")).not.toBeNull(); expect(q("kirim-sebab").textContent).toMatch(/mewajibkan cek muat/);
});

test("server mati di tengah: layarnya tidak menulis 0 roll, tombolnya melanjutkan surat jalan yang sama", async () => {
  jawab({ ...ST, rolls: [], centang: [], sumber: "dipilih", terhenti: { perjalanan_id: "p1", roll_ids: ["r1", "r2"], rolls: [R(1), R(2)] } }); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-3", surat_jalan: [], sisa: [] } });
  await pasang(jendela()); expect(tombol().textContent).toBe("Lanjutkan surat jalan 2 roll"); expect(tombol().disabled).toBe(false);
  await klik("dispatch-batch-t1"); expect(mockPost.mock.calls[0][1]).toEqual({ roll_ids: ["r1", "r2"] }); expect(mockPost.mock.calls[0][2].params.perjalanan_id).toBe("p1");
});

test("diambil sendiri: judulnya Kirim satu muatan dan tidak menanyakan truk", async () => {
  jawab({ ...ST, perjalanan_id: "", truk: [], centang: ["r1", "r2"] }); await pasang(<KirimMuatan task={{ ...TUGAS, cara_kirim: "ambil" }} user={GUDANG} onClose={() => {}} />);
  expect(q("kirim-muatan-title").textContent).toBe("Kirim satu muatan"); expect(q("kirim-truk-bagian")).toBeNull(); expect(tombol().textContent).toBe("Kirim 2 roll");
});

test("Barang Keluar: Kirim semua dan Kirim sebagian hilang; Buat pengiriman hanya untuk surat jalan yang belum punya pengiriman", async () => {
  const t = { ...TUGAS, status: "dispatched", shipped_qty: 100 }; mockGet.mockResolvedValue({ data: {}, headers: {} });
  const panel = (sj) => <PanelAmbilKirim task={t} user={GUDANG} submitting={false} scan={SCAN} lastShipment={sj} />;
  await pasang(panel({ id: "s1", shipment_no: "SJ-1", logistics_id: "l1", perjalanan_id: "p1" }));
  ["dispatch-all-t1", "dispatch-partial-t1", "dispatch-qty-input", "dispatch-panel", "create-delivery-t1"].forEach((x) => expect(q(x)).toBeNull());
  await act(async () => { root.render(panel({ id: "s1", shipment_no: "SJ-1", logistics_id: null, perjalanan_id: "" })); }); expect(q("create-delivery-t1")).not.toBeNull();
  expect([siapKirim(TUGAS), siapKirim(t), siapKirim({ ...TUGAS, status: "scheduled" })]).toEqual([100, 0, 0]);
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
