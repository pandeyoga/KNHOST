/** PP-06 — layar yang menahan, melepas, dan memakai roll: aturannya dari server, putusannya per roll, cara lama tidak punya tombol lagi. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import fs from "fs";
import path from "path";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));
jest.mock("../../components/JanjiTerdampak", () => () => null);
jest.unmock("../../components/JendelaPortal");   // letak aslinya: di luar tabel (lihat `src/setupTests.js`)
const mockTanya = jest.fn();
jest.mock("../../utils/penjagaIsian", () => ({ ...jest.requireActual("../../utils/penjagaIsian"), tanyaBuang: () => mockTanya() }));

import SelesaikanWO, { isianSelesai } from "../production/SelesaikanWO";
import RollHoldControl from "../wms/inventory/RollHoldControl";
import PutuskanTahanan from "../mobile/gudang/PutuskanTahanan";
import StockBucketsView from "../inventory/StockBucketsView";
import InspectionLinesTable from "../inspections/InspectionLinesTable";
import { notifySuccess } from "../../utils/feedback";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await tick(); };
const isi = async (id, v) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(q(id)), "value").set.call(q(id), v);
    q(id).dispatchEvent(new Event("input", { bubbles: true }));
  });
};
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tick();
}
afterEach(async () => { for (const r of roots) await act(async () => { r.unmount(); }); roots = []; document.body.innerHTML = ""; jest.clearAllMocks(); });
const baca = (p) => fs.readFileSync(path.join(__dirname, "..", p), "utf8");
const WO = { id: "wo1", wo_number: "WO-1", planned_qty: 60, output_unit: "yard", output_name: "Kain jadi", material_plan: [{ material_product_id: "bhn", name: "Bahan", unit: "yard", required_qty: 60 }],
  roll_bahan: { bhn: [{ id: "r1", roll_no: "RL-1", bebas: 50, unit: "yard" }, { id: "r2", roll_no: "RL-2", bebas: 30, unit: "yard" }] } };

test("isian selesai: yang tidak diubah tidak dikirim, jadi server memakai rencananya", () => {
  expect(isianSelesai(WO, ["60"], {})).toEqual({ hasil: [60], bahan: [] });
  expect(isianSelesai(WO, ["40", "15,5", ""], { bhn: { qty: "58", roll_ids: ["r2", "r1"] } }))
    .toEqual({ hasil: [40, 15.5], bahan: [{ material_product_id: "bhn", qty: 58, roll_ids: ["r2", "r1"] }] });
});

test("menyelesaikan produksi: hasil per roll dan roll bahan yang ditandai", async () => {
  const kirim = jest.fn().mockResolvedValue();
  await mount(<SelesaikanWO wo={WO} onCancel={() => {}} onSelesai={kirim} />);
  expect(q("wo-hasil-total").textContent).toContain("sesuai rencana");
  await klik("wo-bahan-roll-r2");
  expect(q("wo-bahan-ket-bhn").textContent).toContain("1 roll ditandai, 30");
  await klik("wo-hasil-tambah");
  await klik("wo-complete-confirm-ok");
  expect(kirim).not.toHaveBeenCalled();                       // baris kedua belum diisi
  await klik("wo-hasil-hapus-1");
  await klik("wo-complete-confirm-ok");
  expect(kirim).toHaveBeenCalledWith({ hasil: [60], bahan: [{ material_product_id: "bhn", qty: null, roll_ids: ["r2"] }] });
});

test("tombol tahan mengikuti kata server, juga untuk roll yang sudah dipesan", async () => {
  await mount(<>
    <RollHoldControl roll={{ id: "r1", status: "reserved", reserved_ref: { id: "so1" }, aksi_tahan: { aksi: "hold", minimal: 5 } }} />
    <RollHoldControl roll={{ id: "r2", status: "available", aksi_tahan: { aksi: "", minimal: 5 } }} />
    <RollHoldControl roll={{ id: "r3", status: "wip", aksi_tahan: { aksi: "release", minimal: 15 } }} /></>);
  expect([q("roll-hold-btn-r1") !== null, q("roll-hold-btn-r2"), q("roll-release-btn-r3") !== null]).toEqual([true, null, true]);
  await klik("roll-hold-btn-r1");
  expect(q("roll-hold-dialog-info").textContent).toContain("pesanannya diganti roll lain");
  await klik("roll-hold-dialog-close");
  await klik("roll-release-btn-r3");
  await isi("roll-hold-reason-input", "empat belas h");
  expect(q("roll-release-submit").disabled).toBe(true);
  await isi("roll-hold-reason-input", "sudah dilihat ulang, bagus");
  expect(q("roll-release-submit").disabled).toBe(false);
});

test("roll pesanan yang ditahan gudang: Lepas menyebut alasannya, dan rollnya kembali ke pesanannya", async () => {
  await mount(<RollHoldControl roll={{ id: "r1", roll_no: "RL-1", status: "committed", reserved_ref: { id: "so1" }, hold: null,
    tahanan: { gudang: { reason: "kena air di rak" } }, aksi_tahan: { aksi: "release", minimal: 15 } }} />);
  await klik("roll-release-btn-r1");
  const info = q("roll-hold-dialog-info").textContent;
  expect(info).toContain("kena air di rak");
  expect(info).toContain("dikirim lagi untuk pesanannya");
  expect(info).not.toContain("dijual lagi");
  mockPost.mockResolvedValue({ data: { sisa_tahanan: ["MD Quality", "QC 4 poin"] } });
  await isi("roll-hold-reason-input", "sudah dikeringkan dan bagus");
  await klik("roll-release-submit");
  expect(notifySuccess).toHaveBeenCalledWith("Tahanan dilepas. RL-1 masih ditahan MD Quality dan QC 4 poin.");
});

test("HP: hanya roll yang ditandai yang dilepas", async () => {
  const lines = [{ id: "l1", hold: true, roll_no: "RL-1" }, { id: "l2", hold: true, roll_no: "RL-2" }, { id: "l3", hold: true, roll_no: "RL-3", md_quality_decision: { action: "reject" } }];
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/meta") ? { policy: { min_reason_length: 15 } } : { lines } }));
  mockPost.mockResolvedValue({ data: {} });
  await mount(<PutuskanTahanan id="ins1" lepas onClose={() => {}} />);
  expect([q("hp-putus-tahanan-l3"), q("hp-putus-tahanan-kirim").disabled]).toEqual([null, true]);
  await klik("hp-putus-tahanan-l2");
  await isi("hp-putus-tahanan-alasan", "Sudah diperiksa ulang, bagus");
  await klik("hp-putus-tahanan-kirim");
  expect(mockPost.mock.calls.map((c) => c[0])).toEqual(["/api/inspections/ins1/lines/l2/release-hold"]);
});

test("cara lama tidak punya tombol lagi", () => {
  expect(baca("inventory/StockBucketsView.jsx")).not.toMatch(/axios\.post|stock\/hold`|wip\/start/);
  expect(baca("inventory/lots/LotActionModals.jsx") + baca("inventory/lots/lotApi.js") + baca("inventory/lots/LotDetailPanel.jsx")).not.toMatch(/ReworkLotModal|onRework|\/rework/);
});

test("dialog Tahan digambar di luar tabelnya, jadi kepala tabel tidak menutupinya", async () => {
  await mount(<table><tbody><tr><td data-testid="sel"><RollHoldControl roll={{ id: "r1", status: "available", aksi_tahan: { aksi: "hold", minimal: 5 } }} /></td></tr></tbody></table>);
  await klik("roll-hold-btn-r1");
  expect(document.body.contains(q("roll-hold-dialog-overlay"))).toBe(true);
  expect(q("sel").contains(q("roll-hold-dialog"))).toBe(false);
  // alasan yang sudah diketik ditanya SEKALI, oleh jendelanya
  await isi("roll-hold-reason-input", "Belang warna");
  mockTanya.mockResolvedValueOnce(true);
  await klik("roll-hold-dialog-cancel");
  expect([mockTanya.mock.calls.length, q("roll-hold-dialog")]).toEqual([1, null]);
});

test("Ditahan: judulnya dijumlah dari daftarnya, termasuk yang ditahan dari kartu roll", async () => {
  const wh = { warehouse_id: "w1", warehouse_name: "Rancamalang", owner_entity_id: "ksc", hold_qty: 30, blocked_qty: 50 };
  const isiAlamat = { "/api/stock/buckets": [{ product_id: "p1", product_name: "Kain A", sku: "A", base_unit: "yard", totals: { available_qty: 10, hold_qty: 30, blocked_qty: 50 }, warehouses: [wh] }],
    "/api/stock/holds": [{ ref_id: "r1", product_name: "Kain A", sku: "A", unit: "yard", quantity: 50, roll_nos: ["RL-1"], reason: "gudang: Basah" }, { ref_id: "r2", product_name: "Kain A", sku: "A", unit: "yard", quantity: 30, roll_nos: ["RL-2"], reason: "sedang diajukan untuk dihapus (KSC/HBS-0001)" }] };
  mockGet.mockImplementation((u) => Promise.resolve({ data: isiAlamat[u] || [] }));
  await mount(<StockBucketsView />);
  await tick();
  expect(q("sb-kpi-hold").textContent).toContain("80 yard");
  expect(q("sb-product-p1").textContent).toContain("80");
  await klik("sb-kpi-hold");
  expect(q("sb-hold").textContent).toMatch(/RL-1.*Basah.*RL-2.*KSC\/HBS-0001/s);
});

test("SPK menyebut siapa yang melepas roll gagalnya, dan alasannya", async () => {
  const lines = [{ id: "l1", roll_no: "RL-1", decision: "tolak", hold: false, hold_released_at: "2026-12-29", hold_released_by: "Lestari", hold_release_reason: "Sudah diperiksa ulang" },
    { id: "l2", roll_no: "RL-2", decision: "terima", hold: false }];
  await mount(<InspectionLinesTable doc={{ id: "i1", kind: "qc_4point", status: "done", lines }} lines={lines} />);
  expect(q("ins-hold-released").textContent).toBe("RL-1 gagal, tahanannya sudah dilepas Lestari: Sudah diperiksa ulang");
});
