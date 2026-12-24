// G7-L7 — layar kerja harian, analitik, dokumen, dan HP memakai komponen baku: kepala tabel tetap ada saat kosong, klik baris
// membuka rinciannya, alamat lama tetap sampai, persetujuan HP memuat semua jenis, notifikasi dikelompokkan dan membuka dokumennya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DocumentCenter from "../documents/DocumentCenter";
import ExportCenterView from "../export/ExportCenterView";
import TodoFormModal from "../todo/TodoFormModal";
import MobileApprovalInbox from "../mobile/MobileApprovalInbox";
import { barisPapan, tautanBaris } from "../mobile/persetujuanHp";
import { bukaDokumenNotif, kelompokNotif } from "../mobile/notifText";
import { resolveAlias } from "../../config/viewAliases";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockConfirm = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: async () => ({ data: {} }), patch: async () => ({ data: {} }),
    delete: async () => ({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setActiveEntity: () => {},
}));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askConfirm: (...a) => mockConfirm(...a) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
if (!window.matchMedia) window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });

const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const roots = [];
const tunggu = async (ms = 0) => { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu(); await tunggu();
  return host;
}
const click = async (el) => { await act(async () => { el.click(); }); await tunggu(); };
const isiKolom = async (el, nilai) => { await act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}); };
afterEach(async () => { for (const r of roots.splice(0)) await act(async () => { r.unmount(); }); document.body.innerHTML = ""; jest.clearAllMocks(); mockGet.mockReset(); });

const DOK = [{ doc_type: "invoice", label: "Faktur", can_print: true }];
const FAKTUR = { source_id: "so1", number: "INV-1", date: "2026-12-01", party: "Toko Uji", amount: 111000, amount_dpp: 100000, amount_includes_ppn: true, status: "approved", esignable: true };
const pusatDokumen = (rows) => mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/pdf/doc-types") ? DOK
  : url.includes("/pdf/documents/") ? { documents: rows } : url.includes("/pdf/render/") ? "<p>isi faktur</p>" : [] }));
const ADMIN = { role: "admin", permissions: { "*": ["*"], document: ["view", "print"], esign: ["view", "sign"], document_delivery: ["send"] } };

test("Pusat Dokumen kosong: kepala tabel tetap ada dan alasannya tertulis", async () => {
  pusatDokumen([]);
  const host = await mount(<DocumentCenter currentUser={ADMIN} selectedEntity="ent_ksc" entities={[]} products={[]} />);
  await tunggu(420); await tunggu();
  expect([...host.querySelectorAll("th")].map((t) => t.textContent)).toEqual(expect.arrayContaining(["Nomor", "Pihak", "Total + PPN", "Status"]));
  expect(host.textContent).toContain("Belum ada Faktur untuk PT yang dipilih.");
});

test("Pusat Dokumen: klik baris membuka rincian dengan isi dokumen; tanda tangan dan unduh ada di jendela yang sama", async () => {
  pusatDokumen([FAKTUR]);
  await mount(<DocumentCenter currentUser={ADMIN} selectedEntity="ent_ksc" entities={[]} products={[]} />);
  await tunggu(420); await tunggu();
  await click(q("dc-row-so1")); await tunggu();
  expect(q("dc-preview-modal").getAttribute("role")).toBe("dialog");
  expect(q("dc-dpp-so1").textContent).toContain("100.000");
  expect(q("dc-rinci-pdf")).not.toBeNull();
  expect(q("dc-rinci-ttd")).not.toBeNull();
  expect(q("dc-preview-frame")).not.toBeNull();
});

test("Alamat lama 'Cetak PDF & Label' sampai ke Pusat Dokumen dengan jendela label", () => {
  const ke = resolveAlias("documents");
  expect(ke.to).toBe("document-center");
  expect(ke.preset).toEqual({ section: "label" });
});

test("Pusat Export: tiga langkah berurutan, unduh hanya di langkah terakhir", async () => {
  const ds = { id: "sales_orders", label: "Pesanan", group: "Penjualan", grain: "1 baris = 1 pesanan", date_fields: [], hidden_columns: [], rows: 3, columns: [{ key: "number", label: "Nomor", type: "text", source: "base", filterable: true }] };
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/export-center/datasets") ? { datasets: [ds], unavailable: [], comparators: {} } : {} }));
  mockPost.mockResolvedValue({ data: { rows: [], total: 0, columns: [{ key: "number", label: "Nomor" }] } });
  await mount(<ExportCenterView selectedEntity="all" />);
  expect(q("export-xlsx-button")).toBeNull();               // unduh hanya di langkah terakhir
  expect(q("export-back")).toBeNull();
  await click(q("export-dataset-sales_orders"));
  for (let i = 0; i < 3 && q("export-next"); i += 1) { expect(q("export-xlsx-button")).toBeNull(); await click(q("export-next")); }
  expect(q("export-xlsx-button")).not.toBeNull();
  expect(q("export-csv-button")).not.toBeNull();
  await click(q("export-back"));
  expect(q("export-xlsx-button")).toBeNull();
});

