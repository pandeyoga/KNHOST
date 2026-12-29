// useAcuan — daftar acuan yang gagal dimuat disebut dan bisa dicoba lagi, bukan tampil kosong.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import useAcuan from "../useAcuan";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a) } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let akar; let kini;
function Layar({ pt = "/bank" }) { kini = useAcuan({ pemasok: ["/suppliers", "Daftar pemasok"], rekening: [pt, "Daftar rekening", (d) => d.filter((x) => x.aktif)] }); return null; }
const pasang = async (p) => { akar = akar || createRoot(document.createElement("div")); await act(async () => { akar.render(<Layar {...p} />); }); await act(async () => {}); };
beforeEach(() => { akar = null; mockGet.mockReset(); });
afterEach(async () => { await act(async () => { akar?.unmount(); }); });

test("yang gagal disebut namanya, yang berhasil tetap terisi, dan Coba lagi hanya memuat yang gagal", async () => {
  mockGet.mockImplementation((u) => (u === "/api/suppliers" ? Promise.reject(new Error("putus")) : Promise.resolve({ data: [{ id: 1, aktif: true }, { id: 2 }] })));
  await pasang();
  expect(kini.isi).toEqual({ pemasok: [], rekening: [{ id: 1, aktif: true }] }); expect(kini.galat).toBe("Daftar pemasok belum bisa dimuat."); expect(kini.gagal).toEqual(["pemasok"]);
  mockGet.mockReset(); mockGet.mockResolvedValue({ data: { items: [{ id: 9 }] } });
  await act(async () => { await kini.muat(); });
  expect(mockGet.mock.calls.map(([u]) => u)).toEqual(["/api/suppliers"]); expect(kini.isi.pemasok).toEqual([{ id: 9 }]); expect(kini.isi.rekening).toHaveLength(1); expect(kini.galat).toBe("");
});

test("semuanya gagal disebut dalam satu kalimat; alamat kosong tidak dimuat dan bukan kegagalan", async () => {
  mockGet.mockRejectedValue(new Error("putus"));
  await pasang(); expect(kini.galat).toBe("Daftar pemasok dan daftar rekening belum bisa dimuat.");
  mockGet.mockReset(); mockGet.mockResolvedValue({ data: [] });
  await pasang({ pt: "" });
  expect(mockGet.mock.calls.map(([u]) => u)).toEqual(["/api/suppliers"]); expect(kini.galat).toBe("");
});
