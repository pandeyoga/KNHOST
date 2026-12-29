// Biaya masuk: roll satu PO yang gagal dimuat menghentikan pembagian. Dulu PO itu dilewati diam-diam, jadi biayanya jatuh ke PO yang lain.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LandedCostCreateModal from "../LandedCostCreateModal";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const POS = [{ id: "a", po_number: "PO-A", supplier_name: "Satu" }, { id: "b", po_number: "PO-B", supplier_name: "Dua" }];
const roll = (id) => ({ rolls: [{ roll_id: `r-${id}`, roll_no: `R-${id}`, base_value: 100, length: 10 }], po_number: `PO-${id}` });
let akar;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const pasang = async (p) => { akar = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => { akar.render(<LandedCostCreateModal open pos={POS} onClose={() => {}} {...p} />); }); };
const klik = async (el) => { await act(async () => { el.click(); }); await act(async () => {}); };
beforeEach(() => { mockGet.mockReset(); mockPost.mockReset(); });
afterEach(async () => { await act(async () => { akar.unmount(); }); document.body.innerHTML = ""; });

test("satu PO gagal: disebut, tidak dibagi, dan tidak ditulis 'belum diterima'; Coba lagi memulihkannya", async () => {
  let putus = true;
  mockGet.mockImplementation((u) => (u.includes("expense-vendors") ? Promise.resolve({ data: [] }) : u.includes("/b/") && putus ? Promise.reject(new Error("putus")) : Promise.resolve({ data: roll(u.includes("/b/") ? "b" : "a") })));
  await pasang();
  await klik(q("lc-po-option-a").querySelector("input")); expect(q("lc-alloc-preview").textContent).toContain("1 roll");
  await klik(q("lc-po-option-b").querySelector("input"));
  expect(q("lc-roll-galat")).toBeTruthy(); expect(q("lc-alloc-preview")).toBeNull(); expect(document.body.textContent).not.toContain("belum diterima");
  putus = false;
  await klik([...q("lc-roll-galat").querySelectorAll("button")].find((b) => /coba lagi/i.test(b.textContent)));
  expect(q("lc-roll-galat")).toBeNull(); expect(q("lc-alloc-preview").textContent).toContain("2 roll");
});

test("daftar PO yang gagal dimuat tidak ditulis 'Belum ada PO'", async () => {
  mockGet.mockResolvedValue({ data: [] });
  await pasang({ pos: null, galatPo: "Daftar PO tidak bisa dimuat." });
  expect(q("lc-po-galat").textContent).toContain("Daftar PO tidak bisa dimuat."); expect(document.body.textContent).not.toContain("Belum ada PO");
});
