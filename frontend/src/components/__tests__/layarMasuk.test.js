// Layar masuk: akun contoh tidak pernah tampil atau terisi sendiri kecuali penanda `REACT_APP_KN_DEMO_DATA=true` menyala
// (bawaan mati; dinyalakan `docker-compose.dev.yml`). Isi hasil build diperiksa `scripts/guardrails/verify_akun_contoh.py`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const asli = process.env.REACT_APP_KN_DEMO_DATA;
let host; let root;
const q = (id) => host.querySelector(`[data-testid="${id}"]`);

async function buka(penanda, props = {}) {
  if (penanda === undefined) delete process.env.REACT_APP_KN_DEMO_DATA;
  else process.env.REACT_APP_KN_DEMO_DATA = penanda;
  let LoginScreen;
  jest.isolateModules(() => {
    // React yang sama dengan uji ini, supaya hook-nya satu.
    jest.doMock("react", () => React);
    ({ LoginScreen } = require("../LoginScreen"));
  });
  await act(async () => { root.render(<LoginScreen onLogin={() => {}} {...props} />); });
}

beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => {
  await act(async () => { root.unmount(); });
  host.remove();
  if (asli === undefined) delete process.env.REACT_APP_KN_DEMO_DATA; else process.env.REACT_APP_KN_DEMO_DATA = asli;
});

test.each([undefined, "false", ""])("penanda %p: isian kosong, tanpa tombol masuk cepat, tanpa petunjuk sandi", async (penanda) => {
  await buka(penanda);
  expect(q("login-email-input").value).toBe("");
  expect(q("login-password-input").value).toBe("");
  expect(host.querySelectorAll('[data-testid^="demo-login-"]')).toHaveLength(0);
  expect(host.textContent).not.toMatch(/demo|contoh/i);
  expect(q("login-notice").textContent).toBe("Isi email dan sandi akun Anda.");
});

test("penanda mati: pemberitahuan dari aplikasi (sesi berakhir, sandi salah) tetap tampil, dan tombol Masuk mengirim ketikan orang", async () => {
  const kirim = jest.fn();
  await buka(undefined, { notice: "Sesi Anda sudah berakhir — silakan masuk lagi.", onLogin: kirim });
  expect(q("login-notice").textContent).toMatch(/sudah berakhir/);
  const isi = async (el, v) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await isi(q("login-email-input"), "orang@perusahaan.id");
  await isi(q("login-password-input"), "ketikan-uji");
  await act(async () => { q("login-submit-button").click(); });
  expect(kirim).toHaveBeenCalledWith("orang@perusahaan.id", "ketikan-uji");
});

test("penanda menyala (pengembangan dan uji): enam tombol peran masuk dengan satu ketukan", async () => {
  const kirim = jest.fn();
  await buka("true", { onLogin: kirim });
  expect(host.querySelectorAll('[data-testid^="demo-login-"]')).toHaveLength(6);
  await act(async () => { q("demo-login-warehouse-button").click(); });
  expect(kirim).toHaveBeenCalledWith("warehouse@kainnusantara.id", expect.stringMatching(/.{6,}/));
});
