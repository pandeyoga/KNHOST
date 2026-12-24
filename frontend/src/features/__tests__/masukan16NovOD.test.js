// Masukan pemilik 16 Nov — form Pesanan Khusus Baru (M10–M13).
// M10 kain dasar hanya tahap kain jadi · M11 satuan ikut kain dasar · M12 target harga opsional · M13 kain & warna tidak dobel.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import CreateSpecialOrderForm from "../sales/CreateSpecialOrderForm";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
jest.mock("../rnd/rndApi", () => ({ listColors: () => Promise.resolve([{ id: "c1", code: "KN-NVY", name: "Navy" }]) }));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, disabled }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      {!options.some((o) => o.value === "") && <option value="" />}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const TEMPLATES = [
  { id: "t_jadi", name: "Rayon Jadi", stage: "finished", base_unit: "yard", gramasi: 120 },
  { id: "t_lama", name: "Katun Lama (tanpa tahap)" },
  { id: "t_grey", name: "Grey Woven Poplin", stage: "grey", base_unit: "meter" },
  { id: "t_benang", name: "Benang Katun 30s", stage: "yarn", base_unit: "kg" },
];
const UNITS = [
  { code: "meter", label: "Meter", dimension: "length" }, { code: "yard", label: "Yard", dimension: "length" },
  { code: "kg", label: "Kilogram", dimension: "weight" }, { code: "pcs", label: "Pcs", dimension: "count" },
  { code: "lusin", label: "Lusin", dimension: "count" },
];

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root;
async function mount() {
  mockGet.mockImplementation((url) => Promise.resolve({ data:
    url.includes("product-templates") ? TEMPLATES
      : url.includes("uom-conversions/catalog") ? { units: UNITS, units_master: [] }
        : url.includes("design-requests/meta") ? { categories: {} } : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<CreateSpecialOrderForm token="t" onCreated={() => {}} onCancel={() => {}} />); });
  for (let i = 0; i < 4; i += 1) await act(async () => {});
}
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; mockGet.mockReset(); });
const pilih = async (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("change", { bubbles: true }));
});
const opsi = (el) => Array.from(el.options).map((o) => o.value).filter(Boolean);

// G6-A — "sumber desain" tidak ditanyakan lagi: kain dasar langsung dipilih; tanpa kain dasar barulah spesifikasi kain tampil.
test("M10 + M11 — kain dasar hanya kain jadi; satuan mengikutinya", async () => {
  await mount();
  expect(q("od-item-source-1")).toBeNull();
  expect(opsi(q("od-item-template-1"))).toEqual(["t_jadi", "t_lama"]);   // greige & benang tidak ditawarkan
  expect(opsi(q("od-item-unit-1")).filter((u) => u !== "kg")).toEqual(["meter", "yard"]);   // tanpa kain dasar: panjang + kg saja
  expect(opsi(q("od-item-unit-1"))).toContain("kg");
  expect(q("od-item-gramasi-1")).not.toBeNull();
  await pilih(q("od-item-template-1"), "t_jadi");
  expect(q("od-item-unit-1").value).toBe("yard");                       // satuan ikut satuan dasar kain
  expect(opsi(q("od-item-unit-1"))).toEqual(["meter", "yard"]);         // dimensi sama (panjang)
  expect(q("od-item-gramasi-1")).toBeNull();                            // spesifikasinya sudah ada di kainnya
});

test("M12 + M13 — target harga opsional; kain dan warna hanya ditanyakan sekali", async () => {
  await mount();
  expect(q("od-item-price-1").value).toBe("");
  expect(q("od-item-price-1").closest("label").textContent).toMatch(/opsional/i);
  for (const id of ["od-template", "od-color", "od-detail-level", "od-title"]) expect(q(id)).toBeNull();
  expect(q("od-item-color-1")).not.toBeNull();   // warna diisi sekali di barangnya
});

// M14/M15 — lini masa vertikal: tahap selesai/berjalan/belum, tanggal & pelaku, dokumen tahap, aksi di tahap berjalan.
describe("M14 — lini masa vertikal Pesanan Khusus", () => {
  const SpecialOrderChainPanel = jest.requireActual("../sales/SpecialOrderChainPanel").default;
  test("tahap berjalan menyebut sejak kapan + dokumen tahapnya; tahap selesai bertanggal", async () => {
    const order = {
      id: "od1", status: "approved", request_types: ["labdip"], detail_level: "reference",
      status_history: [{ status: "pending_approval", timestamp: "2026-11-01T00:00:00Z", user_name: "Ayu" },
        { status: "approved", timestamp: "2026-11-02T00:00:00Z", user_name: "Rina Manajer" }],
      chain: {
        phases: [["draft", "Draf"], ["pending_approval", "Menunggu persetujuan"], ["approved", "Disetujui"],
          ["sampling", "Sampling berjalan"], ["done", "Selesai"]],
        phase: "sampling", phase_parallel: [],
        samples: [{ id: "s1", number: "SMP-1", status: "in_progress", sample_types: ["labdip"], created_at: "2026-11-03T00:00:00Z" }],
      },
    };
    const host = document.createElement("div");
    document.body.appendChild(host);
    const r = createRoot(host);
    await act(async () => { r.render(<SpecialOrderChainPanel order={order} canEdit={false} canRoute={false} />); });
    const ph = (k) => host.querySelector(`[data-testid="od-phase-${k}"]`);
    expect(ph("approved").getAttribute("data-state")).toBe("done");
    expect(ph("approved").textContent).toContain("Rina Manajer");
    expect(ph("sampling").getAttribute("data-state")).toBe("now");
    expect(ph("sampling").textContent).toContain("Berjalan sejak");
    expect(ph("sampling").textContent).toContain("SMP-1");
    expect(ph("done").getAttribute("data-state")).toBe("todo");
    await act(async () => { r.unmount(); });
  });
});
