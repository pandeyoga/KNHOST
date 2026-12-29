// PP-03, tinjauan kedua — izin mengirim roll tanpa tag: diminta, terlihat di lonceng, dan diputuskan. Truknya dipilih di Pengiriman, Siap dimuat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MintaIzin, { izinkanDariNotif } from "../muat/MintaIzin";
import { jumlahKelompok } from "../muat/muatTruk";
import NotificationCenter from "../../../components/NotificationCenter";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockAlasan = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../services/confirmService", () => ({ ...jest.requireActual("../../../services/confirmService"), askReason: (...a) => mockAlasan(...a) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };   // eslint-disable-line no-await-in-loop
const pasang = async (ui) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); await act(async () => { root.render(ui); }); await tunggu(); };
const lepas = async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => { [mockGet, mockPost, mockAlasan].forEach((m) => m.mockReset()); window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  setAccessContext({ role: "gudang_uji", permissions: { wms: ["*"], logistics: ["*"] } }); });
afterEach(async () => { await lepas(); setAccessContext(null); });

const R = (n) => ({ id: `r${n}`, roll_no: `RL-${n}`, product_id: "a", panjang: 50, satuan: "yard", lot: "" });
const ST = { sumber: "semua", perjalanan_id: "", rencana_id: "rk1", truk: [], rolls: [R(1), R(2)], calon: [], centang: ["r1", "r2"], jatah: {}, sj_terbit: [], untagged_rolls: [], ditolak: [], roll_susulan: [], perlu_truk: true };
const jawab = (st) => mockGet.mockImplementation((url) => Promise.resolve({ headers: {}, data: /loading-check$/.test(url) ? st : [] }));

test("jumlah di kepala barang: roll yang tidak ikut disebut", () => {
  const k = (x) => ({ rolls: [1, 2, 3, 4, 5].map(R), jumlah: 3, panjang: 270, satuan: "meter", ...x });
  expect(jumlahKelompok(k())).toBe("3 roll, 270 meter. 2 roll lain tidak ikut.");
  expect(jumlahKelompok(k({ jumlah: 5, panjang: 450 }))).toBe("5 roll, 450 meter");
  expect(jumlahKelompok(k({ jumlah: 0 }))).toBe("Belum ada yang dicentang dari 5 roll");
});

test("roll tanpa tag tanpa orang berizin: izinnya diminta dengan daftar rollnya, lalu layarnya menunggu", async () => {
  mockPost.mockResolvedValue({ data: {} }); const segar = jest.fn(); const p = { orderId: "so1", lingkup: { warehouse_id: "w1" }, rolls: [R(1), R(2)], onBerubah: segar };
  await pasang(<MintaIzin st={ST} {...p} />); expect(q("minta-izin-tombol").textContent).toBe("Minta izin kirim"); await klik("minta-izin-tombol");
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so1/loading-check/minta-izin", { warehouse_id: "w1", rencana_id: "rk1", perjalanan_id: "", roll_ids: ["r1", "r2"] }); expect(segar).toHaveBeenCalled();
  await lepas(); const m = { pada: "2026-12-28T07:05:00+00:00", oleh: "Eko", penerima: 2, rolls: [R(1), R(2)] };
  await pasang(<MintaIzin st={{ ...ST, minta_izin: m }} {...p} />); expect(q("minta-izin-terkirim").textContent).toMatch(/Izin sudah diminta.*2 roll: RL-1, RL-2/); expect(q("minta-izin-tombol").textContent).toBe("Ingatkan lagi");
  await lepas(); await pasang(<MintaIzin st={{ ...ST, minta_izin: { ...m, penerima: 0 } }} {...p} />); expect(q("minta-izin-terkirim").textContent).toMatch(/Belum ada akun yang berwenang/);
});

test("lonceng: Beri izin hanya untuk yang berwenang, menanyakan alasan, dan mengizinkan roll yang disebut saja", async () => {
  const n = { id: "n1", type: "izin_muat", title: "Izin kirim diminta: SO-1", body: "RL-1", action_type: "izin_muat", action_id: "so1:w1:rk1:", read: false, recipient_user: "u" };
  const setuju = jest.fn(); await pasang(<NotificationCenter notifications={[n]} unreadCount={1} currentUserPermissions={{ wms: ["view", "approve"] }} onApprove={setuju} />);
  await klik("notif-bell"); expect(q("notif-approve-n1").textContent).toBe("Beri izin"); await klik("notif-approve-n1"); expect(setuju).toHaveBeenCalledWith(n);
  await lepas(); await pasang(<NotificationCenter notifications={[n]} unreadCount={1} currentUserPermissions={{ wms: ["view", "update"] }} onApprove={setuju} />); await klik("notif-bell"); expect(q("notif-approve-n1")).toBeNull();
  jawab({ ...ST, untagged_rolls: ["RL-1"], minta_izin: { oleh: "Eko", rolls: [R(1)] } }); mockAlasan.mockResolvedValue("labelnya menyusul"); mockPost.mockResolvedValue({ data: {} });
  expect(await izinkanDariNotif(n)).toMatch(/1 roll diizinkan kirim/); expect(mockAlasan.mock.calls[0][0].message).toMatch(/RL-1.*1 di antaranya belum bertag.*Diminta Eko/);
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so1/loading-check/override", { reason: "labelnya menyusul", warehouse_id: "w1", rencana_id: "rk1", roll_ids: ["r1"] });
  jawab({ ...ST, minta_izin: null }); mockPost.mockClear(); expect(await izinkanDariNotif(n)).toMatch(/sudah diputus/); expect(mockPost).not.toHaveBeenCalled();
});
