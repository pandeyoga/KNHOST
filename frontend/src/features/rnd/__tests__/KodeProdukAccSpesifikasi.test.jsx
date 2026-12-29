// KODE (22 Des, Task 3, R-12) — layar ACC spesifikasi R&D: isian Kode SKU mengikuti `kode_sku` dari server.
// Induk berkode baru → kode otomatis, TANPA isian (dulu label "Kode SKU (kosong = otomatis)" yang salah); induk format
// lama → SKU wajib diketik (min. 3 huruf, dikatakan di label); tanpa induk → arahan memilih induk, tombol ACC mati.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SampleMasterDataPanel from "../SampleMasterDataPanel";
import DecideModal from "../DecideModal";

const mockApprove = jest.fn();
jest.mock("../rndApi", () => ({
  __esModule: true,
  approveSpec: (...a) => mockApprove(...a),
  releaseProduct: jest.fn(),
  sampleRequiredTests: () => Promise.resolve({ missing: [] }),
  specRequiredTests: () => Promise.resolve({ missing: [] }),
}));
jest.mock("../../../components/ProductColorChip", () => () => null);
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value ?? ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
    {(p.options || []).map((o) => <option key={String(o.value)} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockAmbil(...a), post: jest.fn() } }));
const mockAmbil = (url) => Promise.resolve({ data: url === "/api/uom-conversions/catalog"
  ? { units: [["yard", "Yard (yd)"], ["kg", "Kilogram (kg)"], ["cone", "Cone (benang)"], ["dozen", "Lusin (12 pcs)"]].map(([code, label]) => ({ code, label })) }
  : url === "/api/enums" ? { enums: { tariff_basis: { values: [{ value: "yard" }, { value: "kg" }, { value: "cone" }, { value: "lumpsum" }] } } } : {} });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const KODE = "KF-WV26000001-L-ABC";
const OTOMATIS = { mode: "otomatis", induk_id: "ptpl_baru", induk_nama: "Rayon Twill", induk_kode: KODE, sku: "" };
const WAJIB = { mode: "wajib", induk_id: "ptpl_lama", induk_nama: "Induk Lama", induk_kode: "KNWVN0012", sku: "" };
const TANPA = { mode: "tanpa_induk", induk_id: "", induk_nama: "", induk_kode: "", sku: "" };
const sampel = (kodeSku) => ({ id: "smp1", number: "KSC/SMP-1", title: "Kain uji",
  decision: { supplier_id: "sup1", supplier_name: "PT Uji", price: 1000 },
  master_data: { spec: { id: "spec1", number: "KSC/SPEC-1", status: "review", title: "Kain uji", sku_hint: "RND-LAMA", template_id: kodeSku.induk_id },
    template: kodeSku.induk_id ? { id: kodeSku.induk_id, name: kodeSku.induk_nama, sku_prefix: kodeSku.induk_kode } : null,
    kode_sku: kodeSku, product: null } });

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => {}); };
const ketik = async (id, value) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
let akar = [];
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const onAct = (fn) => fn();
beforeEach(() => { mockApprove.mockImplementation(() => Promise.resolve({})); });
afterEach(async () => {
  for (const r of akar) await act(async () => { r.unmount(); });
  akar = [];
  document.body.innerHTML = "";
  mockApprove.mockReset();
});

async function bukaAcc(kodeSku) {
  await pasang(<SampleMasterDataPanel sample={sampel(kodeSku)} canApprove busy={false} onAct={onAct} />);
  await act(async () => { q("sample-master-acc-spec-button").click(); });
}

test("panel Master data — induk berkode baru: tanpa isian SKU, kode otomatis dari induk, ACC mengirim sku kosong", async () => {
  await bukaAcc(OTOMATIS);
  expect(q("sample-master-sku-input")).toBeNull();
  expect(document.body.textContent).not.toContain("kosong = otomatis");
  expect(q("sample-master-kode-sku-otomatis").textContent).toContain(`${KODE}-001`);
  expect(q("sample-master-acc-spec-confirm").disabled).toBe(false);
  await act(async () => { q("sample-master-acc-spec-confirm").click(); });
  await tunggu();
  expect(mockApprove).toHaveBeenCalledWith("spec1", expect.objectContaining({ sku: "" }));   // isian lama (RND-LAMA) tidak dikirim
});

