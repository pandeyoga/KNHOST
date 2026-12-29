/**
 * Dibaca Jest sebelum tiap berkas uji.
 *
 * `JendelaPortal` memindahkan jendela ke luar isi halaman. Di uji ia digambar di tempatnya, supaya uji yang membaca layarnya lewat wadahnya sendiri
 * (`host.textContent`, `host.querySelector`) tetap benar-benar melihat isi jendela: tanpa ini pernyataan "tidak ada …" lulus begitu saja pada wadah kosong.
 * Letak aslinya diuji dengan `jest.unmock` di `components/__tests__/lapisanSatuPengatur.test.js` dan `features/__tests__/gudang2SusunanGudang.test.js`,
 * dan di peramban lewat `scripts/ui/uji_lapisan.js`.
 */
jest.mock("./components/JendelaPortal", () => {
  const { createElement } = require("react");
  const henti = (e) => e.stopPropagation();
  return { __esModule: true, default: ({ children }) => createElement("div", { onClick: henti, onDoubleClick: henti, onSubmit: henti }, children) };
});
