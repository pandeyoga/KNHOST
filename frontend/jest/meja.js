/* global document, window, MouseEvent, module, require */
/**
 * Bantuan uji Meja Peran (susunan `features/desks/meja`): membuka pekerjaan lalu menekan tombol kerjanya, lewat jalan yang sama dengan orangnya.
 *   const { pilih, aksi } = require("../../../jest/meja");
 *   await pilih("desk", "so1");   antrean yang memuat baris itu dibuka, barisnya dipilih, rinciannya tampil di panel kanan
 *   await aksi("desk", "so1");    pilih, lalu tombol kerjanya ditekan (form yang tampil di panel tidak punya tombol ini)
 *   const { layarSempit } = …     layarSempit() sebelum mount: susunan HP (daftar antrean → isinya → rinciannya), dilepas dengan layarSempit(false)
 */
const { act } = require("react");

const cari = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tekan = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); }); await act(async () => {}); };

/** Lebar layar HP untuk `useIsMobile`. */
function layarSempit(ya = true) {
  if (!ya) { delete window.matchMedia; return; }
  window.matchMedia = (query) => ({ matches: Number(/max-width:\s*(\d+)/.exec(query)?.[1]) >= 390, media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
}

/** Di HP daftar antreannya hilang selama isinya atau rinciannya dibuka: mundur dulu lewat tombol Kembali. */
async function kembali(p) {
  for (let i = 0; i < 2; i += 1) {
    const t = cari(`${p}-kerja-kembali`) || cari(`${p}-kembali`);
    if (t) await tekan(t);   // eslint-disable-line no-await-in-loop
  }
}

async function pilih(p, ref) {
  await kembali(p);
  const antrean = () => [...document.body.querySelectorAll(`button[data-testid^="${p}-queue-"]`)].map((b) => b.dataset.testid);
  if (!cari(`${p}-row-${ref}`)) {
    for (const id of antrean()) {   // eslint-disable-line no-restricted-syntax
      await tekan(cari(id));        // eslint-disable-line no-await-in-loop
      if (cari(`${p}-row-${ref}`)) break;
      await kembali(p);             // eslint-disable-line no-await-in-loop
    }
  }
  const baris = cari(`${p}-row-${ref}`);
  if (!baris) throw new Error(`Baris ${ref} tidak ada di antrean mana pun (${antrean().join(", ")}).`);
  await tekan(baris);
  await act(async () => {});
  return cari(`${p}-kerja`);
}

async function aksi(p, ref) {
  await pilih(p, ref);
  const tombol = cari(`${p}-detail-action`);
  if (tombol) await tekan(tombol);
  await act(async () => {});
}

/**
 * Muat ulang mejanya ditahan: keadaan tepat sesudah sebuah simpanan berhasil, sebelum data barunya tiba.
 *   const lepaskan = tahanMuat(mockGet, "/sales-admin/desk");  await klik("simpan");  expect(form).toBeNull();  await lepaskan();
 */
function tahanMuat(mockGet, alamat) {
  const asal = mockGet.getMockImplementation(); const tertahan = [];
  mockGet.mockImplementation((...a) => (String(a[0]).includes(alamat) ? new Promise((r) => { tertahan.push(() => r(asal(...a))); }) : asal(...a)));
  return async () => { mockGet.mockImplementation(asal); await act(async () => { tertahan.forEach((f) => f()); }); await act(async () => {}); };
}

module.exports = { tahanMuat, pilih, aksi, layarSempit, kembali };
