// G1-D MK-0 (N12-02) — rencana SPK dari rute yang tidak bisa menghitung qty bahan (gramasi/lebar kosong) memberi
// peringatan; Wizard menampilkannya dan TIDAK mengisi qty bahan (bukan 1:1). Jalur: prefill baris PR (rencana rute)
// dan tombol "Isi dari rute utama".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonWizard from "../MakloonWizard";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/ProductSelect", () => (p) => (
  <button type="button" data-testid={p.triggerTestId} onClick={() => p.onSelect({ id: "v_jadi", sku: "JADI-A", name: "Jadi A" })}>
    pilih
  </button>
));
jest.mock("../MakloonStepEditor", () => ({ __esModule: true, default: () => null, effectiveFlow: () => "moves" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const RENCANA = {
  ready: true, qty_ready: false, route: { name: "Benang sampai jadi" },
  explain: ["Rute utama", "Qty bahan tidak bisa dihitung dari rute — lengkapi gramasi & lebar produk di Master Produk, atau isi qty bahan sendiri."],
  warnings: ["Langkah 1 (Tenun (Weaving)): kg → yard butuh gramasi & lebar GREIGE-A — qty bahan TIDAK dihitung (bukan 1:1)."],
  payload: { mode: "process_only", material_product_id: "y_benang", material_name: "Benang A", material_unit: "kg",
             material_qty: null, steps: [{ stage_code: "tenun", output_product_id: "g_greige" }] },
};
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

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.includes("plan-from-route") ? RENCANA : (url.includes("/enums/") ? { values: [] } : []) }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("prefill PR tanpa qty bahan → peringatan tampil, qty bahan kosong", async () => {
  await mount(<MakloonWizard selectedEntity="ent_ksc" prefill={RENCANA}
    prContext={{ pr_id: "pr_1", pr_number: "PR-1", line_no: 1 }} onClose={() => {}} />);
  const warn = q("wizard-route-warn");
  expect(warn).not.toBeNull();
  expect(warn.textContent).toContain("GREIGE-A");
  expect(warn.textContent).toContain("Qty bahan tidak bisa dihitung");
  expect(q("wizard-material-qty").value).toBe("");
});

test("Isi dari rute utama tanpa qty bahan → catatan rute + peringatan terpisah", async () => {
  await mount(<MakloonWizard selectedEntity="ent_ksc" onClose={() => {}} />);
  await act(async () => { q("wizard-route-product").click(); });
  const qty = q("wizard-route-qty");
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(qty, "5000");
    qty.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { q("wizard-route-apply").click(); });
  await flush();
  expect(mockGet.mock.calls.some(([u]) => u.includes("plan-from-route"))).toBe(true);
  expect(q("wizard-route-note").textContent).toContain("Benang sampai jadi");
  expect(q("wizard-route-note").textContent).not.toContain("tidak bisa dihitung");
  expect(q("wizard-route-warn").textContent).toContain("bukan 1:1");
});

// G1-H (X1-01) — jumlah bahan hasil hitungan rute membawa alasannya; jumlah yang diubah orang meminta alasan baru.
test("prefill dengan jumlah bahan → alasan terisi; jumlah diubah → alasan otomatis dikosongkan", async () => {
  const alasan = "Jumlah bahan dihitung otomatis dari rute “Celup”";
  await mount(<MakloonWizard selectedEntity="ent_ksc"
    prefill={{ ready: true, qty_ready: true, payload: { ...RENCANA.payload, material_qty: 109.37, manual_material_reason: alasan } }}
    prContext={{ pr_id: "pr_1", pr_number: "PR-1", line_no: 1 }} onClose={() => {}} />);
  expect(q("wizard-manual-material-reason").value).toBe(alasan);
  const isi = async (id, v) => act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(q(id), v);
    q(id).dispatchEvent(new Event("input", { bubbles: true }));
  });
  await isi("wizard-material-qty", "150");
  expect(q("wizard-manual-material-reason").value).toBe("");
  await isi("wizard-manual-material-reason", "roll utuh");
  await isi("wizard-material-qty", "160");
  expect(q("wizard-manual-material-reason").value).toBe("roll utuh");
});
