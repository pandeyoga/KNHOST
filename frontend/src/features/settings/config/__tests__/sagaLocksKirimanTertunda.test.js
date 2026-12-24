// Tinjauan akhir G6 kursi makloon I-2 — layar Kunci Saga memperingatkan bila Order Makloon membawa kiriman per kiriman
// yang gagal di tengah: tuntaskan dengan menutup ulang penerimaannya; pengakuan efek tetap dikirim saat melepas.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../../services/apiClient";
import { askConfirm, askReason } from "../../../../services/confirmService";
import SagaLocksPanel from "../SagaLocksPanel";

jest.mock("../../../../services/apiClient", () => ({
  __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() },
}));
jest.mock("../../../../services/confirmService", () => ({ askReason: jest.fn(), askConfirm: jest.fn() }));
jest.mock("../../../../utils/feedback", () => ({ notifySuccess: jest.fn() }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
afterEach(() => { document.body.innerHTML = ""; jest.clearAllMocks(); });

const BARIS = { collection: "makloon_orders", id: "mko_1", status: "in_process",
  saga_lock: { action: "makloon_kiriman", token: "lk_1", failed_at: "2026-11-30T05:00:00Z" } };

async function pasang(ins) {
  axios.get.mockImplementation(async (url) => (url.endsWith("/inspect") ? { data: ins } : { data: [BARIS] }));
  axios.post.mockResolvedValue({ data: { released: true } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<SagaLocksPanel />); });
  await act(async () => { host.querySelector('[data-testid="saga-lock-release-mko_1"]').click(); });
  return host;
}

test("I-2 — kiriman setengah jalan disebut beserta GRN-nya; pelepasan tetap mengakui efek", async () => {
  askReason.mockResolvedValue("sudah diperiksa, GRN ditutup ulang sesudahnya");
  await pasang({ active: false, lock: { token: "lk_1" }, kiriman_tertunda: [{ seq: 1, grn_id: "grn_a", grn_number: "GRN-A01" }],
    effects: [{ collection: "inventory_movements", count: 1, samples: ["mov_1"] },
      { collection: "kiriman_setengah_jalan", count: 1, samples: ["langkah 1: GRN-A01"] }] });
  const arg = askReason.mock.calls[0][0];
  expect(arg.message).toMatch(/KIRIMAN SETENGAH JALAN: langkah 1 lewat penerimaan GRN-A01/);
  expect(arg.message).toMatch(/tutup ulang penerimaan itu/);
  expect(arg.message).toMatch(/EFEK SUDAH TERPOSTING: 1 inventory_movements \(mov_1\)/);
  expect(arg.message).not.toMatch(/kiriman_setengah_jalan/);
  expect(arg.danger).toBe(true);
  expect(axios.post).toHaveBeenCalledWith("/api/saga-locks/makloon_orders/mko_1/release",
    { reason: "sudah diperiksa, GRN ditutup ulang sesudahnya", acknowledge_effects: true, lock_token: "lk_1" });
});

test("I-2 — tanpa kiriman tertunda pesan lama tetap", async () => {
  askReason.mockResolvedValue(null);
  await pasang({ active: false, lock: { token: "lk_1" }, kiriman_tertunda: [], effects: [] });
  expect(askReason.mock.calls[0][0].message).toBe(
    "Tidak ditemukan efek hilir sesudah kunci diklaim. Aksi dapat dijalankan ulang sesudah kunci dilepas.");
  expect(axios.post).not.toHaveBeenCalled();
});

test("G7-T — kunci yang menyimpan niatnya: Lanjutkan meneruskan proses; yang lain hanya bisa dilepas", async () => {
  axios.get.mockResolvedValue({ data: [{ ...BARIS, bisa_dilanjutkan: true }, { ...BARIS, id: "mko_2" }] });
  axios.post.mockResolvedValue({ data: { resumed: true } });
  askConfirm.mockResolvedValue(true);
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<SagaLocksPanel />); });
  expect(host.querySelector('[data-testid="saga-lock-resume-mko_2"]')).toBeNull();
  await act(async () => { host.querySelector('[data-testid="saga-lock-resume-mko_1"]').click(); });
  expect(axios.post).toHaveBeenCalledWith("/api/saga-locks/makloon_orders/mko_1/resume");
});

test("G7-T — langkah yang sudah jalan disebut sebelum kunci dilepas", async () => {
  askReason.mockResolvedValue(null);
  await pasang({ active: false, lock: { token: "lk_1" }, kiriman_tertunda: [],
    effects: [{ collection: "langkah", count: 2, samples: ["roll", "surat_jalan"] }] });
  const arg = askReason.mock.calls[0][0];
  expect(arg.message).toMatch(/Langkah yang sudah jalan: roll, surat_jalan/);
  expect(arg.message).not.toMatch(/Tidak ditemukan efek/);
  expect(arg.danger).toBe(true);
});
