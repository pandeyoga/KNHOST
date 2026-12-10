// I6 (review sisi ERP 10 Des 2026; rencana kesiapan U300 Tugas 3) — Monitor Gerbang menampilkan `gate` dan reader gate V2
// (`protocol: "v2"`, termasuk U300 terdaftar `fixed_reader`). `fixed_reader` protokol lama = pembaca ZONA/area (seed
// `RDR-…-01`, "Pembaca tetap (zona)") → bukan gerbang, tidak tampil (review T3 F1). Handheld/printer tidak.
// Kerangka mount sama dengan `liveRfid.test.js` (axios & liveClient tiruan, KNSelect = <select>).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RfidGateMonitorView, { isGateDevice } from "../RfidGateMonitorView";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../components/SavedViewsMenu", () => () => null);
jest.mock("../../../hooks/useSavedViews", () => () => ({}));
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ok = (data) => Promise.resolve({ data, headers: {} });
const PERANGKAT = [
  { id: "g1", type: "gate", code: "GATE-1", direction: "out", protocol: "legacy", warehouse_name: "Gudang 1" },
  { id: "u300", type: "fixed_reader", code: "U300-LAB", direction: "n/a", protocol: "v2", warehouse_name: "Gudang 1" },
  { id: "zona", type: "fixed_reader", code: "RDR-GD1-01", direction: "n/a", protocol: "legacy", warehouse_name: "Gudang 1" },
  { id: "zona2", type: "fixed_reader", code: "RDR-GD1-02", direction: "n/a", warehouse_name: "Gudang 1" },
  { id: "h1", type: "handheld", code: "C5-1", direction: "n/a", warehouse_name: "Gudang 1" },
  { id: "p1", type: "printer", code: "PRN-1", direction: "n/a", warehouse_name: "Gudang 1" },
];

let mounted = [];
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  mounted.push({ host, root });
  return host;
}

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
});
beforeEach(() => {
  mockGet.mockReset();
  localStorage.clear();
  mockGet.mockImplementation((url) => {
    if (url === "/api/warehouses") return ok([{ id: "wh1", name: "Gudang 1" }]);
    if (url === "/api/rfid/devices") return ok({ devices: PERANGKAT });
    if (url === "/api/rfid/tags") return ok({ tags: [] });
    if (url === "/api/rfid/reads") return ok({ reads: [] });
    if (url.startsWith("/api/rfid/passages")) return ok({ passages: [], next_before: null });
    return ok({});
  });
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
});

describe("Monitor Gerbang — perangkat gate V2 (I6)", () => {
  test("isGateDevice: gate & reader ber-protokol v2 masuk; reader zona (fixed_reader lama), handheld, printer tidak", () => {
    expect(isGateDevice({ type: "gate" })).toBe(true);
    expect(isGateDevice({ type: "gate", protocol: "legacy" })).toBe(true);
    expect(isGateDevice({ type: "fixed_reader", protocol: "v2" })).toBe(true);
    expect(isGateDevice({ type: "fixed_reader", protocol: "legacy" })).toBe(false);
    expect(isGateDevice({ type: "fixed_reader" })).toBe(false);
    expect(isGateDevice({ type: "handheld" })).toBe(false);
    expect(isGateDevice({ type: "printer" })).toBe(false);
    expect(isGateDevice(null)).toBe(false);
  });

  test("pilihan gerbang memuat U300 fixed_reader v2 (arah dari profil), tanpa reader zona/handheld/printer", async () => {
    const host = await mount(<RfidGateMonitorView currentUser={{ role: "admin" }} selectedEntity="ent_ksc" />);
    const sel = host.querySelector('[data-testid="rfid-gate-select"]');
    expect(sel).not.toBeNull();
    const opsi = [...sel.querySelectorAll("option")].filter((o) => o.value);
    expect(opsi.map((o) => o.value)).toEqual(["g1", "u300"]);
    expect(opsi[0].textContent).toContain("KELUAR");
    expect(opsi[1].textContent).toContain("U300-LAB");
    expect(opsi[1].textContent).toContain("ARAH SESUAI PROFIL");
    expect(host.querySelector('[data-testid="rfid-gate-none"]')).toBeNull();
  });
});
