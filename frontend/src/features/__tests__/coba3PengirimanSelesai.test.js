// COBA-3 — pengiriman yang hanya berisi surat jalan lama bisa dibatalkan, diubah, dan dikeluarkan isinya; yang suratnya terbit dari pengiriman ini tidak.
// Tab Selesai menyebut nomor pengirimannya dan membukanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import HistoryPanel from "../logistics/HistoryPanel";
import PerjalananRinci from "../logistics/rencana/PerjalananRinci";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: async () => true }));
jest.mock("../kerja/Obrolan", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const user = { id: "u1", role: "warehouse", permissions: { wms: ["*"], logistics: ["view", "update", "manage"] }, allowed_entity_ids: ["e"], view_resources: null };
const M = (n, surat) => ({ id: `mu${n}`, urut: n, order_id: `so${n}`, rencana_id: "", order_number: `SO-${n}`, customer_name: "Toko Sinar", tujuan: "Bandung", kota: "Bandung", barang: [], surat_jalan: [], kurang: [], rolls: [], cek: null, tanpa_tag: null,
  tahan: null, surat: { nomor: `SJ-${n}`, cetakan: 1, berlaku: true, lama: true, roll: 1, jumlah: [], ...surat } });
const P = { id: "p1", number: "JLN-1", status: "disusun", status_label: "Disusun", mode: "own_fleet", armada: "D 1 AA", tanggal: "2026-12-29", warehouse_id: "w1", gudang_asal: "Transit", photos: [], jemput: [], pengiriman: [], timeline: [], surat_batal: [], versi: 1,
  tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" } };
let host; let root; let p; let riwayat;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
const pasang = async (ui) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(ui); }); await tunggu(); };
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => {
  [mockGet, mockPost, mockTanya].forEach((m) => m.mockReset()); setAccessContext(user); mockPost.mockResolvedValue({ data: {} });
  Element.prototype.scrollTo = () => {}; window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  mockGet.mockImplementation((url) => Promise.resolve({ data: /perjalanan\/p1$/.test(url) ? p : /logistics\/history$/.test(url) ? riwayat : [], headers: {} }));
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; setAccessContext(null); });
const rinci = () => pasang(<PerjalananRinci id="p1" currentUser={user} canManage canUpdate onClose={() => {}} />);

test("isinya hanya surat jalan lama: bisa dibatalkan, dan pertanyaannya menyebut suratnya tetap berlaku", async () => {
  p = { ...P, muatan: [M(1), M(2)] }; mockTanya.mockResolvedValue("Truknya rusak");
  await rinci();
  expect(q("rinci-keluarkan-1")).toBeTruthy();
  await klik("perjalanan-menu");
  expect(q("perjalanan-ubah").disabled).toBe(false); expect(q("perjalanan-batal").disabled).toBe(false);
  await klik("perjalanan-batal");
  expect(mockTanya.mock.calls[0][0].message).toBe("Semua barangnya kembali Siap dimuat. Surat jalan lama tetap berlaku.");
  expect(mockPost).toHaveBeenCalledWith("/api/logistics/perjalanan/p1/batal", { alasan: "Truknya rusak" });
});

test("ada surat yang terbit dari pengiriman ini: batalkan suratnya dulu", async () => {
  p = { ...P, muatan: [M(1), M(2, { lama: false })] };
  await rinci();
  expect(q("rinci-keluarkan-1")).toBeTruthy(); expect(q("rinci-keluarkan-2")).toBeNull();
  await klik("perjalanan-menu");
  expect(q("perjalanan-batal").disabled).toBe(true); expect(q("perjalanan-ubah").disabled).toBe(true);
});

test("Selesai menyebut nomor pengirimannya dan membukanya; yang tanpa pengiriman memakai nomornya sendiri", async () => {
  const D = { mode: "own_fleet", mode_label: "Armada sendiri", customer_name: "Toko Sinar", order_number: "SO-1", status: "delivered", status_label: "Terkirim", shipment_nos: ["SJ-1"], delivered_at: "2026-12-29T03:00:00+00:00" };
  riwayat = { rows: [{ ...D, id: "d1", number: "KRM-7", perjalanan_id: "p1", perjalanan_number: "JLN-1" }, { ...D, id: "d2", number: "KRM-2" }], total: 2, stats: {} };
  const buka = jest.fn(); const bukaPengiriman = jest.fn();
  await pasang(<HistoryPanel params={{}} onOpen={buka} onBukaPengiriman={bukaPengiriman} />);
  expect(q("history-row-d1").textContent).toContain("JLN-1"); expect(q("history-row-d2").textContent).toContain("KRM-2");
  await klik("history-pengiriman-d1");
  expect(bukaPengiriman).toHaveBeenCalledWith("p1"); expect(buka).not.toHaveBeenCalled();
});
