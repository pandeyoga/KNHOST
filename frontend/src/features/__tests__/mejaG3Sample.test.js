// Meja gelombang 3 · Tugas 3 — pesanan sample: pratinjau satu dokumen (`GET /sample-orders/{id}`), rincian bersama,
// "Batalkan" beralasan di Meja Sample & daftar, pratinjau di Meja Cutting.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SampleAdminDesk from "../samples/SampleAdminDesk";
import SampleOrdersView from "../samples/SampleOrdersView";
import CuttingDesk, { toCuttingQueues } from "../samples/CuttingDesk";
import { DOC_PREVIEWS, canPreview } from "../documents/preview/docPreviewRegistry";
import { docOfRow } from "../desks/deskPanels";

const { pilih } = require("../../../jest/meja");
const mockGet = jest.fn();
const mockPost = jest.fn();
const mockToast = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), isCancel: () => false,
    defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: (...a) => mockToast(...a) }));
jest.mock("../../services/confirmService", () => ({
  __esModule: true, askReason: (...a) => mockAskReason(...a), askConfirm: jest.fn().mockResolvedValue(true),
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, className }) => (
    <select data-testid={tid} className={className} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../sales_admin/SoTrackerCard", () => () => <div data-testid="so-tracker-stub" />);
jest.mock("../samples/CatalogueCreateModal", () => () => null);
jest.mock("../samples/CuttingLocations", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {}); await act(async () => {});
  return host;
}
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
function routeGet(peta) {
  mockGet.mockImplementation((u) => {
    const k = Object.keys(peta).sort((a, b) => b.length - a.length).find((x) => u.includes(x));
    return Promise.resolve({ data: k ? peta[k] : [] });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockToast.mockReset(); mockAskReason.mockReset(); sessionStorage.clear();
});

const SOS = { id: "sos1", number: "SOS-1", entity_id: "ent_ksc", customer_name: "Toko Sample", sales_name: "Sari", sample_billing: "paid",
  status: "waiting_approval", grand_total: 10000, paid_total: 0, fulfillment_method: "kirim", shipping_city: "Bandung",
  items: [{ product_id: "p1", product_name: "Katun", sku: "KT-1", quantity: 1, unit: "yard", sample_cut_status: "requested", price: 10000 }],
  timeline: [] };
const BARIS = { ref_type: "sample_order", ref_id: "sos1", number: "SOS-1", title: "Toko Sample", age_days: 1, entity_id: "ent_ksc",
  status: "waiting_approval", action: "Lihat", action_kind: "open", sample_billing: "paid", grand_total: 10000, paid_total: 0, badge: "waiting_approval" };
const DESK = (rows, id = "bayar_sampel") => ({ queues: [{ id, label: "Bayar", count: rows.length, rows, action_label: "Lihat" }] });
const IZIN = { sample_order: ["view", "cancel"] };

test("registri: sample_order = izin sample_order.view; baris Meja Sample & Cutting menunjuk pesanan", () => {
  expect(DOC_PREVIEWS.sample_order.perm).toEqual(["sample_order", "view"]);
  expect(canPreview({ sample_order: ["view"] }, "sample_order")).toBe(true);
  expect(canPreview({ order: ["view"] }, "sample_order")).toBe(false);
  expect(DOC_PREVIEWS.sample_order.full(SOS)).toMatchObject({ view: "sample-orders", focus_type: "sample_order", focus_id: "sos1", number: "SOS-1" });
  expect(docOfRow({ ref_type: "sample_order", ref_id: "sos1" }, { id: "bayar_sampel" })).toEqual({ docType: "sample_order", docId: "sos1" });
  for (const id of ["awaiting_internal", "to_receive", "ready"]) {
    expect(docOfRow({ ref_type: "wms_task", ref_id: "t1", order_id: "o1", _queue: `cutting_${id}` }, { id }))
      .toEqual({ docType: "sample_order", docId: "o1" });
    // Perbaikan akhir G3 (M7) — antrean meja lain yang kebetulan bernama sama tidak ikut dipetakan ke pesanan sample.
    expect(docOfRow({ ref_type: "wms_task", ref_id: "t1", order_id: "o1" }, { id })).toBeNull();
  }
  const baris = toCuttingQueues({ queues: [{ key: "ready", label: "Siap", rows: [{ task_id: "t1", order_id: "o1" }] }] })[0].rows[0];
  expect(baris._queue).toBe("cutting_ready");
  expect(docOfRow(baris, { id: "ready" })).toEqual({ docType: "sample_order", docId: "o1" });
});

test("pratinjau sample_order memakai /sample-orders/{id} (bukan /sales-orders)", async () => {
  routeGet({ "/sample-orders/desk": DESK([BARIS]), "/sample-orders/sos1": SOS });
  await mount(<SampleAdminDesk currentUser={{ permissions: { sample_order: ["view"] } }} onOpenDocument={() => {}} />);
  await pilih("sample-desk", "sos1");
  const urls = mockGet.mock.calls.map((c) => c[0]);
  expect(urls).toContain("/api/sample-orders/sos1");
  expect(urls.some((u) => u.includes("/sales-orders/"))).toBe(false);
  expect(q("doc-preview-sample-order")).not.toBeNull();
  expect(q("sample-detail-items")).not.toBeNull();
  // pratinjau murni baca: tanpa tombol aksi rincian bersama
  expect(q("sample-detail-cancel")).toBeNull();
  expect(q("sample-detail-approve-payment")).toBeNull();
});

test("baris Cutting to_receive membuka pratinjau pesanan", async () => {
  const data = { wait_thresholds: { warn_minutes: 60, late_minutes: 240 }, late_count: 0, queues: [
    { key: "to_receive", label: "Hasil potong", rows: [
      { task_id: "t9", order_id: "sos1", order_number: "SOS-1", customer_name: "Toko Sample", product_name: "Katun", sku: "KT-1",
        sample_kind: "standard", quantity: 1, unit: "yard", warehouse_id: "w1", warehouse_name: "Gudang A", wait_minutes: 30,
        roll_owner_entity_id: "ent_pemilik_roll", order_entity_id: "ent_ksc" }] }] };
  routeGet({ "/cutting/desk": data, "/cutting/locations": [], "/sample-orders/sos1": SOS });
  const buka = jest.fn();
  await mount(<CuttingDesk canReceive currentUser={{ permissions: { sample_order: ["view", "cutting_receive"] } }} />);
  await klik("cutting-row-t9");
  expect(mockGet.mock.calls.map((c) => c[0])).toContain("/api/sample-orders/sos1");
  expect(q("doc-preview-sample-order")).not.toBeNull();
  expect(q("cutting-detail-open-full")).not.toBeNull();   // "Buka layar penuh" kini tersedia
  expect(buka).not.toHaveBeenCalled();
});

describe("Batalkan di Meja Sample", () => {
  const siap = async (izin = IZIN) => {
    routeGet({ "/sample-orders/desk": DESK([BARIS]), "/sample-orders/sos1": SOS });
    await mount(<SampleAdminDesk currentUser={{ permissions: izin }} onOpenDocument={() => {}} />);
    await pilih("sample-desk", "sos1");
  };

  test("tanpa izin sample_order.cancel tombol tidak ada", async () => {
    await siap({ sample_order: ["view"] });
    expect(q("sample-desk-detail-action-0")).toBeNull();
  });

  test("Batalkan meminta alasan, batal → tanpa POST", async () => {
    mockAskReason.mockResolvedValue(null);
    await siap();
    expect(teks(q("sample-desk-detail-action-0"))).toBe("Batalkan");
    await klik("sample-desk-detail-action-0");
    expect(mockAskReason).toHaveBeenCalledWith(expect.objectContaining({
      title: "Batalkan pesanan sample SOS-1?", reasonLabel: "Alasan pembatalan", reasonMinLength: 5, confirmLabel: "Batalkan pesanan" }));
    expect(mockPost).not.toHaveBeenCalled();
  });

  test("Batalkan sukses → POST note + muat ulang antrean", async () => {
    mockAskReason.mockResolvedValue("pelanggan batal beli");
    mockPost.mockResolvedValue({ data: {} });
    await siap();
    const sebelum = mockGet.mock.calls.filter((c) => c[0].includes("/sample-orders/desk")).length;
    await klik("sample-desk-detail-action-0");
    expect(mockPost).toHaveBeenCalledWith("/api/sample-orders/sos1/cancel", { note: "pelanggan batal beli" });
    expect(teks(q("sample-desk-kabar"))).toContain("SOS-1 dibatalkan.");
    expect(mockGet.mock.calls.filter((c) => c[0].includes("/sample-orders/desk")).length).toBeGreaterThan(sebelum);
  });

  test("ditolak server (sudah diputuskan orang lain) → pesan tampil, antrean dimuat ulang", async () => {
    mockAskReason.mockResolvedValue("salah input pesanan");
    mockPost.mockRejectedValue({ response: { data: { detail: "SOS-1 sudah diteruskan ke gudang." } } });
    await siap();
    const sebelum = mockGet.mock.calls.filter((c) => c[0].includes("/sample-orders/desk")).length;
    await klik("sample-desk-detail-action-0");
    expect(teks(q("sample-desk-error"))).toContain("sudah diteruskan ke gudang");
    expect(mockGet.mock.calls.filter((c) => c[0].includes("/sample-orders/desk")).length).toBeGreaterThan(sebelum);
  });

  test("pesanan yang statusnya sudah lewat tidak dapat tombol Batalkan", async () => {
    routeGet({ "/sample-orders/desk": DESK([{ ...BARIS, status: "confirmed", badge: "confirmed" }]), "/sample-orders/sos1": SOS });
    await mount(<SampleAdminDesk currentUser={{ permissions: IZIN }} onOpenDocument={() => {}} />);
    await pilih("sample-desk", "sos1");
    expect(q("sample-desk-detail-action-0")).toBeNull();
  });
});

describe("daftar Pesanan Sample", () => {
  const buka = async () => {
    routeGet({ "/sample-orders/stats/summary": {}, "/sample-orders": [SOS] });
    await mount(<SampleOrdersView user={{ role: "finance", permissions: IZIN }}
      focusDoc={{ focus_type: "sample_order", focus_id: "sos1" }} onClearFocus={() => {}} />);
  };

  test("aside daftar Pesanan Sample memakai komponen bersama", async () => {
    await buka();
    const aside = q("sample-order-detail");
    expect(aside).not.toBeNull();
    expect(aside.querySelector('[data-testid="sample-order-detail-body"]')).not.toBeNull();
    expect(q("sample-detail-number").textContent).toBe("SOS-1");
    expect(q("sample-detail-items")).not.toBeNull();
    expect(q("sample-detail-cancel")).not.toBeNull();
  });

  test("Batalkan di daftar: alasan dulu; batal → tanpa POST; sukses → POST note", async () => {
    await buka();
    mockAskReason.mockResolvedValueOnce(null);
    await klik("sample-detail-cancel");
    expect(mockAskReason).toHaveBeenCalledWith(expect.objectContaining({ title: "Batalkan pesanan sample SOS-1?", reasonMinLength: 5 }));
    expect(mockPost).not.toHaveBeenCalled();
    mockAskReason.mockResolvedValueOnce("tidak jadi dipesan");
    mockPost.mockResolvedValue({ data: {} });
    await klik("sample-detail-cancel");
    expect(mockPost).toHaveBeenCalledWith("/api/sample-orders/sos1/cancel", { note: "tidak jadi dipesan" });
  });
});
