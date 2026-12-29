/** Kotak cari Belum bertag dan Cetak & Verifikasi: disaring server di semua roll, dan kalimat kosongnya bukan "semua sudah bertag". */
import { act } from "react";
import { createRoot } from "react-dom/client";
import { setAccessContext } from "../../../config/roles";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
import RfidTagsView from "../RfidTagsView";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("axios", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), post: jest.fn(() => Promise.resolve({ data: {} })),
  interceptors: { request: { use: () => {} }, response: { use: () => {} } }, defaults: { headers: { common: {} } } } }));
jest.mock("../../../hooks/useLiveList", () => ({ ...jest.requireActual("../../../hooks/useLiveList"), useLive: () => {} }));

// 500 roll pertama yang termuat; RL-900 ada di server saja.
const MUAT = Array.from({ length: 3 }, (_, i) => ({ id: `r${i}`, roll_no: `RL-00${i}`, product_name: "Katun", sku: "KTN", lot: "L1", length_remaining: 10, unit: "yard", status: "available" }));
const JAUH = { ...MUAT[0], id: "r900", roll_no: "RL-900" };
let root;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const ketik = async (id, v) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q(id), v);
    q(id).dispatchEvent(new Event("input", { bubbles: true }));
  });
  await tunggu(400);
};
const pasang = async (el) => { root = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => root.render(el)); await tunggu(20); };
const diminta = (url) => mockGet.mock.calls.filter(([u]) => u.endsWith(url)).map(([, o]) => o?.params?.q);
beforeEach(() => {
  setAccessContext({ role: "admin" });
  mockGet.mockReset().mockImplementation((url, o) => {
    const kata = o?.params?.q;
    const rolls = !kata ? MUAT : JAUH.roll_no.toLowerCase().includes(kata.toLowerCase()) ? [JAUH] : [];
    if (url.endsWith("/untagged-rolls")) return Promise.resolve({ data: { rolls, total: kata ? rolls.length : 1200, truncated: !kata } });
    if (url.endsWith("/print-candidates")) return Promise.resolve({ data: { rolls: [], truncated: false } });
    if (url.endsWith("/rfid/tags")) return Promise.resolve({ data: { tags: [], total: 0 } });
    if (url.endsWith("/summary")) return Promise.resolve({ data: { untagged_rolls: 1200 } });
    return Promise.resolve({ data: url.endsWith("/warehouses") ? [] : {} });
  });
});
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; setAccessContext(null); });

test("Belum bertag: roll di luar yang termuat ditemukan, dan yang tidak ada tidak disebut sudah bertag", async () => {
  await pasang(<RfidTagsView currentUser={{}} selectedEntity="ent_ksc" />);
  await act(async () => q("rfid-tab-untagged").click());
  await tunggu(20);
  await ketik("rfid-untagged-search", "RL-900");
  expect(diminta("/untagged-rolls")).toContain("RL-900");
  expect(q("rfid-untagged-r900")).not.toBeNull();
  await ketik("rfid-untagged-search", "ZZZ");
  expect(document.body.textContent).not.toContain("Semua roll sudah bertag");
  expect(document.body.textContent).toContain("Tidak ada roll yang cocok");
});

test("Cetak & Verifikasi: roll di luar yang termuat ditemukan, pilihannya tetap terhitung sesudah kata carinya diganti", async () => {
  await pasang(<RfidPrintVerifyPanel whId="" selectedEntity="ent_ksc" />);
  await ketik("rfid-print-search", "RL-900");
  expect(diminta("/untagged-rolls")).toContain("RL-900");
  expect(diminta("/print-candidates")).toContain("RL-900");
  await act(async () => q("rfid-print-cand-r900").querySelector("input").click());
  await ketik("rfid-print-search", "ZZZ");
  expect(document.body.textContent).not.toContain("Tidak ada roll tanpa tag di gudang ini");
  expect(q("rfid-print-search")).not.toBeNull();
  expect(q("rfid-print-summary").textContent).toBe("Dipilih 1 roll · 10 yd");
  await ketik("rfid-print-search", "");
  expect(q("rfid-print-cand-r0")).not.toBeNull();
  expect(q("rfid-print-summary").textContent).toBe("Dipilih 1 roll · 10 yd");
});
