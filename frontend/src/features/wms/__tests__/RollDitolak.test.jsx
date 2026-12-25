// G3-C putaran 5 — roll pesanan yang ditolak MD Quality/QC: tandanya, dua jalan keluarnya menurut izin, dan alamat yang dipanggil.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RollDitolak, { dariDaftar, kalimatGanti } from "../RollDitolak";
import { setAccessContext } from "../../../config/roles";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};   // jsdom tidak punya
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, default: { post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } }, API: "/api" }));
const mockAlasan = jest.fn();
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askConfirm: async () => true, askReason: (...a) => mockAlasan(...a) }));

const R = { roll_id: "roll_1", roll_no: "RL-1", label: "Ditolak MD Quality", alasan: "Warna turun", izin: null };
let host, root;
const pasang = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const tekan = async (id) => { await act(async () => { q(id).click(); }); };
const masuk = (permissions) => setAccessContext({ role: "uji", permissions });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); jest.clearAllMocks(); });

test("gudang: tanda dan alasan terbaca, hanya bisa mengganti roll", async () => {
  masuk({ wms: ["view", "update"] });
  mockPost.mockResolvedValue({ data: { roll_no: "RL-1", ganti: [{ roll_no: "RL-9" }], pending: 0, unit: "meter" } });
  const muat = jest.fn();
  await pasang(<RollDitolak rolls={[R]} orderId="so_1" onBerubah={muat} />);
  expect(q("roll-ditolak-tanda-RL-1").textContent).toBe("Ditolak MD Quality");
  expect(host.textContent).toContain("Warna turun");
  expect(q("roll-ditolak-kirim-RL-1")).toBeNull();
  await tekan("roll-ditolak-ganti-RL-1");
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so_1/roll/roll_1/ganti", undefined);
  expect(muat).toHaveBeenCalledTimes(1);
});

test("yang berizin melepas tahanan bisa mengirim dengan alasan; batal mengisi alasan = tidak ada yang dikirim", async () => {
  masuk({ inspection: ["release"] });
  await pasang(<RollDitolak rolls={[R]} orderId="so_1" />);
  expect(q("roll-ditolak-ganti-RL-1")).toBeNull();
  mockAlasan.mockResolvedValueOnce(null);
  await tekan("roll-ditolak-kirim-RL-1");
  expect(mockPost).not.toHaveBeenCalled();
  mockAlasan.mockResolvedValueOnce("Toko menerima warnanya");
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: "Roll ini baru saja berubah." } } });
  await tekan("roll-ditolak-kirim-RL-1");
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so_1/roll/roll_1/izin-kirim", { reason: "Toko menerima warnanya" });
  expect(q("roll-ditolak-galat").textContent).toContain("baru saja berubah");
});

test("yang sudah diizinkan menyebut nama dan alasannya, tidak ada yang ditolak = tidak tampil apa-apa", async () => {
  masuk({ inspection: ["release"] });
  await pasang(<RollDitolak rolls={[{ ...R, izin: { by: "Budi", reason: "Toko menerima" } }]} orderId="so_1" />);
  expect(q("roll-ditolak-izin-RL-1").textContent).toContain("Budi: Toko menerima");
  expect(q("roll-ditolak-kirim-RL-1")).toBeNull();
  await act(async () => { root.render(<RollDitolak rolls={[]} orderId="so_1" />); });
  expect(host.textContent).toBe("");
});

test("kalimat hasil dan baris daftar ambil", () => {
  expect(kalimatGanti({ roll_no: "RL-1", unit: "meter", ganti: [{ roll_no: "RL-9" }], pending: 20 })).toBe("Gantinya RL-9. 20 meter menjadi Pending karena belum ada roll lain. Kembalikan RL-1 ke rak.");
  expect(dariDaftar([{ id: "a", roll_no: "A", ditolak: null }, { id: "b", roll_no: "B", ditolak: { label: "Gagal QC 4 poin" } }])).toEqual([{ roll_id: "b", roll_no: "B", label: "Gagal QC 4 poin" }]);
});
