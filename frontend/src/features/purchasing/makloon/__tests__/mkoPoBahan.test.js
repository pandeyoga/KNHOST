// T-26 — PO bahan order "Beli bahan lalu proses" yang belum jadi: tandanya terlihat di rincian beserta sebabnya, dan formulirnya terisi
// isian semula, menyebut kegagalan di tempat, dan tidak mengirim dua kali. Ringkasan Wizard menahan simpan sampai isiannya betul.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MkoPoBahan, { kabarPoBahan } from "../MkoPoBahan";
import MakloonWizard from "../MakloonWizard";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="" />{(p.options || []).filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../../../components/KNDatePicker", () => (p) => <input data-testid={p["data-testid"]} value={p.value} onChange={(e) => p.onChange(e.target.value)} />);
jest.mock("../../../../components/ProductSelect", () => () => null);
jest.mock("../MakloonStepEditor", () => ({ __esModule: true, default: () => null, effectiveFlow: () => "moves" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ISIAN = { supplier_id: "sup_a", supplier_name: "Pemasok A", material_price: 21000, expected_delivery_date: "" };
const order = (p = {}) => ({ id: "mko_1", mko_number: "KSC/MKO-1", material_qty: 100, material_unit: "yard", material_name: "Grey A",
  po_bahan_belum: { sebab: "Anggaran terlampaui: Persediaan", sedang: false, isian: ISIAN, ...p } });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 8) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const ketik = async (id, v) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
let roots = [];
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/suppliers")
    ? [{ id: "sup_a", name: "Pemasok A", status: "active" }, { id: "sup_b", name: "Pemasok B", status: "active" }, { id: "sup_c", name: "Pemasok C", status: "inactive" }]
    : url.includes("/enums/") ? { values: [] } : [] }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => { for (const r of roots) await act(async () => { r.unmount(); }); roots = []; document.body.innerHTML = ""; });

test("tandanya menyebut sebab; tombolnya hanya bagi yang berhak dan tidak muncul selagi dibuat", async () => {
  await pasang(<MkoPoBahan order={order()} boleh onDone={() => {}} />);
  expect(q("mko-po-bahan").textContent).toContain("PO bahan belum dibuat");
  expect(q("mko-po-bahan-sebab").textContent).toContain("Anggaran terlampaui");
  expect(q("mko-po-bahan-buat")).toBeTruthy();
  document.body.innerHTML = "";
  await pasang(<MkoPoBahan order={order()} boleh={false} onDone={() => {}} />);
  expect(q("mko-po-bahan")).toBeTruthy();
  expect(q("mko-po-bahan-buat")).toBeNull();
  document.body.innerHTML = "";
  await pasang(<MkoPoBahan order={order({ sedang: true })} boleh onDone={() => {}} />);
  expect(q("mko-po-bahan-buat")).toBeNull();
  document.body.innerHTML = "";
  await pasang(<MkoPoBahan order={{ ...order(), po_bahan_belum: null }} boleh onDone={() => {}} />);
  expect(q("mko-po-bahan")).toBeNull();
});

test("formulir terisi isian semula, dan dua klik beruntun mengirim satu kali", async () => {
  let jawab;
  const selesai = [];
  mockPost.mockImplementation(() => new Promise((r) => { jawab = r; }));
  await pasang(<MkoPoBahan order={order()} boleh onDone={(o) => selesai.push(o.po_number)} />);
  await klik("mko-po-bahan-buat");
  expect(q("mko-po-bahan-pemasok").value).toBe("sup_a");
  expect(q("mko-po-bahan-pemasok").textContent).not.toContain("Pemasok C");       // pemasok nonaktif tidak ditawarkan
  await ketik("mko-po-bahan-pemasok", "sup_b");
  await ketik("mko-po-bahan-harga", "20500");
  await klik("mko-po-bahan-simpan");
  await klik("mko-po-bahan-simpan");
  expect(mockPost.mock.calls).toEqual([["/api/makloon-orders/mko_1/material-po",
    { supplier_id: "sup_b", supplier_name: "Pemasok B", material_price: 20500, expected_delivery_date: "" }]]);
  await act(async () => { jawab({ data: { po_number: "KSC/PO-9", po_bahan_belum: null } }); });
  await flush();
  expect(selesai).toEqual(["KSC/PO-9"]);
  expect(q("mko-po-bahan-modal")).toBeNull();
});

test("yang masih gagal menyebut sebabnya di formulir dan isiannya tidak hilang", async () => {
  mockPost.mockImplementation(() => Promise.resolve({ data: { po_bahan_belum: { sebab: "Gudang tujuan sudah tidak aktif." } } }));
  await pasang(<MkoPoBahan order={order()} boleh onDone={() => { throw new Error("tidak boleh dianggap selesai"); }} />);
  await klik("mko-po-bahan-buat");
  await ketik("mko-po-bahan-harga", "");
  await klik("mko-po-bahan-simpan");
  expect(mockPost.mock.calls[0][1].material_price).toBe(0);                      // kosong = dicarikan server, bukan harga semula
  expect(q("mko-po-bahan-modal").textContent).toContain("Gudang tujuan sudah tidak aktif.");
  mockPost.mockImplementation(() => Promise.reject({ response: { data: { detail: "Harga beli Grey A belum diisi" } } }));
  await klik("mko-po-bahan-simpan");
  expect(q("mko-po-bahan-modal").textContent).toContain("Harga beli Grey A belum diisi");
});

test("harga yang tersamar tidak pernah dikirim sebagai angka", async () => {
  await pasang(<MkoPoBahan order={order({ isian: { ...ISIAN, material_price: "••••" } })} boleh onDone={() => {}} />);
  await klik("mko-po-bahan-buat");
  await klik("mko-po-bahan-simpan");
  expect(mockPost.mock.calls[0][1].material_price).toBeNull();
});

test("harga berpecahan tiga angka tidak berubah menjadi ribuan", async () => {
  await pasang(<MkoPoBahan order={order({ isian: { ...ISIAN, material_price: 12.345 } })} boleh onDone={() => {}} />);
  await klik("mko-po-bahan-buat");
  await klik("mko-po-bahan-simpan");
  expect(mockPost.mock.calls[0][1].material_price).toBe(12.345);
});

const CALON = [{ id: "po_7", po_number: "KSC/PO-7", supplier_name: "Pemasok A", quantity: 120, unit: "yard", warehouse_name: "Rancamalang", status: "pending", created_at: "2026-12-20T00:00:00Z" },
  { id: "po_8", po_number: "KSC/PO-8", supplier_name: "Pemasok B", quantity: 100, unit: "yard", status: "completed", created_at: "2026-12-21T00:00:00Z" }];
const denganCalon = (items) => mockGet.mockImplementation((url) => (url.endsWith("/candidates") ? Promise.resolve({ data: { items } }) : Promise.resolve({ data: [] })));

test("PO yang sudah dibuat sendiri: ditawarkan hanya bila ada yang cocok, lalu yang dipilih yang ditautkan", async () => {
  denganCalon([]);
  await pasang(<MkoPoBahan order={order()} boleh onDone={() => {}} />);
  expect(q("mko-po-bahan-buat")).toBeTruthy();
  expect(q("mko-po-bahan-taut")).toBeNull();
  document.body.innerHTML = "";
  denganCalon(CALON);
  const selesai = [];
  mockPost.mockImplementation(() => Promise.resolve({ data: { po_number: "KSC/PO-8", po_bahan_belum: null } }));
  await pasang(<MkoPoBahan order={order()} boleh onDone={(o) => selesai.push([o.po_number, o.ditautkan])} />);
  await klik("mko-po-bahan-taut");
  await klik("mko-po-taut-simpan");
  expect(mockPost).not.toHaveBeenCalled();
  expect(q("mko-po-taut-modal").textContent).toContain("Pilih PO-nya dulu.");
  await act(async () => { q("mko-po-taut-po_8").querySelector("input").click(); });
  await klik("mko-po-taut-simpan");
  expect(mockPost.mock.calls).toEqual([["/api/makloon-orders/mko_1/material-po", { po_id: "po_8" }]]);
  expect(selesai).toEqual([["KSC/PO-8", true]]);
});

test("isian yang tidak tampil untuk akun ini: boleh dikosongkan, dan yang dikirim bukan nol", async () => {
  await pasang(<MkoPoBahan order={order({ isian: null, sebab: "Sebabnya terlihat oleh yang mengurus pembelian." })} boleh onDone={() => {}} />);
  await klik("mko-po-bahan-buat");
  expect(q("mko-po-bahan-modal").textContent).toContain("Kosong = memakai harga semula");
  await klik("mko-po-bahan-simpan");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ supplier_id: "", material_price: null });
});