test("panel Master data — induk format lama: SKU wajib (dikatakan), tombol mati sampai diisi", async () => {
  await bukaAcc(WAJIB);
  expect(q("sample-master-kode-sku-wajib").textContent).toContain("wajib");
  expect(q("sample-master-kode-sku-wajib").textContent).toContain("format lama");
  await ketik("sample-master-sku-input", "");
  expect(q("sample-master-acc-spec-confirm").disabled).toBe(true);
  await ketik("sample-master-sku-input", "knwvn0012-navy");
  expect(q("sample-master-acc-spec-confirm").disabled).toBe(false);
  await act(async () => { q("sample-master-acc-spec-confirm").click(); });
  await tunggu();
  expect(mockApprove).toHaveBeenCalledWith("spec1", expect.objectContaining({ sku: "KNWVN0012-NAVY" }));
});

test("panel Master data — tanpa induk: arahan memilih induk, ACC tidak bisa ditekan", async () => {
  await bukaAcc(TANPA);
  expect(q("sample-master-tanpa-induk")).not.toBeNull();
  expect(q("sample-master-kode-sku-tanpa-induk").textContent).toContain("induk artikel");
  expect(q("sample-master-sku-input")).toBeNull();
  expect(q("sample-master-acc-spec-confirm").disabled).toBe(true);
});

test("keputusan pemenang + ACC spesifikasi — induk berkode baru: tanpa isian SKU produk", async () => {
  const s = { ...sampel(OTOMATIS), decision: {}, spec: { id: "spec1", number: "KSC/SPEC-1", status: "review", title: "Kain uji", sku_hint: "RND-LAMA", template_id: "ptpl_baru" },
    rounds: [{ supplier_id: "sup1", result: "acc", score: 90 }], participants: [{ supplier_id: "sup1", supplier_name: "PT Uji" }] };
  const onConfirm = jest.fn();
  await pasang(<DecideModal sample={s} reasons={[{ value: "harga", label: "Harga" }]} onClose={() => {}} onConfirm={onConfirm} busy={false} />);
  expect(q("decide-product-sku")).toBeNull();
  expect(q("decide-kode-sku-otomatis")).not.toBeNull();
  expect(q("decide-impact").textContent).toContain("kode otomatis dari induk");
});

test("keputusan pemenang + ACC spesifikasi — induk format lama: SKU produk wajib (disebut di 'Lengkapi')", async () => {
  const s = { ...sampel(WAJIB), decision: {}, spec: { id: "spec1", number: "KSC/SPEC-1", status: "review", title: "Kain uji", sku_hint: "", template_id: "ptpl_lama" },
    rounds: [{ supplier_id: "sup1", result: "acc", score: 90 }], participants: [{ supplier_id: "sup1", supplier_name: "PT Uji" }] };
  await pasang(<DecideModal sample={s} reasons={[{ value: "harga", label: "Harga" }]} onClose={() => {}} onConfirm={() => {}} busy={false} />);
  expect(q("decide-kode-sku-wajib").textContent).toContain("format lama");
  expect(q("decide-impact").textContent).toContain("isi kode barang");
  expect(q("decide-missing").textContent).toContain("kode barang");
  await ketik("decide-product-sku", "knwvn0012-navy");
  expect(q("decide-impact").textContent).toContain("KNWVN0012-NAVY");
  expect(q("decide-missing").textContent).not.toContain("kode barang");
});

test("satuan harga pemasok dari master satuan, sebatas yang diterima kontrak; satuan barangnya sendiri selalu ada", async () => {
  const s = { ...sampel(OTOMATIS), decision: {}, unit: "panel", rounds: [{ supplier_id: "sup1", result: "acc", score: 90 }], participants: [{ supplier_id: "sup1", supplier_name: "PT Uji" }] };
  await pasang(<DecideModal sample={s} reasons={[{ value: "harga", label: "Harga" }]} onClose={() => {}} onConfirm={() => {}} busy={false} />);
  expect([...q("decide-supplier-uom").options].map((o) => o.value).join(" ")).toBe("yard kg cone panel");      // lusin tidak bisa menjadi dasar harga kontrak
  expect(q("decide-supplier-uom").value).toBe("panel");
});
