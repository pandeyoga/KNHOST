// G2-E (MK-3) — ringkasan Wizard Order Makloon memeriksa rantai artikel (kain dasar, rute terdaftar, data belum lengkap)
// lewat POST /makloon-orders/chain-check. Mode PT "block" + temuan: isian alasan muncul, simpan mati sampai alasan diisi;
// tanpa izin "Menyimpang dari rute artikel" simpan tetap mati dengan keterangan. Mode "off": hanya data belum lengkap.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonWizard from "../MakloonWizard";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/ProductSelect", () => () => null);
jest.mock("../MakloonStepEditor", () => ({ __esModule: true, default: () => null, effectiveFlow: () => "moves" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PREFILL = {
  payload: {
    mode: "process_only", material_product_id: "g_polos", material_name: "Greige Polos", material_unit: "yard",
    material_qty: 100, from_warehouse_id: "wh1", route_id: "rte_1",
    steps: [{ stage_code: "pfd", process_type: "pre_treatment", makloon_id: "mkP", output_product_id: "pfd_lurik",
              output_name: "PFD Lurik", output_unit: "yard" },
            { stage_code: "celup", process_type: "celup", makloon_id: "mkC", output_product_id: "jadi_a",
              output_name: "Jadi Lurik Merah", output_unit: "yard" }],
  },
};
const TEMUAN = { kind: "bukan_keluarga", seq: 1, product_id: "g_polos",
                 message: "Langkah 1: bahan masuk GP · Greige Polos bukan kain dasar atau kain dasar pengganti terdaftar Jadi Lurik Merah." };
const DATA = { kind: "tanpa_rute", seq: 0, product_id: "jadi_a", message: "Jadi Lurik Merah belum punya rute di PT ini." };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
async function keRingkasan() {
  await act(async () => { q("wizard-next").click(); });
  await act(async () => { q("wizard-next").click(); });
  await flush();
}
function rantai(data) {
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.includes("chain-check") ? data : {} }));
}

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.includes("/warehouses") ? [{ id: "wh1", name: "Gudang", code: "G1" }]
      : (url.includes("/enums/") ? { values: [] } : []) }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("block + temuan tanpa izin → alasan diminta, simpan mati dengan keterangan izin", async () => {
  rantai({ mode: "block", findings: [TEMUAN], info: [], route: null, artikel: "Jadi Lurik Merah",
           needs_reason: true, needs_permission: true, can_deviate: false });
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={PREFILL} onClose={() => {}} />);
  await keRingkasan();
  const call = mockPost.mock.calls.find(([u]) => u.includes("chain-check"));
  expect(call).toBeTruthy();
  expect(call[1].route_id).toBe("rte_1");
  expect(call[1].steps.map((s) => s.input_product_id)).toEqual(["g_polos", "pfd_lurik"]);
  expect(q("wizard-chain-check").textContent).toContain("menyimpang dari rantai artikel");
  expect(q("wizard-chain-finding-0").textContent).toContain("Greige Polos");
  expect(q("wizard-chain-reason")).not.toBeNull();
  expect(q("wizard-chain-no-permission")).not.toBeNull();
  expect(q("wizard-save").disabled).toBe(true);
});

test("block + temuan dengan izin → simpan menyala sesudah alasan diisi", async () => {
  rantai({ mode: "block", findings: [TEMUAN], info: [], route: null, artikel: "Jadi Lurik Merah",
           needs_reason: true, needs_permission: false, can_deviate: true });
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={PREFILL} onClose={() => {}} />);
  await keRingkasan();
  expect(q("wizard-save").disabled).toBe(true);
  const input = q("wizard-chain-reason");
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(input, "greige lurik habis");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(q("wizard-chain-no-permission")).toBeNull();
  expect(q("wizard-save").disabled).toBe(false);
});

test("mode off → hanya data belum lengkap sebagai catatan; simpan tidak terhalang", async () => {
  rantai({ mode: "off", findings: [TEMUAN, DATA], info: [], route: null, artikel: "Jadi Lurik Merah",
           needs_reason: false, needs_permission: false, can_deviate: false });
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={PREFILL} onClose={() => {}} />);
  await keRingkasan();
  const box = q("wizard-chain-check");
  expect(box.textContent).toContain("belum diperiksa di PT ini");
  expect(box.textContent).toContain("belum punya rute");
  expect(box.textContent).not.toContain("Greige Polos");
  expect(q("wizard-chain-reason")).toBeNull();
  expect(q("wizard-save").disabled).toBe(false);
});

test("sesuai rute → catatan rute, tanpa kotak peringatan", async () => {
  rantai({ mode: "block", findings: [], info: [], route: { id: "rte_1", name: "Celup Lurik", is_primary: true },
           artikel: "Jadi Lurik Merah", needs_reason: false, needs_permission: false, can_deviate: false });
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={PREFILL} onClose={() => {}} />);
  await keRingkasan();
  expect(q("wizard-chain-check")).toBeNull();
  expect(q("wizard-chain-ok").textContent).toContain("Celup Lurik");
  expect(q("wizard-save").disabled).toBe(false);
});

test("P1-E (M-2) — semua isian yang diminta server tampil sekaligus di ringkasan; simpan hidup sesudah semuanya terisi", async () => {
  rantai({ mode: "warn", findings: [], info: [], route: null, needs_reason: false, needs_permission: false, can_deviate: true,
           syarat: [{ kunci: "manual_material_reason", pesan: "Barang ini belum punya resep." }, { kunci: "route_reason", pesan: "Tulis alasan memilih jalur makloon." }] });
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={PREFILL} onClose={() => {}} />);
  await keRingkasan();
  expect(q("wizard-save").disabled).toBe(true);
  const isi = async (id, v) => { await act(async () => {
    const el = q(id);
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  }); };
  await isi("wizard-syarat-manual_material_reason", "pengalaman mitra");
  expect(q("wizard-save").disabled).toBe(true);
  await isi("wizard-syarat-route_reason", "pemasok kosong");
  expect(q("wizard-save").disabled).toBe(false);
});
