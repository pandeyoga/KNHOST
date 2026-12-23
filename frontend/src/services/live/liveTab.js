// DS-T6 — id acak tab ini untuk "data seketika" (spec §5.1). axios mengirimnya sebagai header `X-Live-Client`
// (apiClient.js), server menyalinnya ke `origin` sinyal, sehingga tab pengubah mengenali perubahannya sendiri.
// Satu nilai per muat halaman (per tab). Modul ini tidak mengimpor apa pun supaya apiClient bebas siklus impor.
const HURUF = "abcdefghijklmnopqrstuvwxyz";
const PANJANG = 8;

function acak() {
  const kripto = typeof globalThis !== "undefined" ? globalThis.crypto : undefined;
  const angka = new Uint8Array(PANJANG);
  if (kripto && typeof kripto.getRandomValues === "function") kripto.getRandomValues(angka);
  else for (let i = 0; i < PANJANG; i += 1) angka[i] = Math.floor(Math.random() * 256);
  let hasil = "";
  for (let i = 0; i < PANJANG; i += 1) hasil += HURUF[angka[i] % HURUF.length];
  return hasil;
}

/** `"tab_" + 8 huruf acak`, mis. `tab_qkzmwhrb`. */
export const LIVE_TAB_ID = `tab_${acak()}`;
