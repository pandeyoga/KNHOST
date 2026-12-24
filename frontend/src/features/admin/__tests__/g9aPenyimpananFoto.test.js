// G9-A — Integrasi & Audit, bagian "Penyimpanan foto": kunci hanya-tulis, tidak bisa dihidupkan sebelum uji lulus, pertanyaan
// pasti sebelum mengosongkan server, dan jenis yang tetap di server tidak punya centang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockKirim = jest.fn();
const mockTanya = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", BACKEND_URL: "",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockKirim("post", ...a), put: (...a) => mockKirim("put", ...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../services/confirmService", () => ({ askConfirm: (...a) => mockTanya(...a) }));
jest.mock("../../../utils/feedback", () => ({ notifySuccess: jest.fn() }));

/* eslint-disable import/first */
import PenyimpananFotoPanel, { tulisUkuran } from "../PenyimpananFotoPanel";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 8) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const isi = async (id, nilai) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
const KOSONG = {
  account_id: "", bucket: "", access_key_id: "", punya_rahasia: false, rahasia_terbaca: true, pengaman_kunci: true, lengkap: false,
  aktif: false, pernah_hidup: false, teruji_pada: "", lama_simpan_hari: 30,
  jenis: [{ id: "foto_barang", nama: "Foto barang", boleh: true, dipilih: true, server: 105, server_ukuran: 1572864, belum_pindah: 105, awan: 0, awan_ukuran: 0 },
    { id: "kunjungan", nama: "Foto kunjungan sales", boleh: false, dipilih: false }],
  pemindahan: { menunggu: 0, terkirim: 0, di_server: 0, di_server_ukuran: 0, kosongkan: 0, berjalan: false, gagal_jumlah: 0 }, gagal: [],
};
const TERSIMPAN = { ...KOSONG, account_id: "a".repeat(32), bucket: "foto-kn", access_key_id: "akses-1", punya_rahasia: true, lengkap: true };
const HIDUP = { ...TERSIMPAN, aktif: true, pernah_hidup: true, teruji_pada: "2026-12-24T03:00:00+00:00" };
let akar = null;
async function pasang(d) {
  mockGet.mockResolvedValue({ data: d });
  const host = document.createElement("div");
  document.body.appendChild(host);
  akar = createRoot(host);
  await act(async () => { akar.render(<PenyimpananFotoPanel />); });
  await flush();
}
beforeEach(() => { mockTanya.mockResolvedValue(false); mockKirim.mockResolvedValue({ data: KOSONG }); });
afterEach(async () => { if (akar) await act(async () => { akar.unmount(); }); akar = null; document.body.innerHTML = ""; jest.clearAllMocks(); });

test("belum diisi: mati, tidak bisa diuji atau dihidupkan, tombol pindah belum tampil", async () => {
  await pasang(KOSONG);
  expect(q("foto-awan-keadaan").textContent).toBe("Mati, foto di server");
  expect(q("foto-awan-uji").disabled && q("foto-awan-hidupkan").disabled && q("foto-awan-simpan").disabled).toBe(true);
  expect(q("foto-awan-pindahkan")).toBeNull();
  expect(q("foto-awan-jenis-tabel").textContent).toContain("105 foto, 1,5 MB");
  expect(q("foto-awan-pilih-foto_barang").checked).toBe(true);
  expect(q("foto-awan-pilih-kunjungan")).toBeNull();
  expect(q("foto-awan-jenis-tabel").textContent).not.toContain("Foto kunjungan sales");
  expect(q("foto-awan-tetap").textContent).toMatch(/^Tetap di server.*: Foto kunjungan sales\.$/);
});

