// G1-I (K1) — catatan server (berapa barang ikut bawaan PT, berapa yang titik pesannya 0) tampil di kartu pengaturan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SettingCard from "../SettingCard";
import { useSettingsBrowser } from "../SettingsHub";

jest.mock("../../../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("@/components/KNDateTimePicker", () => () => null);
jest.mock("../../../../components/KNDatePicker", () => () => null);
// Nilai grup kunci ini (jawaban `/config/explain`) = mode mati.
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: {
  get: async () => ({ data: { groups: [], items: [], rows: [], caps: {}, stored_value: false } }) } }));
const mockAlasan = jest.fn(async () => null);
const mockTanya = jest.fn();
jest.mock("../../../../services/confirmService", () => ({
  askConfirm: (...x) => mockTanya(...x), askReason: (...x) => mockAlasan(...x) }));
const mockNav = { go: jest.fn(), canOpen: jest.fn() };
jest.mock("../../../../context/AppNavContext", () => ({ useAppNav: () => mockNav }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function kartu(over, props = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const item = { key: "stock.reorder_point_default", label: "Titik pesan bawaan", help: "Artinya.", type: "number", default: 0,
    value: 0, stored_value: 0, scopes: ["global", "entity"], status: "active", source_layer: "global", source_label: "Aturan grup",
    consumers: [], scheduled: [], ...over };
  const kosong = () => {};
  await act(async () => { createRoot(host).render(<SettingCard item={item} scopeType="entity" scopeId="e" scopeLabel="KANDA" canEdit
    onSave={async () => true} onReset={kosong} onClearEntity={kosong} onWhy={kosong} onSimulate={kosong}
    onHistory={kosong} {...props} />); });
  return props.host ? host : host.querySelector(`[data-testid="cfg-catatan-${item.key}"]`);
}

test("catatan tampil bila server mengirimnya, tidak ada bila kosong", async () => {
  expect((await kartu({ catatan: "12 barang ikut angka ini, 3 barang diisi 0." })).textContent).toBe("12 barang ikut angka ini, 3 barang diisi 0.");
  expect(await kartu({})).toBeNull();
});

const MODE = { key: "inventory.mode_adaptasi", label: "Mode adaptasi persediaan", type: "bool",
  value: true, stored_value: true,
  catatan: "Saldo awal persediaan KANDA belum dicatat.",
  catatan_aksi: { label: "Catat saldo awal persediaan", view: "closing", preset: { seksi: "persediaan" } },
  peringatan_ubah: { nilai: false, teks: "Bila mode dimatikan sekarang, catat saldo awalnya segera sesudahnya." } };
const klik = async (host, id) => { await act(async () => { host.querySelector(`[data-testid="${id}"]`).click(); }); };

test("tombol menuju pencatatan saldo awal hanya untuk yang boleh membuka layarnya", async () => {
  mockNav.canOpen.mockReturnValue(true);
  const host = await kartu(MODE, { host: true });
  await klik(host, "cfg-catatan-aksi-inventory.mode_adaptasi");
  expect(mockNav.go).toHaveBeenCalledWith("closing", { preset: { seksi: "persediaan" } });
  mockNav.canOpen.mockReturnValue(false);
  const tanpaHak = await kartu(MODE, { host: true });
  expect(tanpaHak.querySelector('[data-testid="cfg-catatan-aksi-inventory.mode_adaptasi"]')).toBeNull();
});

test.each([["high"], ["low"]])("mematikan mode (risiko %s): peringatan di konfirmasi, tidak menahan", async (risk) => {
  mockTanya.mockReset();
  mockTanya.mockResolvedValue(true);
  const simpan = jest.fn(async () => true);
  const host = await kartu({ ...MODE, risk }, { host: true, onSave: simpan });
  await klik(host, "cfg-input-inventory.mode_adaptasi");
  await klik(host, "cfg-save-inventory.mode_adaptasi");
  expect(mockTanya.mock.calls[0][0].message).toContain("catat saldo awalnya segera sesudahnya");
  expect(simpan).toHaveBeenCalledTimes(1);
  expect(simpan.mock.calls[0][0].value).toBe(false);
});

test("menyalakan mode tidak memunculkan peringatan mematikan", async () => {
  mockTanya.mockReset();
  mockTanya.mockResolvedValue(true);
  const host = await kartu({ ...MODE, value: false, stored_value: false, risk: "high" }, { host: true });
  await klik(host, "cfg-input-inventory.mode_adaptasi");
  await klik(host, "cfg-save-inventory.mode_adaptasi");
  expect(mockTanya.mock.calls[0][0].message).not.toContain("segera sesudahnya");
});

test("mengikuti nilai grup atau memakai nilai bawaan juga memberi peringatan bila mode jadi mati", async () => {
  let s = null;
  const Pakai = () => { s = useSettingsBrowser({ selectedEntity: "ent_k" }); return null; };
  await act(async () => { createRoot(document.createElement("div")).render(<Pakai />); });
  await act(async () => { await s.onClearEntity(MODE); await s.onReset({ ...MODE, default: false }, "entity"); });
  const pesan = mockAlasan.mock.calls.map((c) => c[0].message);
  expect(pesan).toHaveLength(2);
  pesan.forEach((x) => expect(x).toContain("catat saldo awalnya segera sesudahnya"));
  await act(async () => { await s.onReset({ ...MODE, default: true }, "entity"); });
  expect(mockAlasan.mock.calls[2][0].message).not.toContain("segera sesudahnya");
});
