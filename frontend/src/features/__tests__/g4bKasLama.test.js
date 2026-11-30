// G4-B T4 (keputusan pemilik B5) — panel penetapan kas lama tanpa rekening di Kas & Bank › Rekening & Saldo: keadaan
// ambigu per jenis kas + pop-up "Tetapkan rekening" (Finance memilih rekening; `POST /bank-accounts/kas-lama/tetapkan`
// ber-kunci idempotensi). Tanpa kelola rekening → hanya pemberitahuan. "Semua PT" → tidak menggambar apa pun.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KasLamaPanel, { kalimatKasLama } from "../finance/KasLamaPanel";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), defaults: { headers: { common: {} } } }, API: "/api",
}));

const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id, host = document) => host.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await tick();
  return { host, root };
}
afterEach(() => { document.body.innerHTML = ""; });

const ITEM = { cash_type: "kas_kecil", label: "kas kecil", jumlah: 3, bersih: 7750000,
  rekening: [{ id: "toko", name: "Kas Toko" }, { id: "gudang", name: "Kas Kecil Gudang" }],
  dapat_ditetapkan: { jumlah: 3, bersih: 7750000 }, tertahan: { jumlah: 0, bersih: 0 }, alasan_tertahan: "" };

beforeEach(() => {
  axios.get.mockReset(); axios.post.mockReset();
  axios.get.mockResolvedValue({ data: { entity_id: "ent1", items: [ITEM] } });
});

test("keadaan ambigu: kalimat jumlah & bersih + tertahan; tombol Tetapkan hanya untuk kelola rekening", async () => {
  const { host } = await mount(<KasLamaPanel entityId="ent1" canConfigure={false} />);
  expect(axios.get).toHaveBeenCalledWith("/api/bank-accounts/kas-lama", { params: { entity_id: "ent1" } });
  expect(q("kas-lama-kas_kecil", host).textContent).toContain(kalimatKasLama(ITEM));
  expect(q("kas-lama-kas_kecil", host).textContent).toMatch(/bersih Rp\s?7\.750\.000/);
  expect(q("kas-lama-kas_kecil", host).textContent).toMatch(/Opname dan isi ulang kas kecil PT ini tertahan/);
  expect(q("kas-lama-kas_kecil-tetapkan", host)).toBeNull();
});

test("Semua PT → tidak memuat dan tidak menggambar", async () => {
  const { host } = await mount(<KasLamaPanel entityId="all" canConfigure />);
  expect(axios.get).not.toHaveBeenCalled();
  expect(q("kas-lama-panel", host)).toBeNull();
});

test("Tetapkan: pilih rekening → POST {entity_id, cash_type, account_id, catatan} berkunci → muat ulang + kabar", async () => {
  axios.post.mockResolvedValue({ data: { jumlah: 3, bersih: 7750000, account_id: "gudang",
    pesan: "3 kas lama tanpa rekening (bersih Rp 7.750.000) ditetapkan ke Kas Kecil Gudang." } });
  const onDone = jest.fn();
  const { host } = await mount(<KasLamaPanel entityId="ent1" canConfigure onDone={onDone} />);
  await act(async () => { q("kas-lama-kas_kecil-tetapkan", host).click(); });
  expect(q("kas-lama-submit").disabled).toBe(true);                       // belum memilih rekening (dua pilihan)
  expect(q("kas-lama-modal").textContent).toMatch(/3 kas lama tanpa rekening \(bersih Rp\s?7\.750\.000\)/);
  await act(async () => { q("kas-lama-rek-gudang").click(); });
  const cat = q("kas-lama-catatan");
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(cat), "value").set.call(cat, "Milik gudang");
    cat.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(q("kas-lama-ringkas").textContent).toMatch(/Rekening terpilih: Kas Kecil Gudang/);
  axios.get.mockResolvedValue({ data: { entity_id: "ent1", items: [] } });
  await act(async () => { q("kas-lama-submit").click(); });
  await tick();
  const [url, body, cfg] = axios.post.mock.calls[0];
  expect(url).toBe("/api/bank-accounts/kas-lama/tetapkan");
  expect(body).toEqual({ entity_id: "ent1", cash_type: "kas_kecil", account_id: "gudang", catatan: "Milik gudang" });
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect(onDone).toHaveBeenCalledWith("3 kas lama tanpa rekening (bersih Rp 7.750.000) ditetapkan ke Kas Kecil Gudang.");
  expect(q("kas-lama-modal")).toBeNull();
  expect(q("kas-lama-panel", host)).toBeNull();                            // tidak ada lagi keadaan ambigu
});

test("galat server tampil di dalam pop-up; pop-up tetap terbuka", async () => {
  axios.post.mockRejectedValue({ response: { status: 400, data: { detail: "Rekening ini sudah tidak aktif." } } });
  const { host } = await mount(<KasLamaPanel entityId="ent1" canConfigure />);
  await act(async () => { q("kas-lama-kas_kecil-tetapkan", host).click(); });
  await act(async () => { q("kas-lama-rek-toko").click(); });
  await act(async () => { q("kas-lama-submit").click(); });
  await tick();
  expect(q("kas-lama-modal").textContent).toMatch(/Rekening ini sudah tidak aktif\./);
});

test("PT ber-akun per rekening: bagian tertahan ditulis; tanpa bagian yang bisa ditetapkan → tanpa tombol", async () => {
  const alasan = "2 kas lama tanpa rekening (bersih Rp 1.500.000) tercatat sebelum PT Uji memakai akun buku besar per rekening.";
  axios.get.mockResolvedValue({ data: { items: [{ ...ITEM, jumlah: 2, dapat_ditetapkan: { jumlah: 0, bersih: 0 },
    tertahan: { jumlah: 2, bersih: 1500000 }, alasan_tertahan: alasan }] } });
  const { host } = await mount(<KasLamaPanel entityId="ent1" canConfigure />);
  expect(q("kas-lama-kas_kecil-tertahan", host).textContent).toBe(alasan);
  expect(q("kas-lama-kas_kecil-tetapkan", host)).toBeNull();
});