test("Formulir tugas yang sudah diisi bertanya dulu sebelum ditutup", async () => {
  mockGet.mockResolvedValue({ data: [] });
  mockConfirm.mockResolvedValue(false);
  const onClose = jest.fn();
  await mount(<TodoFormModal onClose={onClose} onDone={() => {}} />);
  await isiKolom(document.querySelector('input[data-testid="todo-form-title"]'), "Cek kain masuk");
  await click(q("todo-form-close"));
  expect(mockConfirm).toHaveBeenCalled();
  expect(onClose).not.toHaveBeenCalled();
});

const RINGKAS = { total: 3, items: [
  { key: "price", label: "Harga khusus menunggu", view: "price-approvals", count: 1 },
  { key: "transfer", label: "Transfer menunggu", view: "transfers", count: 1 },
  { key: "bank_line", label: "Mutasi bank belum dicocokkan", view: "bank", count: 1 }] };
const ISI = {
  price: { rows: [{ id: "p1", number: "p1", title: "Toko Uji", amount: 90000, days_waiting: 2 }], hidden: 0 },
  transfer: { rows: [{ id: "t1", number: "TRF-1", title: "Jakarta ke Bandung", amount: 0, days_waiting: 0, action: { label: "Setujui", path: "/transfers/t1/approve", method: "post" } }], hidden: 0 },
  bank_line: { rows: [{ id: "b1", number: "", title: "Setoran tunai", amount: 5000, days_waiting: 9 }], hidden: 0 },
};
const antrean = (lain = {}) => ({ ringkas: RINGKAS, gagal: "", isi: ISI, memuat: false, segarkan: jest.fn(), penuhi: jest.fn(), SEBARIS: 20, ...lain });
const HARGA = { prices: [{ id: "p1", status: "pending", customer_name: "Toko Uji", product_name: "Rayon", requested_price: 90000, normal_price: 100000, min_quantity: 10, unit: "yard", created_at: "2026-12-20" }],
  specials: [], errors: {}, reload: jest.fn(), loading: false };

test("HP Persetujuan: semua jenis dalam satu daftar; yang bisa diputus bertombol, yang lain membuka layarnya", async () => {
  const bukaLayar = jest.fn((b) => (b.jenis === "bank_line" ? jest.fn() : null));
  await mount(<MobileApprovalInbox user={ADMIN} pending={HARGA} antrean={antrean()} bukaLayar={bukaLayar} />);
  expect(q("mo-inbox-total").textContent).toContain("3");
  for (const k of ["price", "transfer", "bank_line"]) expect(q(`mo-jenis-${k}`)).not.toBeNull();
  expect(q("mo-price-approve-p1")).not.toBeNull();          // baris pertama sudah terbuka
  expect(q("mo-price-reject-p1")).not.toBeNull();
  await click(q("mo-queue-buka-t1"));
  expect(q("mo-queue-approve-t1").textContent).toContain("Setujui");
  expect(q("mo-price-approve-p1")).toBeNull();              // satu baris terbuka pada satu waktu
  await click(q("mo-queue-buka-b1"));
  expect(q("mo-queue-approve-b1")).toBeNull();
  expect(q("mo-queue-open-b1").textContent).toContain("Buka dan putuskan di layarnya");
});

test("HP Persetujuan: tanpa izin memutus harga, barisnya tampil tanpa tombol keputusan", () => {
  const b = barisPapan(ISI.price.rows[0], RINGKAS.items[0], { prices: HARGA.prices, specials: [], tahap: new Map(), perms: {}, canPrice: false, canSpecial: false });
  expect(b.putus).toBe("");
  expect(tautanBaris({ jenis: "purchase_order", id: "po1", nomor: "PO-1" })).toBeTruthy();
});

test("Notifikasi HP: yang perlu diputus di atas, sisanya menurut hari; ketuk membuka dokumennya bila layarnya boleh dibuka", () => {
  const kini = new Date(2026, 11, 24, 10, 0, 0);
  const g = (id, hari, jam = 9, read = false) => ({ n: { id, read, created_at: new Date(2026, 11, 24 - hari, jam).toISOString() }, ids: [id] });
  const kel = kelompokNotif([g("a", 0), g("b", 1), g("c", 4), g("d", 12), g("e", 12), g("f", 12, 9, true)], (n) => ["e", "f"].includes(n.id), kini);
  expect(kel.map((k) => [k.judul, k.isi.map((x) => x.n.id)])).toEqual([["Perlu Anda putuskan", ["e"]], ["Hari ini", ["a"]], ["Kemarin", ["b"]],
    ["Tujuh hari terakhir", ["c"]], ["Sebelumnya", ["d", "f"]]]);
  const onOpenDocument = jest.fn();
  const n = { id: "n1", doc: { ref_type: "sales_order", ref_id: "so1", number: "SO-1" } };
  const buka = bukaDokumenNotif(n, { role: "admin", onOpenDocument });
  expect(onOpenDocument).toHaveBeenCalledTimes(buka ? 1 : 0);
  expect(buka).toBe(true);
  expect(bukaDokumenNotif({ id: "n2", title: "Tanpa dokumen" }, { role: "admin", onOpenDocument })).toBe(false);
});
