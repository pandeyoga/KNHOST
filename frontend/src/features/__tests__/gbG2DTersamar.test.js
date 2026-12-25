// G2-D — layar tidak menghitung dari angka yang disamarkan server ("••••"): tidak ada "TIDAK SEIMBANG", "Rp 0", atau NaN
// palsu, dan tombol yang akan menimpa isian tersembunyi tidak ditawarkan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { JournalBlock } from "../finance/interco/IntercoDetailParts";
import IntercoView from "../finance/interco/IntercoView";
import MakloonReturnMaterial from "../purchasing/makloon/MakloonReturnMaterial";
import RFQDetailPanel from "../purchasing/RFQDetailPanel";
import ContraBonCreateWizard from "../purchasing/contrabon/ContraBonCreateWizard";
import { barisPapan } from "../mobile/persetujuanHp";
import { mergeHiddenTwins } from "../../utils/variants";
import { formatCurrency, mulMoney } from "../../utils/formatters";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const M = "••••";
let host; let root;
async function pasang(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
}
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; host = null; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tanpaPalsu = (t) => { expect(t).not.toMatch(/Rp\s?0(?![\d.])/); expect(t).not.toMatch(/NaN/); };

test("hitungan atas angka yang tidak diketahui ditulis —, bukan Rp 0", () => {
  expect(formatCurrency(Number(M) * 3)).toBe("—");
  expect(formatCurrency(mulMoney(M, 3))).toContain(M);
  expect(formatCurrency(0)).toMatch(/Rp\s?0/);
  expect(formatCurrency(undefined)).toMatch(/Rp\s?0/);
});

test("jurnal antar-PT: jumlah tersamar tanpa lencana seimbang; jurnal timpang tetap ditandai", async () => {
  const je = (d, c) => ({ number: "JE-1", total_debit: d, total_credit: c, lines: [] });
  await pasang(<><JournalBlock testid="a" title="Jurnal" je={je(M, M)} /><JournalBlock testid="b" title="Jurnal" je={je(100, 100)} />
    <JournalBlock testid="c" title="Jurnal" je={je(100, 90)} /></>);
  expect(q("a").textContent).not.toContain("SEIMBANG");
  expect(q("b").textContent).toMatch(/SEIMBANG/); expect(q("b").textContent).not.toMatch(/TIDAK/);
  expect(q("c").textContent).toMatch(/TIDAK SEIMBANG/);
});

test("kartu margin antar-PT: tanpa izin keuangan ditulis —, bukan Rp 0", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/summary") ? { finance_hidden: true, open_count: 2 } : [] }));
  await pasang(<IntercoView currentUser={{ role: "warehouse", permissions: { interco: ["view"] } }} selectedEntity="ent_ksc" />);
  const kartu = q("interco-kpi-unrealized").textContent;
  tanpaPalsu(kartu); expect(kartu).toContain("—");
});

test("bahan di mitra: nilai tersamar tetap tersamar", async () => {
  await pasang(<MakloonReturnMaterial mkoId="m1" step={{ seq: 1, material_value: M, subcon_qty: 10, input_unit: "yard",
    material_returns: [{ qty: 1, rolls: 1, value: M, reason: "x" }], material_losses: [{ status: "posted", value: M }] }} />);
  const t = q("mko-await-return-1").textContent;
  tanpaPalsu(t); expect(t).toContain(M);
});

test("RFQ: penawaran yang harganya tersamar tidak bisa diubah dari layar; yang belum masuk tetap bisa diisi", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/compare") ? { suppliers: [{ supplier_id: "s1", total: M }], price_map: { s1: { l1: M } }, lowest_per_line: {} }
    : { id: "r1", rfq_number: "RFQ-1", status: "open", items: [{ line_id: "l1", sku: "K-1", quantity: 5, unit: "yard" }], suppliers: [
      { supplier_id: "s1", supplier_name: "PT A", quote_status: "quoted", lines: [{ line_id: "l1", price: M }] },
      { supplier_id: "s2", supplier_name: "PT B", quote_status: "invited", lines: [] }] } }));
  await pasang(<RFQDetailPanel rfqId="r1" currentUser={{ permissions: { rfq: ["view", "update"] } }} onClose={() => {}} />);
  expect(q("rfq-quote-btn-s1")).toBeNull();
  expect(q("rfq-quote-btn-s2")).not.toBeNull();
  tanpaPalsu(document.body.textContent);
});

test("varian gabungan: rentang harga tersamar bila salah satu harganya tersamar", () => {
  const v = (id, price) => ({ id, template_id: "t", name: "Katun", color: "Merah", variant_attrs: {}, price });
  const [g] = mergeHiddenTwins([v("a", M), v("b", M)]);
  expect([g.price_min, g.price_max]).toEqual([M, M]);
  const [h] = mergeHiddenTwins([v("a", 10), v("b", 20)]);
  expect([h.price_min, h.price_max]).toEqual([10, 20]);
});

test("Persetujuan di HP: baris PO menampilkan nilai yang akan dibayar", () => {
  const row = { id: "po1", number: "KSC/PO-1", title: "PT Tenun", amount: 1110000, role: "manager", days_waiting: 2 };
  const b = barisPapan(row, { key: "purchase_order", label: "Pesanan pembelian menunggu ACC", view: "purchase-approval" }, { tahap: new Map(), perms: { purchase_order: ["approve"] } });
  expect([b.nilai, b.putus, b.dok.amount]).toEqual([1110000, "dokumen", 1110000]);
  expect(barisPapan({ ...row, amount: M }, { key: "purchase_order", label: "x" }, { tahap: new Map(), perms: {} }).nilai).toBeNull();
});

test("kontrabon baru: nilai faktur yang tersamar tidak dijumlah menjadi Rp 0", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { entity_id: "ent_ksc", amount_hidden: true, bills_total: M, credits_total: M, makloon_attached: [], suggested: {},
    unbilled_receipts: { total_value: M, rows: [] }, credits: { purchase_returns: [], supplier_advances: [] },
    bills: [{ bill_id: "b1", bill_number: "VB-1", outstanding: M, grand_total: M }] } }));
  await pasang(<ContraBonCreateWizard suppliers={[{ id: "s1", name: "PT Tenun" }]} presetSupplierId="s1" selectedEntity="ent_ksc" onClose={() => {}} />);
  tanpaPalsu(document.body.textContent);
  expect(q("cb-create-amount-b1").placeholder).toBe("seluruhnya");
});
