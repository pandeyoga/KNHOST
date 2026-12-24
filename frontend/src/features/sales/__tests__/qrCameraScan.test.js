// Pemindai roll di HP: ketikan "Roll R1" dibersihkan, terkunci saat tidak boleh, dan mode kamera saja (G6-C) tanpa kotak kedua.
// (Uji pemeriksaan awal RQC-T11 pindah ke `ajukanRetur.test.js`: formnya diganti satu form retur.)
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QrCameraScan from "../mobile/returns/QrCameraScan";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root;
const pasang = async (el) => { const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const ketik = async (teks) => { const el = q("m-rqc-scan-input"); await act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, teks); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; delete window.BarcodeDetector; delete navigator.mediaDevices; });

test("ketikan 'Roll R1' dikirim sebagai R1; terkunci → tidak dikirim", async () => {
  const kode = jest.fn();
  await pasang(<QrCameraScan onCode={kode} />);
  await ketik("Roll R1"); await act(async () => q("m-rqc-scan-go").click());
  expect(kode).toHaveBeenCalledWith("R1", "ketik");
  await act(async () => root.render(<QrCameraScan onCode={kode} disabled />));
  await ketik("R2"); await act(async () => q("m-rqc-scan-go").click());
  expect(kode).toHaveBeenCalledTimes(1);
});

test("kamera saja: tanpa kamera tidak menampilkan apa pun; ada kamera → hanya tombol pindai", async () => {
  await pasang(<QrCameraScan onCode={() => {}} ketik={false} />);
  expect(q("m-rqc-scan")).toBeNull();
  await act(async () => root.unmount());
  window.BarcodeDetector = function Pendeteksi() {};
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia: () => {} }, configurable: true });
  await pasang(<QrCameraScan onCode={() => {}} ketik={false} />);
  expect(q("m-rqc-scan-cam")).not.toBeNull();
  expect(q("m-rqc-scan-input")).toBeNull();
});
