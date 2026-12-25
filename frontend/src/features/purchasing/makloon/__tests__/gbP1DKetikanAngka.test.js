// P1-D (S-4b) — angka yang diketik orang sampai ke server dengan arti yang sama dengan tulisannya. Dulu layar-layar ini
// membaca ketikan dengan `parseFloat`: "60,5" menjadi 60 dan "1.400,5" menjadi 1,4, tanpa peringatan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonStepEditor from "../MakloonStepEditor";
import MkoForwardModal from "../MkoForwardModal";
import MkoInvoiceMatchModal from "../MkoInvoiceMatchModal";
import MkoProgressModal from "../MkoProgressModal";
import MdqCutBox from "../../../inspections/MdqCutBox";
import { kelompokkan } from "../../../inventory/bs/BsJualModal";
import ContractToleranceInline from "../../contracts/ContractToleranceInline";
import SupplierItemFormModal from "../../supplier-items/SupplierItemFormModal";

const mockKirim = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: () => Promise.resolve({ data: {} }), post: (...a) => mockKirim(...a), patch: (...a) => mockKirim(...a), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
async function ketik(id, nilai) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function tekan(id) { await act(async () => { q(id).click(); }); await tunggu(); }
let roots = [];
async function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await tunggu();
}
const badan = () => mockKirim.mock.calls[mockKirim.mock.calls.length - 1][1];
beforeEach(() => { mockKirim.mockReset(); mockKirim.mockImplementation(() => Promise.resolve({ data: {} })); });
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; });

test("teruskan kain ke mitra berikutnya: jumlah dan panjang roll berkoma terkirim utuh", async () => {
  await pasang(<MkoForwardModal mkoId="m1" step={{ seq: 1, output_unit: "yard" }} next={{ seq: 2 }} onClose={() => {}} onDone={() => {}} />);
  await ketik("mko-forward-qty", "1.400,5");
  await tekan("mko-forward-add-roll");
  await ketik("mko-forward-len-0", "1.400,5");
  await tekan("mko-forward-confirm");
  expect(badan()).toMatchObject({ actual_output_qty: 1400.5, rolls: [{ length: 1400.5 }] });
});

test("cocokkan faktur mitra: nilai jasa dan PPN dibaca sebagai rupiah", async () => {
  await pasang(<MkoInvoiceMatchModal mkoId="m1" bill={{ id: "b1", step_seq: 1, net_amount: 1250000.5 }} onClose={() => {}} onDone={() => {}} />);
  await ketik("mko-invoice-no", "INV-1");
  await ketik("mko-invoice-net", "1.250.000,50");
  await ketik("mko-invoice-ppn", "137.500");
  await tekan("mko-invoice-confirm");
  expect(badan()).toMatchObject({ net_amount: 1250000.5, ppn_amount: 137500 });
});

test("catat progres: jumlah yang sudah selesai bertitik ribuan", async () => {
  await pasang(<MkoProgressModal row={{ mko_id: "m1", seq: 1, output_unit: "yard" }} onClose={() => {}} onDone={() => {}} />);
  await ketik("mko-progress-pct", "60,5");
  await ketik("mko-progress-qty", "1.200");
  await tekan("mko-progress-save");
  expect(badan()).toMatchObject({ progress_pct: 60.5, qty_done: 1200 });
});

test("langkah makloon: bahan masuk dan susut berkoma dipakai untuk perkiraan", async () => {
  jest.useFakeTimers();
  try {
    const step = { output_product_id: "p2", input_qty: "", waste_pct: "", makloon_id: "x", process_type: "celup" };
    function Bungkus() { const [s, set] = React.useState(step); return <MakloonStepEditor index={0} step={s} onChange={set} inputProduct={{ id: "p1", name: "Benang", base_unit: "kg" }} basisOptions={[]} onRemove={() => {}} />; }
    await pasang(<Bungkus />);
    await ketik("wizard-input-qty-1", "1.400,5");
    await ketik("wizard-waste-1", "2,5");
    await act(async () => { jest.advanceTimersByTime(600); });
    await tunggu();
    expect(badan()).toMatchObject({ input_qty: 1400.5, waste_pct: 2.5 });
  } finally { jest.useRealTimers(); }
});

test("potong contoh Mutu dan toleransi kontrak: berat dan persen berkoma", async () => {
  await pasang(<MdqCutBox doc={{ id: "d" }} line={{ id: "l", roll_id: "r", unit: "kg" }} />);
  await ketik("mdq-cut-yard", "1.000,5");
  await ketik("mdq-cut-kg", "1.250,75");
  await tekan("mdq-cut-submit");
  expect(badan()).toEqual({ cut_yard: 1000.5, weight_kg: 1250.75 });
  await pasang(<ContractToleranceInline contract={{ id: "c", tolerance_pct: 1.5 }} canEdit onSaved={() => {}} />);
  await tekan("contract-tol-edit-c");
  expect(q("contract-tol-input-c").value).toBe("1,5");
  await ketik("contract-tol-input-c", "2,25");
  await tekan("contract-tol-save-c");
  expect(badan()).toEqual({ tolerance_pct: 2.25, dilihat: { tolerance_pct: 1.5 } });   // P1-C: nilai yang dilihat ikut
});

test("jual BS sebagian: yard bertitik ribuan tidak menjadi satu koma empat", () => {
  const [g] = kelompokkan([{ id: "r1", product_id: "p", qty: 2000, unit: "yard", bentuk: "roll" }], { r1: "1.400,5" });
  expect(g.rows[0]).toMatchObject({ take: 1400.5, salah: false });
  expect(kelompokkan([{ id: "r1", product_id: "p", qty: 2000, unit: "yard", bentuk: "roll" }], { r1: "0" })[0].rows[0].salah).toBe(true);
});

test("barang pemasok: isi satuan berpecahan tiga angka tetap 1,094 saat dibuka lalu disimpan, dan saat diketik", async () => {
  const buka = async () => {
    for (const r of roots) await act(async () => r.unmount());
    roots = [];
    await pasang(<SupplierItemFormModal suppliers={[{ id: "s", name: "Pemasok" }]} editing={{ id: "si", supplier_id: "s", product_id: "p", supplier_sku: "TX", conv_factor: 1.094, moq: 1400.5 }} onClose={() => {}} onSaved={() => {}} />);
  };
  await buka();
  expect(q("supplier-item-conv").value).toBe("1,094");
  expect(q("supplier-item-moq").value).toBe("1.400,5");
  await ketik("supplier-item-moq", "1.500,5");
  await tekan("supplier-item-save");
  // P1-C: hanya yang diubah yang dikirim; isi satuan yang tidak disentuh terbaca sama, jadi tidak ikut berubah.
  expect(badan()).toEqual({ moq: 1500.5, dilihat: { moq: 1400.5 } });
  await buka();
  await ketik("supplier-item-conv", "0,914");
  await tekan("supplier-item-save");
  expect(badan()).toEqual({ conv_factor: 0.914, dilihat: { conv_factor: 1.094 } });
});
