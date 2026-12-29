/** PP-41 — satu tombol batal: menanyakan server dulu, menyebut akibatnya, dan menulis sebab penolakannya di tempat orang menekan. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import BatalkanUang from "../../components/BatalkanUang";
import PiutangKurangKas from "../finance/cashcount/PiutangKurangKas";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockAlasan = jest.fn();
const mockIzin = jest.fn(() => true);
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a) } }));
jest.mock("../../utils/moneyRequest", () => ({ moneyPost: (...a) => mockPost(...a) }));
jest.mock("../../services/confirmService", () => ({ askReason: (...a) => mockAlasan(...a) }));
jest.mock("../../config/roles", () => ({ canCurrent: (...a) => mockIzin(...a) }));
jest.mock("../../components/FormModal", () => ({ children, onSubmit, submitTestId }) => <div>{children}<button type="button" data-testid={submitTestId} onClick={onSubmit}>Simpan</button></div>);
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../../components/CashAccountField", () => ({ __esModule: true, default: () => null, cashAccountBlocked: () => false, cashAccountBlockReason: () => "" }));

const BOLEH = { boleh: true, judul: "Batalkan pembayaran?", tombol: "Batalkan pembayaran", alasan_min: 5, akibat: "Rp 60.000 keluar lagi dari rekening penerimanya." };
beforeEach(() => { [mockGet, mockPost, mockAlasan].forEach((m) => m.mockReset()); mockIzin.mockReset().mockReturnValue(true); });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let akar, host;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); akar = createRoot(host); });
afterEach(async () => { await act(async () => akar.unmount()); host.remove(); });
const tampil = (el) => act(async () => { akar.render(el); });
const cari = (id) => document.querySelector(`[data-testid="${id}"]`);
const peringatan = () => document.querySelector('[role="alert"]');
const tekan = (id) => act(async () => { cari(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });

test("bertanya dulu, menyebut akibatnya, lalu mengirim alasannya", async () => {
  mockGet.mockResolvedValue({ data: BOLEH }); mockAlasan.mockResolvedValue("salah rekening"); mockPost.mockResolvedValue({ data: { id: "p1", status: "issued" } });
  const selesai = jest.fn();
  await tampil(<BatalkanUang jenis="bayar_denda" docId="p1" butir="b 1" label="Batalkan pembayaran" onDone={selesai} />);
  await tekan("batal-bayar_denda-b 1");
  expect(mockGet).toHaveBeenCalledWith("/api/pembatalan/bayar_denda/p1?butir=b%201");
  expect(mockAlasan.mock.calls[0][0]).toMatchObject({ message: BOLEH.akibat, reasonMinLength: 5, danger: true });
  expect(mockPost).toHaveBeenCalledWith("/api/pembatalan/bayar_denda/p1?butir=b%201", { alasan: "salah rekening" }, expect.any(String));
  expect(selesai).toHaveBeenCalledWith({ id: "p1", status: "issued" });
});

test("tidak boleh: sebab dan jalan keluarnya tampil, tidak ada yang dikirim", async () => {
  mockGet.mockResolvedValue({ data: { boleh: false, sebab: "Kas KK-1 sudah dicocokkan dengan mutasi bank. Buka Rekonsiliasi." } });
  await tampil(<BatalkanUang jenis="bayar_denda" docId="p1" label="Batalkan pembayaran" />);
  await tekan("batal-bayar_denda-p1");
  expect(peringatan().textContent).toContain("Buka Rekonsiliasi");
  expect(mockAlasan).not.toHaveBeenCalled(); expect(mockPost).not.toHaveBeenCalled();
});

test("batal di jendela alasan tidak mengirim apa pun, dan galat kirim tampil", async () => {
  mockGet.mockResolvedValue({ data: BOLEH }); mockAlasan.mockResolvedValueOnce(null).mockResolvedValueOnce("salah rekening");
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: "Pembayaran ini baru saja berubah." } } });
  const selesai = jest.fn();
  await tampil(<BatalkanUang jenis="bayar_denda" docId="p1" label="Batalkan" onDone={selesai} />);
  await tekan("batal-bayar_denda-p1");
  expect(mockPost).not.toHaveBeenCalled();
  await tekan("batal-bayar_denda-p1");
  expect(peringatan().textContent).toContain("baru saja berubah"); expect(selesai).not.toHaveBeenCalled();
});

test("tanpa izin tidak ada tombol; semua izinnya wajib; uang muka vendor biaya memakai izin tagihan biaya", async () => {
  mockIzin.mockImplementation((m, a) => `${m}.${a}` !== "interco.approve");
  await tampil(<BatalkanUang jenis="cair_pinjaman" docId="p1" label="Batalkan" />);
  expect(host.innerHTML).toBe("");
  await tampil(<BatalkanUang jenis="tidak_dikenal" docId="p1" label="Batalkan" />);
  mockIzin.mockImplementation((m) => m === "expense_bill");
  await tampil(<BatalkanUang jenis="bayar_uang_muka" docId="p1" label="Batalkan" />);
  expect(host.innerHTML).toBe("");
  await tampil(<BatalkanUang jenis="bayar_uang_muka" docId="p1" label="Batalkan" biaya />);
  expect(host.querySelector("button")).toBeTruthy();
});

test("kurang kas karyawan: sisanya tampil, diterima, dan pembayarannya punya tombol batal", async () => {
  const d = { id: "opk1", number: "OPK-1", status: "disetujui", perlakuan: "piutang_karyawan", karyawan_nama: "Budi", sisa_piutang: 150000, entity_id: "ent_ksc",
    pelunasan: [{ id: "plk1", amount: 50000, txn_date: "2026-12-20", cash_txn_number: "KM-1" }, { id: "plk0", amount: 1, voided: true }] };
  mockPost.mockResolvedValue({ data: { sisa_piutang: 0 } });
  const sesudah = jest.fn();
  await tampil(<PiutangKurangKas d={d} bolehTerima onSesudah={sesudah} />);
  expect(cari("opk-sisa-piutang").textContent).toContain("150.000");
  expect(cari("batal-pelunasan_kurang_kas-plk1")).toBeTruthy();
  expect(cari("opk-pelunasan-plk0")).toBeNull();
  await tekan("opk-terima-piutang");
  await tekan("opk-terima-simpan");
  expect(sesudah).toHaveBeenCalled();
  expect(mockPost.mock.calls[0][0]).toBe("/api/cash-counts/opk1/pelunasan");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ amount: 150000 });
  await tampil(<PiutangKurangKas d={{ ...d, perlakuan: "selisih_kas" }} bolehTerima />);
  expect(host.innerHTML).toBe("");
});
