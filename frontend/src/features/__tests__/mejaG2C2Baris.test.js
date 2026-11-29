// G2-C2 T3 (12-IZ-04, 12-IZ-06) — "boleh putus" dan "boleh pratinjau" per baris dari server.
//  · `can_decide` (server: izin + Aturan Persetujuan per jenis/PT/nilai/jenjang) menentukan dialog putus di tempat;
//    tanpa bidang itu (jawaban lama) tetap `can(perms, CAN_DECIDE[...])`.
//  · `can_preview === false` (server: endpoint baca pratinjaunya menolak pelaku) → panel umum, tanpa panggilan pratinjau.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { roleDeskQueues } from "../desks/roleDeskActions";
import DeskDocPanel from "../desks/DeskDocPanel";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset();
});

const po = (over) => ({ ref_type: "purchase_order", ref_id: "po1", number: "PO-1", title: "Pemasok", value: 1000,
  action: "Putuskan", action_kind: "open", ...over });
const kind = (row) => roleDeskQueues([{ id: "po_acc", rows: [row] }], "me", { purchase_order: ["view", "approve"] })[0].rows[0].action_kind;

test("can_decide dari server menang atas izin modul di layar", () => {
  expect(kind(po({ can_decide: false }))).toBe("open");            // izin ada, tetapi di luar baris jenjang
  expect(kind(po({ can_decide: true }))).toBe("decide_approval");
  expect(kind(po({}))).toBe("decide_approval");                     // jawaban lama: izin modul
  const tanpaIzin = roleDeskQueues([{ id: "po_acc", rows: [po({})] }], "me", { purchase_order: ["view"] })[0].rows[0];
  expect(tanpaIzin.action_kind).toBe("open");
});

test("can_preview false → panel umum tanpa panggilan pratinjau", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { id: "so1", number: "SO-1" } }));
  const row = { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko", value: 1000, can_preview: false };
  await mount(<DeskDocPanel row={row} queue={{ id: "so_acc" }} currentUser={{ permissions: { order: ["view"] } }}
    docType="sales_order" docId="so1" testPrefix="t" />);
  expect(mockGet).not.toHaveBeenCalled();
  expect(document.body.querySelector('[data-testid="t-doc-panel"]')).toBeNull();
});

test("can_preview tidak ditulis → pratinjau dimuat seperti biasa", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { id: "so1", number: "SO-1", items: [] } }));
  const row = { ref_type: "sales_order", ref_id: "so1", number: "SO-1", title: "Toko", value: 1000 };
  await mount(<DeskDocPanel row={row} queue={{ id: "so_acc" }} currentUser={{ permissions: { order: ["view"] } }}
    docType="sales_order" docId="so1" testPrefix="t" />);
  expect(document.body.querySelector('[data-testid="t-doc-panel"]')).not.toBeNull();
});
