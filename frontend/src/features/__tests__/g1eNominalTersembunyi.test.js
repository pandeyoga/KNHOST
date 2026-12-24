// G1-E — nilai yang disembunyikan server tampil "••••" (bukan "Rp 0" atau jumlah sebagian) di kelompok Meja Keuangan, dan
// kotak nilai roll tidak tampil bila server tidak mengirim harga pokoknya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { susunKelompok } from "../finance/FinanceDesk";
import RollGradePanel from "../wms/RollGradePanel";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api", setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MASK = "••••";
const papan = (rows) => ({ waiting_boards: [{ key: "contra_bon_approve", label: "Kontrabon", view: "contra-bons", count: rows.length, rows }] });
const baris = (id, amount) => ({ id, number: `CB-${id}`, amount, days_waiting: 1 });
const kelompok = (rows) => susunKelompok({ contra_bon: ["view", "approve"] }, { desk: { queues: [] }, boards: papan(rows), posting: null })
  .find((g) => (g.rows || []).some((r) => String(r.number || r.title || "").includes("CB-")));

test("nilai kontrabon tersembunyi tetap tersembunyi, juga di jumlahnya", () => {
  const g = kelompok([baris("1", MASK), baris("2", 5000)]);
  expect(g.rows.map((r) => r.value)).toEqual([MASK, 5000]);
  expect(g.total_value).toBe(MASK);
});

test("tanpa nilai tersembunyi jumlahnya tetap angka", () => {
  const g = kelompok([baris("1", 2500), baris("2", 5000)]);
  expect(g.total_value).toBe(7500);
});

async function panel(costs) {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/cost-history") ? costs : { roll_id: "r1", grade: "A", history: [] } }));
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(<RollGradePanel rollId="r1" rollNo="RL-1" currentUser={{ permissions: { wms: ["view"] } }} onClose={() => {}} />); });
  await act(async () => {});
  const ada = Boolean(document.body.querySelector('[data-testid="roll-cost-history"]'));
  await act(async () => root.unmount()); host.remove();
  return ada;
}

test("kotak nilai roll mengikuti izin harga pokok", async () => {
  expect(await panel({ roll_id: "r1", history: [] })).toBe(false);
  expect(await panel({ roll_id: "r1", unit_cost: 10000, history: [] })).toBe(true);
});
