/** Pilih roll di POS: milik PT pesanannya disebut sendiri, milik PT lain di kelompoknya, bernama hanya bagi yang boleh. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import RollPicker from "../RollPicker";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("axios", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), interceptors: { request: { use: () => {} }, response: { use: () => {} } }, defaults: { headers: { common: {} } } } }));
const roll = (id, pt, nama) => ({ id, roll_no: id.toUpperCase(), lot: "L1", length_remaining: 50, owner_entity_id: pt, owner_entity_name: nama, is_cross_entity: pt !== "kanda", warehouse_name: "Gudang" });
const DATA = { items: [roll("a", "kanda", "Kanda"), roll("b", "ksc", "Sukacita"), roll("c", "cst", "Cipta"), roll("d", "cst", "Cipta")], total: 72, base_unit: "yard", available_total: 3600,
  milik: { roll: 17, tersedia: 850, nama: "Kanda", jumlah: { kanda: 17, ksc: 30, cst: 25 } } };
let root;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const pasang = async (el) => { root = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => root.render(el)); await act(async () => {}); };
beforeEach(() => mockGet.mockReset().mockResolvedValue({ data: DATA }));
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

test("sales: miliknya 17 roll, sisanya satu kelompok PT lain yang disebut hanya usulan", async () => {
  await pasang(<RollPicker productId="p" entityId="kanda" showOwner={false} />);
  expect(q("roll-picker-available").textContent).toBe("17 roll milik Kanda, tersedia 850 yd. Milik PT lain 55 roll");
  expect(q("roll-grup-kanda").textContent).toBe("Milik Kanda, 17 roll");
  expect(q("roll-grup-ksc").textContent).toBe("Milik PT lain di grup, 55 rollHanya usulan. Admin Sales yang memutuskan cara pemenuhannya.");
  expect(q("roll-grup-cst")).toBeNull();
  await act(async () => q("roll-toggle-b").click());
  expect(q("roll-picker-cross-note")).not.toBeNull();
});

test("yang memutuskan pemenuhan melihat nama tiap PT", async () => {
  await pasang(<RollPicker productId="p" entityId="kanda" showOwner />);
  expect(q("roll-grup-ksc").textContent).toContain("Milik Sukacita, 30 roll");
  expect(q("roll-grup-cst").textContent).toContain("Milik Cipta, 25 roll");
});
