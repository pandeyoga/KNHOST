// G7-L2 — aturan pakai layar Pembelian, R&D, dan Desain yang dirapikan: saringan HP dalam satu tombol, impor harus diperiksa
// dulu, hapus berkas minta kepastian, ronde dan revisi terbaru tampil paling atas, isi yang ditampilkan tidak hilang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn(), delete: jest.fn(), patch: jest.fn() };
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), delete: (...a) => mockApi.delete(...a), patch: (...a) => mockApi.patch(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
const mockTanya = jest.fn();
const mockAlasan = jest.fn();
jest.mock("../../services/confirmService", () => ({ __esModule: true, REASON_MIN_LENGTH: 5, askConfirm: (...a) => mockTanya(...a), askReason: (...a) => mockAlasan(...a) }));
jest.mock("../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ options = [], value, onValueChange, "data-testid": id }) => (
    <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
}));

import SaringHp from "../../components/SaringHp";
import { POVarianceTasksPanel } from "../admin/po/POVarianceTasksPanel";
import POVersionHistory from "../admin/po/POVersionHistory";
import { lateState } from "../admin/po/poUtils";
import ProcessRecipesView from "../purchasing/ProcessRecipesView";
import SampleColorModal from "../rnd/SampleColorModal";
import PrSourcingPanel from "../purchasing/PrSourcingPanel";
import ContractsView from "../purchasing/contracts/ContractsView";
import SupplierItemsView from "../purchasing/supplier-items/SupplierItemsView";
import SupplierItemImportModal from "../purchasing/supplier-items/SupplierItemImportModal";
import { DaftarNilai } from "../purchasing/daftarBagian";
import FilesPanel from "../rnd/design/FilesPanel";
import RoundsTimeline from "../rnd/design/RoundsTimeline";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const semua = (awalan) => [...document.body.querySelectorAll(`[data-testid^="${awalan}"]`)];
let roots = [];
const tunggu = async () => { for (let i = 0; i < 5; i += 1) await act(async () => { await Promise.resolve(); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (el, nilai) => {
  const kelas = { SELECT: window.HTMLSelectElement, TEXTAREA: window.HTMLTextAreaElement }[el.tagName] || window.HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(kelas.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
};
const layar = (hp) => { window.matchMedia = () => ({ matches: hp, addEventListener() {}, removeEventListener() {} }); };
beforeEach(() => layar(false));
afterEach(() => { roots.forEach((r) => act(() => r.unmount())); roots = []; document.body.innerHTML = ""; Object.values(mockApi).forEach((f) => f.mockReset()); mockTanya.mockReset(); mockAlasan.mockReset(); });

test("saringan tampil sebaris di komputer dan masuk satu tombol di HP", async () => {
  await mount(<SaringHp testId="uji"><i data-testid="isi-saring" /></SaringHp>);
  expect(q("uji")).toBeNull();
  expect(q("isi-saring")).not.toBeNull();
});

test("tombol Saring di HP menyebut jumlah saringan yang dipakai dan bisa mengosongkannya", async () => {
  layar(true);
  const kosongkan = jest.fn();
  await mount(<SaringHp testId="uji" aktif={2} onReset={kosongkan}><i data-testid="isi-saring" /></SaringHp>);
  expect(q("uji").textContent).toBe("Saring (2)");
  expect(q("isi-saring")).toBeNull();
  await klik("uji");
  expect(q("isi-saring")).not.toBeNull();
  await klik("uji-hapus");
  expect(kosongkan).toHaveBeenCalledTimes(1);
  expect(q("isi-saring")).toBeNull();
});

test("daftar nilai menulis angka 0, bukan tanda kosong", async () => {
  await mount(<DaftarNilai isi={[["Diterima", 0, "nol"], ["Gudang", "", "kosong"]]} />);
  expect(q("nol").textContent).toBe("0");
  expect(q("kosong").textContent).toBe("—");
});

test("impor barang pemasok: tombol impor baru ada sesudah berkas diperiksa", async () => {
  mockApi.post.mockResolvedValueOnce({ data: { dry_run: true, total: 2, valid: 1, invalid: 1, will_create: 1, will_update: 0, errors: [{ row: 3, supplier_sku: "X-1", error: "barang tidak ditemukan" }], preview: [] } });
  await mount(<SupplierItemImportModal suppliers={[{ id: "s1", name: "Pemasok A" }]} selectedEntity="all" onClose={() => {}} />);
  expect(q("import-commit-button")).toBeNull();
  await klik("import-preview-button");
  expect(mockApi.post).not.toHaveBeenCalled();            // pemasok belum dipilih
  await isi(q("import-supplier"), "s1");
  await klik("import-mode-paste");
  await isi(q("import-csv-text"), "supplier_sku,sku\nA,B");
  await klik("import-preview-button");
  expect(mockApi.post.mock.calls[0][1]).toMatchObject({ supplier_id: "s1", dry_run: true });
  expect(q("import-error-0").textContent).toContain("barang tidak ditemukan");
  expect(q("import-commit-button").textContent).toContain("Impor 1 baris");
  mockApi.post.mockResolvedValueOnce({ data: { dry_run: false, created: 1, updated: 0, valid: 1, errors: [], preview: [] } });
  await klik("import-commit-button");
  expect(mockApi.post.mock.calls[1][1]).toMatchObject({ dry_run: false });
  expect(q("import-effect").textContent).toContain("1 barang baru");
  expect(q("import-commit-button")).toBeNull();           // sudah diimpor, tidak bisa ditekan dua kali
});

const desain = {
  id: "d1", code: "INT-001", status: "draft", version: 2,
  versions: [{ version: 1, by: "Intan", at: "2026-11-01T01:00:00+00:00" }, { version: 2, by: "Intan", at: "2026-11-02T01:00:00+00:00", revision_note: "Warna dasar digelapkan" }],
  files: [
    { id: "f1", filename: "lama.png", content_type: "image/png", kind: "artwork", version: 1 },
    { id: "f2", filename: "baru.png", content_type: "image/png", kind: "artwork", version: 2 },
    { id: "f3", filename: "contoh.png", content_type: "image/png", kind: "reference", version: 1 },
  ],
};

test("ronde desain: yang terbaru di atas, komentar revisi menempel di ronde yang direvisi", async () => {
  await mount(<RoundsTimeline design={desain} canEdit />);
  expect(semua("design-round-block-").map((e) => e.dataset.testid)).toEqual(["design-round-block-2", "design-round-block-1"]);
  expect(q("design-round-comment-1").textContent).toContain("Warna dasar digelapkan");
  expect(q("design-file-delete-f2")).not.toBeNull();
  expect(q("design-file-delete-f1")).toBeNull();          // berkas ronde yang sudah lewat tidak bisa dihapus
});

test("hapus berkas desain menunggu kepastian", async () => {
  const selesai = jest.fn();
  await mount(<FilesPanel design={desain} kind="reference" canEdit onDone={selesai} onError={() => {}} />);
  mockTanya.mockResolvedValueOnce(false);
  await klik("design-file-delete-f3");
  expect(mockApi.delete).not.toHaveBeenCalled();
  mockTanya.mockResolvedValueOnce(true);
  mockApi.delete.mockResolvedValueOnce({ data: {} });
  await klik("design-file-delete-f3");
  expect(mockApi.delete.mock.calls[0][0]).toBe("/api/design-gallery/d1/files/f3");
  expect(selesai).toHaveBeenCalled();
});

test("riwayat revisi PO: revisi terbaru terbuka, nilai lama dan baru tetap terbaca", async () => {
  await mount(<POVersionHistory amendments={[
    { version: 2, reason: "Jumlah turun", amended_by: "Budi", changes: [{ field: "item_qty", label: "Jumlah katun", from: 1000, to: 600 }], snapshot_before: { supplier_name: "PT A", items: [{}], grand_total: 1000 } },
    { version: 3, reason: "Harga naik", amended_by: "Budi", changes: [{ field: "item_price", label: "Harga katun", from: 1000, to: 2000 }], snapshot_before: {} },
  ]} />);
  const [atas, bawah] = semua("po-amendment-").filter((e) => e.tagName === "LI");
  expect(atas.dataset.testid).toBe("po-amendment-3");
  expect(atas.querySelector("details").open).toBe(true);
  expect(bawah.querySelector("details").open).toBe(false);
  expect(q("po-amendment-3-change-0").textContent).toMatch(/Rp\s?1\.000.*Rp\s?2\.000/);
  expect(q("po-amendment-2-change-0").textContent).toContain("1.000 → 600");
});

test("barang datang kurang: keputusan baru dikirim sesudah alasannya diisi, dan samakan PO membuka revisi", async () => {
  const tugas = { id: "t1", product_name: "Katun", short_qty: 12, ordered_qty: 120, received_qty: 108, unit: "yard", status: "open" };
  mockApi.get.mockResolvedValue({ data: [tugas] });
  const revisi = jest.fn();
  await mount(<POVarianceTasksPanel po={{ id: "po1" }} onAmend={revisi} />);
  expect(q("po-variance-task-t1").textContent).toMatch(/kurang 12 yard/);
  mockAlasan.mockResolvedValueOnce(null);
  await klik("po-variance-decide-wait-t1");
  expect(mockApi.post).not.toHaveBeenCalled();
  mockAlasan.mockResolvedValueOnce("Sisanya batal dikirim");
  mockApi.post.mockResolvedValueOnce({ data: {} });
  await klik("po-variance-decide-amend-t1");
  expect(mockApi.post.mock.calls[0]).toEqual(["/api/po-variance-tasks/t1/decide", { decision: "amend", reason: "Sisanya batal dikirim" }]);
  expect(revisi).toHaveBeenCalledWith({ id: "po1" });
});

test("permintaan yang baru dijadikan PO: bagian pemenuhan ikut dimuat ulang", async () => {
  mockApi.get.mockResolvedValue({ data: { lines: [] } });
  const pr = { id: "pr1", status: "approved" };
  await mount(<PrSourcingPanel pr={pr} suppliers={[]} warehouses={[]} />);
  const awal = mockApi.get.mock.calls.length;
  await act(async () => { roots[roots.length - 1].render(<PrSourcingPanel pr={{ ...pr, status: "converted", po_number: "PO-1" }} suppliers={[]} warehouses={[]} />); });
  await tunggu();
  expect(mockApi.get.mock.calls.length).toBeGreaterThan(awal);
});

const IZIN = { role: "admin", permissions: { supplier_contract: ["view", "update"], supplier_item: ["view", "update"], process_recipe: ["view", "update"] } };
test.each([
  ["kontrak harga", ContractsView, "/api/supplier-contracts", "contract-row-x1", "contract-detail", { contract_number: "SCT-1", contract_type: "purchase", partner_name: "PT A", tariff_rate: 100 }],
  ["barang pemasok", SupplierItemsView, "/api/supplier-items", "supplier-item-row-x1", "supplier-item-detail", { supplier_sku: "TX-1", supplier_item_name: "Katun", conversion_factor: 1 }],
  ["resep proses", ProcessRecipesView, "/api/process-recipes", "recipe-row-x1", "recipe-detail", { name: "Tenun 30s", process_type: "weaving" }],
])("klik baris %s membuka jendela rinciannya", async (_, Layar, url, baris, jendela, isiBaris) => {
  mockApi.get.mockImplementation((u) => Promise.resolve({ data: u === url
    ? { items: [{ id: "x1", status: "active", entity_id: "ent_ksc", ...isiBaris }], total: 1, page: 1, page_size: 20, has_more: false, by_status: { active: 1 } } : [] }));
  await mount(<Layar currentUser={IZIN} selectedEntity="ent_ksc" />);
  expect(q(jendela)).toBeNull();
  await klik(baris);
  expect(q(jendela)).not.toBeNull();
});

test("PO telat: lewat janji pemasok dan belum lengkap diterima, termasuk yang sedang diterima di gudang", () => {
  const po = (status, tanggal = "2020-01-01") => ({ status, expected_delivery_date: tanggal });
  expect(["pending", "receiving", "partial"].map((s) => !!lateState(po(s)))).toEqual([true, true, true]);
  expect(["waiting_approval", "completed", "closed_short", "cancelled"].map((s) => lateState(po(s)))).toEqual([null, null, null, null]);
  expect(lateState(po("pending", "2999-01-01"))).toBeNull();
});

test("warna labdip: nama saja belum cukup; kode Pantone atau pemilih warna cukup, tanpa Pantone pun boleh", async () => {
  const simpan = jest.fn();
  await mount(<SampleColorModal sample={{ number: "SMP-1", color_target: { note: "Ikut contoh" } }} onClose={() => {}} onConfirm={simpan} />);
  const tulis = (id, nilai) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q(id), nilai);
    q(id).dispatchEvent(new Event("input", { bubbles: true }));
  });
  await tulis("sample-color-teks", "Navy");
  expect(q("sample-color-modal-submit").disabled).toBe(true);
  await tulis("sample-color-hex", "#1144aa");
  await klik("sample-color-modal-submit");
  expect(simpan).toHaveBeenLastCalledWith({ name: "Navy", pantone_code: "", hex: "#1144AA", note: "Ikut contoh" });
  await tulis("sample-color-teks", "Navy 19-4052 TCX");
  await klik("sample-color-modal-submit");
  expect(simpan).toHaveBeenLastCalledWith({ name: "Navy", pantone_code: "19-4052 TCX", hex: "#1144AA", note: "Ikut contoh" });
});
