// P1-C — dua orang menyimpan pengaturan yang sama: yang kedua diberi tahu DI KARTUNYA, nilai terbarunya terlihat, dan yang sedang
// diketik (nilai + alasan) tidak hilang. Simpan berikutnya membawa nilai yang baru dilihat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { configApi } from "../configApi";
import SettingsHub from "../SettingsHub";

jest.mock("../../../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: () => Promise.resolve({ data: {} }), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const ketik = (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
afterEach(() => { document.body.innerHTML = ""; jest.restoreAllMocks(); });

const PESAN = "Batas uji sudah diubah Dewi Manager (09.12 WIB) sejak layar ini dibuka. Simpanan Anda belum masuk.";
async function pasang(lebih = {}) {
  let nilai = 10;
  const kunci = () => ({
    key: "uji.batas", label: "Batas uji", help: "", impact: "", example: "", type: "int", value: nilai, default: 10, group: "uji",
    section: "a", scopes: ["global"], status: "active", source_layer: "global", risk: "low", consumers: [], scheduled: [], ...lebih });
  const groups = [{ id: "uji", label: "Uji", count: 1, sections: [{ id: "a", label: "Bagian" }] }];
  jest.spyOn(configApi, "registry").mockImplementation(async () => ({ groups, entries: [kunci()],
    caps: { settings_manage: true, global_write: true } }));
  jest.spyOn(configApi, "health").mockResolvedValue({ rows: [] });
  jest.spyOn(configApi, "effective").mockImplementation(async () => { await new Promise((r) => setTimeout(r, 0)); return { items: [kunci()] }; });
  jest.spyOn(configApi, "pratinjauBerlaku").mockResolvedValue({ dari: 10, tertutup_sesudah: [] });
  const simpan = jest.spyOn(configApi, "save").mockImplementation(async ([isi]) => {
    if (isi.dilihat !== nilai) {
      throw Object.assign(new Error("409"), { response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: PESAN,
        isian: [{ field: "uji.batas", label: "Batas uji", oleh: "Dewi Manager" }], terkini: { "uji.batas": nilai } } } } });
    }
    nilai = isi.value; return { saved: [{}] };
  });
  const host = document.createElement("div"); document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<SettingsHub currentUser={{ role: "admin" }} entities={[]} />); });
  await tunggu();
  await act(async () => { q("cfg-tab-settings").click(); });
  await tunggu();
  const buka = q("cfg-card-toggle-uji.batas");
  if (buka) await act(async () => { buka.click(); });
  return { simpan, rekan: (v) => { nilai = v; } };
}

test("ditolak: pesannya di kartu, ketikan dan alasan tetap, simpan lagi membawa nilai yang baru dilihat", async () => {
  const { simpan, rekan } = await pasang();
  await ketik(q("cfg-input-uji.batas"), "25");
  await ketik(q("cfg-reason-uji.batas"), "musim ramai");
  rekan(12);
  await act(async () => { q("cfg-save-uji.batas").click(); });
  await tunggu(); await tunggu();
  expect(simpan.mock.calls[0][0][0]).toMatchObject({ value: 25, dilihat: 10 });
  expect(q("cfg-usang-uji.batas").textContent).toContain("Dewi Manager");
  expect(q("cfg-input-uji.batas").value).toBe("25");
  expect(q("cfg-reason-uji.batas").value).toBe("musim ramai");
  expect(q("cfg-dirty-uji.batas").textContent).toContain("12");
  await act(async () => { q("cfg-save-uji.batas").click(); });
  await tunggu(); await tunggu();
  expect(simpan.mock.calls[1][0][0]).toMatchObject({ value: 25, dilihat: 12 });
  expect(q("cfg-usang-uji.batas")).toBeNull();
});

test("kunci bertanggal: dialog tanggalnya ditutup, supaya Simpan kedua tidak ditekan sebelum pemberitahuannya terbaca", async () => {
  const { rekan } = await pasang({ bertanggal: true });
  await ketik(q("cfg-input-uji.batas"), "25");
  await act(async () => { q("cfg-save-uji.batas").click(); });
  await tunggu(); await tunggu();
  expect(q("cfg-berlaku-uji.batas")).not.toBeNull();
  rekan(12);
  await act(async () => { q("cfg-berlaku-uji.batas-save").click(); });
  await tunggu(); await tunggu();
  expect(q("cfg-berlaku-uji.batas")).toBeNull();
  expect(q("cfg-usang-uji.batas").textContent).toContain("Dewi Manager");
  expect(q("cfg-input-uji.batas").value).toBe("25");
});