test("kabar dari halaman lain hanya ada bila PO bahannya belum jadi", () => {
  expect(kabarPoBahan({ mko_number: "KSC/MKO-1", po_bahan_belum: null })).toBe("");
  expect(kabarPoBahan(order())).toMatch(/KSC\/MKO-1 sudah dibuat, tetapi PO bahannya belum\. Anggaran.*Buat PO bahan/);
});

test("Wizard menawarkan PO yang masih akan datang, dan yang dipilih menggantikan pembelian baru", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/material-po/candidates") ? { items: [{ ...CALON[0], dari: "KSC/MKO-1" }] } : url.includes("/enums/") ? { values: [] } : [] }));
  await pasang(<MakloonWizard selectedEntity="ent_ksc" onClose={() => {}} prefill={{ payload: { mode: "buy_process", material_product_id: "g", material_name: "Grey A",
    material_unit: "yard", material_qty: 100, supplier_id: "", from_warehouse_id: "wh", manual_material_reason: "uji",
    steps: [{ stage_code: "celup", process_type: "celup", output_product_id: "v" }] } }} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 350)); });
  await flush();
  expect(mockGet.mock.calls.find((c) => c[0].endsWith("/candidates"))[1].params).toEqual({ product_id: "g", qty: 100, unit: "yard", entity_id: "ent_ksc" });
  expect(q("wizard-po-po_7").textContent).toContain("dari KSC/MKO-1 yang dibatalkan");
  expect(q("wizard-supplier")).toBeTruthy();                                         // bawaannya tetap membeli baru: orangnya yang memilih
  await act(async () => { q("wizard-po-po_7").querySelector("input").click(); });
  expect(q("wizard-supplier")).toBeNull();
  await klik("wizard-next");
  await klik("wizard-next");
  expect(mockPost.mock.calls.find((c) => c[0].endsWith("/chain-check"))[1].material_po_id).toBe("po_7");
});

test("ringkasan Wizard menahan simpan dan mengantar ke isian bahannya", async () => {
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.includes("chain-check")
    ? { findings: [], syarat: [{ kunci: "po_bahan", pesan: "Harga beli Grey A belum diisi, dan Pemasok A belum punya kontrak." }] } : {} }));
  await pasang(<MakloonWizard selectedEntity="ent_ksc" onClose={() => {}} prefill={{ payload: { mode: "buy_process", material_product_id: "g", material_name: "Grey A",
    material_unit: "yard", material_qty: 100, supplier_id: "sup_a", from_warehouse_id: "wh", manual_material_reason: "uji",
    steps: [{ stage_code: "celup", process_type: "celup", output_product_id: "v" }] } }} />);
  expect(q("makloon-wizard").textContent).toContain("Harga beli bahan per yard");
  await klik("wizard-next");
  await klik("wizard-next");
  expect(q("wizard-syarat-po_bahan").textContent).toContain("Harga beli Grey A belum diisi");
  expect(q("wizard-save").disabled).toBe(true);
  await klik("wizard-betulkan-bahan");
  expect(q("wizard-material-price")).toBeTruthy();
});
