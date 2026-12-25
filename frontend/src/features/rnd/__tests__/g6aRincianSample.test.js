// G6-A — rincian sample: catatan internal divisi terbaca di riwayat bila dikirim server; harga dan biaya yang tidak dikirim tidak
// tampil sebagai Rp 0.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { API } from "../../../services/apiClient";
import SampleDetailPanel from "../SampleDetailPanel";
import { suppliersOf } from "../sampleViewUtils";

const mockSample = jest.fn();
jest.mock("../rndApi", () => new Proxy({ __esModule: true }, { get: (o, k) => (k === "__esModule" ? true
  : k === "getSample" ? () => Promise.resolve(mockSample()) : () => Promise.resolve(k === "rndMeta" ? {} : [])) }));
jest.mock("../SampleMasterDataPanel", () => ({ __esModule: true, default: () => null }));
const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a) } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const DASAR = { id: "s1", number: "KSC/SMP-1", title: "Biru", status: "decided", sample_types: ["labdip"], unit: "yard", qty_requested: 2,
  participants: [{ supplier_id: "p1", supplier_name: "Pemasok A", rounds: 1 }],
  rounds: [{ id: "r1", round_no: 1, supplier_id: "p1", supplier_name: "Pemasok A", type_code: "labdip", status: "assessed", result: "acc", score: 90 }] };
const riwayat = (catatan) => [{ event: "perkiraan", label: "Perkiraan selesai", actor: "MD", at: "2027-01-05T03:00:00+00:00",
  note: "9 Januari 2027 — Bahan sample belum siap", ...catatan }];
const teks = (id) => document.body.querySelector(`[data-testid="${id}"]`)?.textContent.replace(/\s+/g, " ").trim();
let root;
async function pasang(sample) {
  mockSample.mockReturnValue(sample);
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => { root.render(<SampleDetailPanel sampleId="s1" currentUser={{ permissions: { rnd: ["view"] } }} />); });
  await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
}
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });

test("penilai: catatan internal, harga kesepakatan, dan biaya sample terbaca", async () => {
  await pasang({ ...DASAR, cost_total: 25000, decision: { supplier_id: "p1", supplier_name: "Pemasok A", price: 9137 },
    timeline: riwayat({ catatan_internal: "minta naik harga" }) });
  expect(teks("sample-timeline")).toContain("Bahan sample belum siap · minta naik harga");
  expect(teks("sample-decision-box")).toContain("Harga kesepakatan");
  expect(teks("sample-detail-cost")).toContain("25.000");
});

test("pembaca di luar divisi: hanya sebab umumnya; baris harga dan biaya tidak ada", async () => {
  await pasang({ ...DASAR, decision: { supplier_id: "p1", supplier_name: "Pemasok A", score: 90 }, timeline: riwayat() });
  expect(teks("sample-timeline")).toContain("Bahan sample belum siap");
  expect(teks("sample-decision-box")).toContain("Pemasok A, nilai 90");
  expect(document.body.textContent).not.toMatch(/Harga kesepakatan|Biaya sample|Rp\s?0|undefined/);
});

// ─── Pemasok disamarkan (bentuk jawaban server untuk pembaca yang tidak boleh melihat namanya) ───
const RONDE = (id, huruf, no, hasil) => ({ id, round_no: no, supplier_id: `mitra-${huruf}`, supplier_name: `Pemasok ${huruf.toUpperCase()}`,
  type_code: "labdip", status: hasil ? "assessed" : "open", result: hasil });
const DUA = { ...DASAR, status: "in_progress",
  participants: [{ supplier_id: "mitra-a", supplier_name: "Pemasok A" }, { supplier_id: "mitra-b", supplier_name: "Pemasok B" }],
  rounds: [RONDE("r1", "a", 1, "revisi"), RONDE("r2", "b", 1, "tolak"), RONDE("r3", "a", 2, "")] };
const banyak = (id) => document.body.querySelectorAll(`[data-testid^="${id}"]`).length;

test("dua pemasok yang disamarkan: tiap ronde tampil sekali, di bawah pemasoknya", async () => {
  await pasang(DUA);
  const blok = (h) => document.body.querySelector(`[data-testid="sample-participant-mitra-${h}"]`).textContent;
  expect(blok("a")).toContain("Pemasok A");
  expect((blok("a").match(/Ronde \d/g) || []).sort()).toEqual(["Ronde 1", "Ronde 2"]);
  expect(blok("b").match(/Ronde \d/g)).toEqual(["Ronde 1"]);
  expect(banyak("sample-participant-")).toBe(2);
});

test("surat perintah kerja dicetak untuk pemasok yang tombolnya ditekan", async () => {
  mockGet.mockResolvedValue({ data: new Blob([]) });
  Object.assign(URL, { createObjectURL: () => "blob:surat", revokeObjectURL: () => {} });
  window.open = jest.fn();
  await pasang(DUA);
  const tombol = document.body.querySelector('[data-testid="sample-wo-print-mitra-b"]');
  expect(tombol.textContent).toContain("Cetak untuk Pemasok B");
  await act(async () => { tombol.click(); });
  const cetak = mockGet.mock.calls.find(([url]) => url.startsWith(`${API}/pdf/render/`));
  expect(cetak[1].params.supplier_id).toBe("mitra-b");
});

test("pemasok yang disamarkan tidak ditawarkan sebagai saringan: hurufnya hanya berlaku di sample itu", () => {
  const asli = { participants: [{ supplier_id: "sup-1", supplier_name: "Tenunan Jaya" }] };
  expect(suppliersOf([DUA, asli])).toEqual([["sup-1", "Tenunan Jaya"]]);
});

test("uji ulang: keputusan PIC tanpa alasan tetap kalimat utuh", async () => {
  const sample = (pic) => ({ ...DASAR, purpose: "revalidation", decision: { result: "fail", result_label: "Gagal" },
    revalidation: { supplier_id: "mitra-a", supplier_name: "Pemasok A", cycle_no: 1, reason: "Keluhan pelanggan" },
    pic_decision: { action: "retest", action_label: "Uji ulang", by: "Rina", retest_number: "KSC/SMP-9", ...pic } });
  await pasang(sample({}));
  expect(teks("reval-box-pic")).toBe("Keputusan PIC: Uji ulang oleh Rina. Uji berikutnya KSC/SMP-9. Hasilnya tetap gagal.");
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(sample({ reason: "bahan sudah diganti" }));
  expect(teks("reval-box-pic")).toContain("oleh Rina, bahan sudah diganti. Uji berikutnya");
});
