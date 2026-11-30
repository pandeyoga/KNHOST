// G6-D T8 (kartu pihak Bagian 4, E8) — panel "Cek buku pembantu" di Posting Gagal.
//  · Semua hijau → satu kalimat "cocok"; buku kuning/merah tampil berbaris (saldo akun, buku pembantu, selisih, sebab).
//  · Nominal tersamar server ("••••") tampil "Rp ••••" (formatter yang ada), bukan Rp 0.
//  · "Periksa sekarang" hanya untuk pemegang `accounting.manage`; klik → POST lalu muat ulang.
//  · Memuat / galat / kosong dibedakan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SubledgerCheckPanel from "../finance/SubledgerCheckPanel";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a),
    patch: () => Promise.resolve({ data: {} }), put: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
async function flush() { for (let i = 0; i < 4; i += 1) await act(async () => {}); }
async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(<SubledgerCheckPanel />); });
  await flush();
  return host;
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); }

const BUKU = (buku, status, extra = {}) => ({
  buku, label: { piutang: "Piutang usaha", piutang_denda: "Piutang denda", titipan: "Titipan & uang muka pelanggan" }[buku],
  status, saldo_akun: 0, saldo_pembantu: 0, selisih: 0, tak_terjelaskan: 0, terjelaskan: [],
  tanpa_pihak: { jumlah: 0, nilai: 0, contoh: [] }, per_pihak: [], catatan: "", ...extra });
const HIJAU = { entity_id: "ent_ksc", entity_label: "Sukacita", tanggal: "2026-11-30", status: "hijau",
  buku: [BUKU("piutang", "hijau"), BUKU("titipan", "hijau")] };
const MERAH = { entity_id: "ent_ksc", entity_label: "Sukacita", tanggal: "2026-11-30", status: "merah", buku: [
  BUKU("piutang", "kuning", { saldo_akun: 1_100_000, saldo_pembantu: 1_000_000, selisih: 100_000,
    terjelaskan: [{ sebab: "jurnal manual", nilai: 100_000 }], tanpa_pihak: { jumlah: 1, nilai: 100_000, contoh: ["JE-9"] } }),
  BUKU("piutang_denda", "merah", { saldo_akun: "••••", saldo_pembantu: "••••", selisih: "••••", tak_terjelaskan: "••••",
    per_pihak: [{ party_id: "cus_a", nama: "Toko A", buku_besar: "••••", pembantu: "••••", selisih: "••••" }] }),
  BUKU("titipan", "hijau")] };

afterEach(() => { mockGet.mockReset(); mockPost.mockReset(); document.body.innerHTML = ""; setAccessContext(null); });

test("semua hijau → kalimat cocok; tanpa izin kelola tombol Periksa sekarang tidak ada", async () => {
  setAccessContext({ role: "custom", permissions: { accounting: ["view"] } });
  mockGet.mockResolvedValue({ data: { items: [HIJAU] } });
  const host = await mount();
  expect(mockGet).toHaveBeenCalledWith("/api/finance/subledger-check");
  expect(q(host, "slc-pt-ent_ksc").textContent).toContain("cocok dengan buku besar");
  expect(q(host, "slc-row-ent_ksc-piutang")).toBeNull();
  expect(q(host, "slc-run")).toBeNull();
});

test("buku kuning/merah berbaris, nominal tersamar tetap Rp ••••, Periksa sekarang memuat ulang", async () => {
  setAccessContext({ role: "custom", permissions: { accounting: ["view", "manage"] } });
  mockGet.mockResolvedValue({ data: { items: [MERAH] } });
  mockPost.mockResolvedValue({ data: MERAH });
  const host = await mount();
  const piutang = q(host, "slc-row-ent_ksc-piutang");
  expect(piutang.textContent).toContain("Piutang usaha");
  expect(piutang.textContent).toContain("1.100.000");
  expect(piutang.textContent).toContain("jurnal manual");
  expect(piutang.textContent).toContain("1 baris tanpa pihak");
  const denda = q(host, "slc-row-ent_ksc-piutang_denda");
  expect(denda.textContent).toContain("Rp ••••");
  expect(denda.textContent).not.toContain("Rp 0");
  expect(q(host, "slc-row-ent_ksc-titipan")).toBeNull();
  expect(q(host, "slc-pihak-ent_ksc-piutang_denda").textContent).toContain("Toko A");
  await click(q(host, "slc-run"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/finance/subledger-check/run");
  expect(mockGet).toHaveBeenCalledTimes(2);
});

test("galat dan kosong dibedakan", async () => {
  setAccessContext({ role: "custom", permissions: { accounting: ["view"] } });
  mockGet.mockRejectedValueOnce(new Error("Network Error"));
  let host = await mount();
  expect(q(host, "slc-error")).not.toBeNull();
  expect(q(host, "slc-empty")).toBeNull();
  document.body.innerHTML = "";
  mockGet.mockResolvedValue({ data: { items: [] } });
  host = await mount();
  expect(q(host, "slc-empty")).not.toBeNull();
});
