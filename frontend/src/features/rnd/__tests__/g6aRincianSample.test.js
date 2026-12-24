// G6-A — rincian sample: catatan internal divisi terbaca di riwayat bila dikirim server; harga dan biaya yang tidak dikirim tidak
// tampil sebagai Rp 0.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SampleDetailPanel from "../SampleDetailPanel";

const mockSample = jest.fn();
jest.mock("../rndApi", () => new Proxy({ __esModule: true }, { get: (o, k) => (k === "__esModule" ? true
  : k === "getSample" ? () => Promise.resolve(mockSample()) : () => Promise.resolve(k === "rndMeta" ? {} : [])) }));
jest.mock("../SampleMasterDataPanel", () => ({ __esModule: true, default: () => null }));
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
