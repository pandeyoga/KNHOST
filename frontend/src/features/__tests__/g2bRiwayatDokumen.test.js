// G2-B — riwayat status di jendela Jejak Dokumen, satu kamus status, dan kesehatan catatan kejadian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RiwayatDokumen from "../documents/trace/RiwayatDokumen";
import ConfigHealthPanel from "../settings/config/ConfigHealthPanel";
import kamusStatus from "../../utils/kamusStatus.json";
import { ranahDokumen, statusLabel, statusTone, TONES } from "../../utils/statusVocab";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } }, API: "/api",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const semua = (id) => [...document.body.querySelectorAll(`[data-testid="${id}"]`)];
let root;
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 6; i += 1) await act(async () => {});
}
async function lepas() {
  if (root) await act(async () => { root.unmount(); });
  root = null;
}
afterEach(async () => { await lepas(); mockGet.mockReset(); document.body.innerHTML = ""; });

const kejadian = (n) => Array.from({ length: n }, (_, i) => ({
  at: `2026-12-${String(i + 1).padStart(2, "0")}T02:00:00+00:00`, event: i ? "status" : "dibuat", event_label: "Dibuat",
  label_dari: i ? `Tahap ${i}` : "", label_ke: `Tahap ${i + 1}`, status_ke: `s${i}`, actor_name: "Rina", note: i === 1 ? "Sudah ditelepon" : "",
}));

test("riwayat: terbaru di atas, dari → ke, pelaku, catatan, pemegang dan target", async () => {
  mockGet.mockResolvedValue({ data: { selesai: false, kejadian: kejadian(3),
    pemegang: { pemilik: "orang", pic_name: "Budi", due_at: "2026-12-30" } } });
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(mockGet).toHaveBeenCalledWith("/api/documents/kejadian/sales_order/so_1");
  const b = semua("riwayat-baris").map((x) => x.textContent);
  expect(b[0]).toContain("Tahap 2 → Tahap 3");
  expect(b[1]).toContain("Sudah ditelepon");
  expect(b[2]).toContain("Dibuat · Tahap 1");
  expect(b[0]).toContain("Rina");
  expect(q("riwayat-pemegang").textContent).toMatch(/Dipegang Budi · target .*2026/);
});

test("riwayat: tugas gudang menyebut gudangnya; dokumen selesai tidak menyebut pemegang", async () => {
  const pemegang = { pemilik: "gudang", warehouse_name: "Gudang Woven" };
  mockGet.mockResolvedValue({ data: { selesai: false, kejadian: kejadian(1), pemegang } });
  await pasang(<RiwayatDokumen docType="picking_task" docId="wms_1" />);
  expect(q("riwayat-pemegang").textContent).toBe("Dipegang Gudang Woven");
  await lepas();
  mockGet.mockResolvedValue({ data: { selesai: true, kejadian: kejadian(1), pemegang } });
  await pasang(<RiwayatDokumen docType="picking_task" docId="wms_1" />);
  expect(q("riwayat-pemegang")).toBeNull();
});

test("riwayat panjang diringkas, dibuka dengan satu tombol; tanpa riwayat bagian ini tidak tampil", async () => {
  mockGet.mockResolvedValue({ data: { kejadian: kejadian(9), pemegang: {} } });
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(semua("riwayat-baris")).toHaveLength(6);
  await act(async () => { q("riwayat-semua").click(); });
  expect(semua("riwayat-baris")).toHaveLength(9);
  await lepas();
  mockGet.mockResolvedValue({ data: { kejadian: [] } });
  await pasang(<RiwayatDokumen docType="vendor_bill" docId="v" />);
  expect(q("riwayat-dokumen")).toBeNull();
});

test("dokumen lama yang riwayatnya terputus menyebut status sekarang apa adanya", async () => {
  mockGet.mockResolvedValue({ data: { terputus: true, status_label: "Sudah diambil", kejadian: kejadian(1), pemegang: {} } });
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(q("riwayat-terputus").textContent).toContain("Sekarang Sudah diambil");
});

test("dokumen lama tanpa riwayat: tanggal dibuat tanpa status, lalu status sekarang yang tidak tercatat jalannya", async () => {
  mockGet.mockResolvedValue({ data: { terputus: true, status_label: "Selesai", pemegang: {},
    kejadian: [{ ...kejadian(1)[0], label_ke: "", status_ke: "", lubang: false }] } });
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(q("riwayat-terputus").textContent).toBe("Sekarang Selesai. Perjalanannya sampai ke status itu tidak tercatat.");
  expect(semua("riwayat-baris")).toHaveLength(1);
  expect(q("riwayat-baris").textContent).toMatch(/^Dibuat/);
  expect(q("riwayat-baris").textContent).not.toContain("Selesai");
});

test("lubang di tengah linimasa bertanda pada kejadian sesudahnya saja", async () => {
  const [a, b, c] = kejadian(3);
  mockGet.mockResolvedValue({ data: { kejadian: [a, { ...b, lubang: true }, c], pemegang: {} } });
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(semua("riwayat-lubang")).toHaveLength(1);
  expect(semua("riwayat-baris")[1].textContent).toContain("Ada perpindahan sebelum ini yang tidak tercatat.");
});

test("riwayat gagal dimuat: pesannya tampil", async () => {
  mockGet.mockRejectedValue(new Error("putus"));
  await pasang(<RiwayatDokumen docType="sales_order" docId="so_1" />);
  expect(q("riwayat-error")).not.toBeNull();
});

test("satu kamus: tiap jenis punya ranah berlabel, tiap status bernada baku dan tidak pernah kode mentah", () => {
  for (const [jenis, m] of Object.entries(kamusStatus.jenis)) {
    expect(ranahDokumen(jenis)).toBe(m.ranah);
    for (const [kode, label] of Object.entries(kamusStatus.ranah[m.ranah])) {
      expect(statusLabel(kode, m.ranah)).toBe(label);
      expect(TONES).toContain(statusTone(kode, m.ranah));
      expect(label).not.toMatch(/_/);
    }
  }
  expect(statusLabel("submitted", "cycle_count")).toBe("Diajukan");
});

test("kesehatan: catatan kejadian yang tertunda terlihat; tanpa kegagalan tidak ada pesan", async () => {
  const isi = { rows: [], summary: {}, broken: [], total: 1, scheduled_applied: {} };
  mockGet.mockResolvedValue({ data: { ...isi, kejadian: { gagal: 2, tertunda: 2, contoh: ["Pesanan SO-1"] } } });
  await pasang(<ConfigHealthPanel onOpenSetting={() => {}} />);
  expect(q("cfg-health-kejadian").textContent).toContain("2 riwayat dokumen belum tercatat");
  expect(q("cfg-health-kejadian").textContent).toContain("SO-1");
  await lepas();
  mockGet.mockResolvedValue({ data: { ...isi, kejadian: { gagal: 0, tertunda: 0, dibuang: 3, contoh: [] } } });
  await pasang(<ConfigHealthPanel onOpenSetting={() => {}} />);
  expect(q("cfg-health-kejadian").textContent.trim()).toBe("3 riwayat dokumen tidak bisa disusulkan; linimasa dokumennya diberi tanda.");
  await lepas();
  mockGet.mockResolvedValue({ data: { ...isi, kejadian: { gagal: 0, tertunda: 0, contoh: [] } } });
  await pasang(<ConfigHealthPanel onOpenSetting={() => {}} />);
  expect(q("cfg-health-kejadian")).toBeNull();
});
