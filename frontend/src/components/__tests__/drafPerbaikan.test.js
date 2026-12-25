/** P1-B (S-10) — roll yang sudah ditulis di draf perbaikan bertanda di pemilih roll dan di lembar Genapkan ke roll utuh. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import RollPicker from "../RollPicker";
import RollReconcileSheet from "../RollReconcileSheet";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("axios", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), interceptors: { request: { use: () => {} }, response: { use: () => {} } }, defaults: { headers: { common: {} } } } }));

let root;
const pasang = async (el) => { const div = document.body.appendChild(document.createElement("div")); root = createRoot(div); await act(async () => root.render(el)); await act(async () => {}); };
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const RUSAK = { id: "r1", roll_id: "r1", roll_no: "RL-1", lot: "L1", length: 50, length_remaining: 50, di_perbaikan: { number: "KSC/RPR-00001" } };
const BAIK = { id: "r2", roll_id: "r2", roll_no: "RL-2", lot: "L1", length: 50, length_remaining: 50, di_perbaikan: null };

test("pemilih roll menyebut dokumen perbaikannya, dan rollnya tetap bisa dipilih", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("/rolls/available") ? { items: [RUSAK, BAIK, { ...RUSAK, id: "r3", di_perbaikan: { number: "" } }], total: 3, base_unit: "yard" } : [] }));
  await pasang(<RollPicker productId="p1" entityId="ent_ksc" />);
  expect(q("roll-draf-perbaikan-r1").textContent).toBe("Di draf perbaikan KSC/RPR-00001");
  expect(q("roll-draf-perbaikan-r2")).toBeNull();
  expect(q("roll-draf-perbaikan-r3").textContent).toBe("Di draf perbaikan");
  await act(async () => q("roll-toggle-r1").click());
  expect(q("roll-picker-count").textContent).toBe("1");
});

test("lembar Genapkan ke roll utuh menyebut roll yang di draf perbaikan", async () => {
  const opsi = (rolls) => ({ total_qty: 50, delta: 0, roll_count: 1, snapshot: rolls, roll_lines: [] });
  mockPost.mockResolvedValue({ data: [{ options: { round_up: opsi([RUSAK]), round_down: opsi([BAIK]) } }] });
  await pasang(<RollReconcileSheet open productId="p1" entityId="ent_ksc" targetQty={45} onConfirm={() => {}} onClose={() => {}} />);
  expect(q("reconcile-draf-round_up").textContent).toBe("RL-1: di draf perbaikan KSC/RPR-00001");
  expect(q("reconcile-draf-round_down")).toBeNull();
});