test("hanya isian yang berubah yang dikirim; kunci rahasia kosong lagi sesudah disimpan", async () => {
  await pasang(TERSIMPAN);
  mockKirim.mockResolvedValue({ data: TERSIMPAN });
  expect(q("foto-awan-secret_access_key").value).toBe("");
  expect(q("foto-awan-secret_access_key").type).toBe("password");
  await isi("foto-awan-secret_access_key", " rahasia-baru ");
  expect(q("foto-awan-uji").disabled).toBe(true);   // yang diuji adalah isian tersimpan
  await klik("foto-awan-simpan");
  expect(mockKirim).toHaveBeenCalledWith("put", "/api/admin/integrations/penyimpanan-foto", { secret_access_key: "rahasia-baru" });
  expect(q("foto-awan-secret_access_key").value).toBe("");
});

test("uji sambungan gagal: langkah dan sebabnya tampil, belum bisa dihidupkan", async () => {
  await pasang(TERSIMPAN);
  mockKirim.mockResolvedValue({ data: { ok: false, langkah: [{ nama: "Menyimpan berkas", ok: false }], sebab: "Bucket itu tidak ditemukan." } });
  await klik("foto-awan-uji");
  expect(q("foto-awan-hasil-uji").textContent).toContain("Menyimpan berkas gagal");
  expect(q("foto-awan-hasil-uji").textContent).toContain("Bucket itu tidak ditemukan.");
  expect(q("foto-awan-hidupkan").disabled).toBe(true);
});

test("kosongkan: bertanya dulu; batal = tidak ada yang dikirim", async () => {
  await pasang({ ...HIDUP, jenis: [{ ...KOSONG.jenis[0], belum_pindah: 0 }], pemindahan: { ...KOSONG.pemindahan, terkirim: 105, di_server: 105, di_server_ukuran: 1572864 } });
  expect(q("foto-awan-kemajuan").textContent).toContain("Semua 105 foto");
  await klik("foto-awan-kosongkan");
  expect(mockTanya.mock.calls[0][0]).toMatchObject({ title: "Hapus 105 salinan foto di server?", danger: true });
  expect(mockKirim).not.toHaveBeenCalled();
  mockTanya.mockResolvedValue(true);
  await klik("foto-awan-kosongkan");
  expect(mockKirim).toHaveBeenCalledWith("post", "/api/admin/integrations/penyimpanan-foto/kosongkan");
});

test("foto lama yang belum diminta pindah disebut, jadi tidak tertulis seolah semuanya sudah pindah", async () => {
  await pasang({ ...HIDUP, pemindahan: { ...KOSONG.pemindahan, terkirim: 1 } });
  expect(q("foto-awan-kemajuan").textContent).toBe("1 foto sudah di Cloudflare. 105 foto lama masih di server saja.");
  expect(q("foto-awan-pindahkan").disabled).toBe(false);
  expect(q("foto-awan-kosongkan").disabled).toBe(true);
});

test("kemajuan dan yang gagal beserta sebabnya", async () => {
  await pasang({ ...HIDUP, jenis: [{ ...KOSONG.jenis[0], belum_pindah: 0 }], pemindahan: { ...KOSONG.pemindahan, terkirim: 60, menunggu: 45, gagal_jumlah: 1 },
    gagal: [{ berkas: "x.jpg", jenis: "Foto barang", sebab: "Cloudflare belum bisa dihubungi. Dicoba lagi otomatis." }] });
  expect(q("foto-awan-kemajuan").textContent).toContain("60 dari 105 foto sudah di Cloudflare");
  expect(document.querySelector('[role="progressbar"]').getAttribute("aria-valuenow")).toBe("57");
  expect(q("foto-awan-gagal").textContent).toContain("Cloudflare belum bisa dihubungi");
});

test("centang jenis langsung disimpan", async () => {
  await pasang(HIDUP);
  mockKirim.mockResolvedValue({ data: HIDUP });
  await klik("foto-awan-pilih-foto_barang");
  expect(mockKirim).toHaveBeenCalledWith("put", "/api/admin/integrations/penyimpanan-foto", { jenis: [] });
});

test("ukuran ditulis dalam satuan yang wajar", () => {
  expect([0, 500, 2048, 65011712, 3221225472].map(tulisUkuran)).toEqual(["0 KB", "1 KB", "2 KB", "62 MB", "3 GB"]);
});
