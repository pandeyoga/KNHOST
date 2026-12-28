// PP-07 — retur beli yang harga belinya belum diketahui: gudang membaca siapa yang ditunggu tanpa angka, yang berhak mengisinya di rinciannya, dan
// tidak ada layar yang menulis "Rp 0" atau menawarkan persetujuan sebelum harganya ada.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import PurchaseReturns from "../purchasing/PurchaseReturns";
import PurchaseReturnPreview from "../documents/preview/bodies/PurchaseReturnPreview";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {}, setAuthToken: () => {}, setActiveEntity: () => {}, rememberDocEntities: () => {},
  docEntityHeaders: () => ({}), default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../kerja/Obrolan", () => () => null);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../../components/ExportMenu", () => () => null);
jest.mock("../../components/LineFilter", () => () => null);
const axios = require("../../services/apiClient").default;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = (ms = 20) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await tunggu(); };
const isi = async (id, v) => {
  await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(q(id), v); q(id).dispatchEvent(new Event("input", { bubbles: true })); });
  await tunggu();
};
const RETUR = { id: "r1", number: "RB-1", status: "pending_approval", supplier_id: "s1", supplier_name: "Pabrik", entity_id: "ent_ksc", created_at: "2030-01-01T00:00:00+00:00", harga_belum_diisi: true, harga_ditunggu: "Keuangan atau Manajer",
  total_amount: null, ppn_amount: null, grand_total: null, items: [{ product_id: "p1", sku: "K1", product_name: "Kain", quantity: 40, unit: "yard", price: null, subtotal: null, price_source: "", harga_belum_diisi: true }] };
const BERHARGA = { ...RETUR, harga_belum_diisi: false, total_amount: 1680000, grand_total: 1680000, items: [{ ...RETUR.items[0], price: 42000, subtotal: 1680000, price_source: "diisi", harga_belum_diisi: undefined }] };
let root; let retur; let harga;
beforeEach(() => {
  jest.clearAllMocks(); retur = RETUR; harga = { price: 0, source: "", unit: "yard", note: "" };
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
  axios.get.mockImplementation((u) => Promise.resolve({ headers: {}, data: u === "/api/purchase-returns" ? { items: [retur], total: 1 } : u === "/api/purchase-returns/r1" ? retur : u.endsWith("/purchase-returns/price") ? harga : [] }));
  axios.post.mockImplementation(() => { retur = BERHARGA; return Promise.resolve({ data: BERHARGA }); });
});
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ""; });
async function pasang(el, gudang = false) {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<EntityScopeProvider selectedEntity="ent_ksc" lingkupGudang={gudang} entities={[{ id: "ent_ksc", legal_name: "PT Uji", short_name: "Uji" }]}>{el}</EntityScopeProvider>); });
  await tunggu();
}
const layar = (izin) => <PurchaseReturns currentUser={{ name: "Uji", permissions: { purchase_return: izin } }} selectedEntity="ent_ksc" />;

test("gudang membaca siapa yang ditunggu, tanpa angka dan tanpa isian", async () => {
  await pasang(layar(["view", "create"]), true);
  expect(q("pret-value-r1").textContent).toBe("Menunggu harga dari Keuangan atau Manajer");
  await klik("return-row-r1");
  expect(q("return-price-waiting").textContent).toContain("Menunggu harga dari Keuangan atau Manajer");
  expect([q("return-price-form"), q("return-fill-price-r1")]).toEqual([null, null]);
  expect(document.body.textContent).not.toMatch(/Rp\s?0/);
});

test("yang berhak mengisi harganya di rincian; sesudah itu baru bisa disetujui", async () => {
  await pasang(layar(["view", "update", "approve", "reject"]));
  expect([q("pret-value-r1").textContent, q("return-approve-r1")]).toEqual(["Harga belum diisi", null]);
  await klik("return-fill-price-r1");
  expect([q("return-detail-approve"), q("return-detail-value").textContent]).toEqual([null, "Harga belum diisi"]);
  await klik("return-price-save");
  expect(axios.post).not.toHaveBeenCalled();
  expect(q("return-price-error").textContent).toContain("Isi harga");
  await isi("return-price-0", "42000");
  await klik("return-price-save");
  expect(axios.post.mock.calls[0]).toEqual(["/api/purchase-returns/r1/price", { prices: [{ line: 0, price: 42000 }] }]);
  expect(q("return-detail-approve")).toBeTruthy();
  expect(q("return-detail-value").textContent).toContain("1.680.000");
  await klik("return-price-edit");   // salah ketik masih bisa dibetulkan
  expect(q("return-price-0").value.replace(/\D/g, "")).toBe("42000");
});

test("harga yang kini sudah ada di PO lain ditawarkan", async () => {
  harga = { price: 50000, source: "last_po", unit: "yard", note: "Harga beli terakhir di PO-9, tanpa PPN" };
  await pasang(layar(["view", "update"]));
  await klik("return-row-r1");
  expect(q("return-price-0").value.replace(/\D/g, "")).toBe("50000");
  expect(q("return-price-form").textContent).toContain("PO-9");
});

test("pratinjau dan dialog persetujuan menyebut belum diisi, bukan Rp 0", async () => {
  await pasang(<><PurchaseReturnPreview doc={RETUR} currentUser={{ permissions: {} }} />
    <ApprovalDecisionModal item={{ kind: "purchase_return", id: "r1", title: "RB-1" }} currentUser={{ permissions: { purchase_return: ["approve"] } }} onClose={() => {}} onDecided={() => {}} /></>);
  expect(document.body.textContent).toContain("Harga belum diisi");
  expect(document.body.textContent).not.toMatch(/Rp\s?0/);
  expect([q("decision-modal-approve").disabled, q("decision-return-no-price").textContent]).toEqual([true, expect.stringContaining("Isi harganya")]);
});
