/** PINDAH-1 — roll yang tertahan tanpa pindahan: tidak tampil bila tidak ada; dilepas orang yang berwenang dengan alasan; yang di jalan tidak dicentang sendiri. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../../services/apiClient";
import RollTertahan from "../RollTertahan";

jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), defaults: { headers: { common: {} } } } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 20)); }); };
const klik = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(); };
const BARIS = [
  { id: "r1", roll_no: "RL-1", product_name: "Katun", length_remaining: 30, unit: "yard", warehouse_name: "Gudang Woven", sebab: "pindahannya tidak pernah jadi", menahan: true, di_jalan: false },
  { id: "r2", roll_no: "RL-2", product_name: "Katun", length_remaining: 40, unit: "yard", warehouse_name: "Gudang Woven", sebab: "TRF-1 sudah selesai atau batal", menahan: true, di_jalan: true },
];
let akar; let kotak;
const tampil = async (data) => {
  axios.get.mockResolvedValue({ data });
  kotak = document.createElement("div"); document.body.appendChild(kotak); akar = createRoot(kotak);
  await act(async () => { akar.render(<RollTertahan />); }); await tunggu();
};
afterEach(async () => { await act(async () => { akar.unmount(); }); kotak.remove(); jest.clearAllMocks(); });

test("tidak ada roll yang tertahan: layar transfer tidak berubah", async () => {
  await tampil({ items: [], boleh_lepas: true });
  expect(kotak.innerHTML).toBe("");
});

test("dilepas dengan alasan; roll yang tercatat di jalan tidak dicentang sendiri", async () => {
  await tampil({ items: BARIS, boleh_lepas: true });
  expect(q("roll-tertahan").textContent).toContain("2 roll masih ditandai");
  await klik(q("roll-tertahan-buka"));
  const kotakPilih = (id) => q(`roll-tertahan-${id}`).querySelector("input");
  expect([kotakPilih("r1").checked, kotakPilih("r2").checked, kotakPilih("r2").disabled]).toEqual([true, false, false]);
  expect(q("roll-tertahan-lepas").disabled).toBe(true);
  const isian = q("roll-tertahan-alasan");
  await act(async () => { Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(isian, "barangnya masih di rak"); isian.dispatchEvent(new Event("input", { bubbles: true })); });
  axios.post.mockResolvedValue({ data: { dilepas: ["RL-1"] } });
  axios.get.mockResolvedValue({ data: { items: [BARIS[1]], boleh_lepas: true } });
  await klik(q("roll-tertahan-lepas"));
  expect(axios.post).toHaveBeenCalledWith("/api/transfers/roll-tertahan/lepas", { roll_ids: ["r1"], reason: "barangnya masih di rak" });
  expect(q("roll-tertahan").textContent).toContain("1 roll masih ditandai");
});

test("yang tidak berwenang hanya melihat", async () => {
  await tampil({ items: BARIS, boleh_lepas: false });
  await klik(q("roll-tertahan-buka"));
  expect(q("roll-tertahan-lepas")).toBeNull();
  expect(document.body.textContent).toContain("orang yang boleh membatalkan transfer");
});
