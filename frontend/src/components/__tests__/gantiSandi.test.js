// G2-C (keputusan D9) — ganti kata sandi sendiri: satu jendela untuk Profil Saya (komputer) dan tab Lainnya (HP).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockNotify = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) }, API: "/api" }));
jest.mock("../../utils/feedback", () => ({ __esModule: true, notifySuccess: (...a) => mockNotify(...a), default: (...a) => mockNotify(...a) }));
jest.mock("../../features/mobile/MenuHp", () => () => null);
jest.mock("../../features/sales/mobile/MobilePwa", () => ({ MobileInstallCard: () => null, MobilePushCard: () => null, dropPushSubscription: () => Promise.resolve() }));

import { KartuSandi, periksaSandi } from "../GantiSandi";
import MobileAccountMenu from "../../features/mobile/MobileAccountMenu";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let akar; let wadah;
const cari = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { await act(async () => { cari(id).click(); }); await act(async () => {}); };
const isi = async (id, value) => act(async () => {
  const el = cari(id);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
async function pasang(el) {
  wadah = document.createElement("div"); document.body.appendChild(wadah); akar = createRoot(wadah);
  await act(async () => { akar.render(el); });
}
beforeEach(() => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { min_length: 10 } }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { sessions_revoked: 2 } }));
});
afterEach(async () => { if (akar) await act(async () => { akar.unmount(); }); wadah?.remove(); akar = null; });

test("aturan isian: sandi lama wajib, panjang, berbeda, dan ulangan sama", () => {
  expect(periksaSandi({ lama: "", baru: "abcdefghij", ulang: "abcdefghij" }, 10)).toMatch(/sekarang/);
  expect(periksaSandi({ lama: "x", baru: "abc", ulang: "abc" }, 10)).toMatch(/minimal 10/);
  expect(periksaSandi({ lama: "abcdefghij", baru: "abcdefghij", ulang: "abcdefghij" }, 10)).toMatch(/berbeda/);
  expect(periksaSandi({ lama: "x", baru: "abcdefghij", ulang: "abcdefghik" }, 10)).toMatch(/belum sama/);
  expect(periksaSandi({ lama: "x", baru: "abcdefghij", ulang: "abcdefghij" }, 10)).toBe("");
});

test("Profil Saya: panjang dari server, sandi lama ikut dikirim, jumlah perangkat yang keluar disebut", async () => {
  await pasang(<KartuSandi user={{ email: "uji@kn.id" }} />);
  await klik("ganti-sandi-buka");
  expect(cari("ganti-sandi").textContent).toMatch(/Minimal 10 karakter/);
  expect(cari("sandi-lama").type).toBe("password");
  await klik("sandi-tampilkan");
  expect(cari("sandi-baru").type).toBe("text");
  await isi("sandi-lama", "yang-lama"); await isi("sandi-baru", "pendek"); await isi("sandi-ulang", "pendek");
  await klik("ganti-sandi-submit");
  expect(cari("ganti-sandi-error").textContent).toMatch(/minimal 10/);
  expect(mockPost).not.toHaveBeenCalled();
  await isi("sandi-baru", "yang-baru-panjang"); await isi("sandi-ulang", "yang-baru-panjang");
  await klik("ganti-sandi-submit");
  expect(mockPost).toHaveBeenCalledWith("/api/auth/password", { current_password: "yang-lama", new_password: "yang-baru-panjang" });
  expect(mockNotify.mock.calls[0][0]).toMatch(/2 perangkat lain/);
  expect(cari("ganti-sandi")).toBeNull();
});

test("server menolak: pesannya tampil di jendela dan isian tidak hilang", async () => {
  mockPost.mockImplementationOnce(() => Promise.reject({ response: { status: 400, data: { detail: "Kata sandi lama tidak sesuai." } } }));
  await pasang(<KartuSandi user={{}} />);
  await klik("ganti-sandi-buka");
  await isi("sandi-lama", "keliru"); await isi("sandi-baru", "yang-baru-panjang"); await isi("sandi-ulang", "yang-baru-panjang");
  await klik("ganti-sandi-submit");
  expect(cari("ganti-sandi-error").textContent).toMatch(/lama tidak sesuai/);
  expect(cari("sandi-baru").value).toBe("yang-baru-panjang");
});

test("HP: tab Lainnya punya baris Ganti kata sandi yang membuka jendela yang sama", async () => {
  await pasang(<MobileAccountMenu user={{ name: "Uji", role: "sales" }} onLogout={() => {}} />);
  await klik("mobile-ganti-sandi");
  expect(cari("ganti-sandi")).not.toBeNull();
});
