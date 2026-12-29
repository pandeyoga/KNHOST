// Paket A + B (20 Des 2026) — dialog konfirmasi "Cetak label RFID" + panel progres + tombol dokumen.
// Kerangka mount sama dengan `gateMonitorPerangkat.test.js` (axios & liveClient tiruan).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PrintRfidDialog, { PrintRfidButton } from "../PrintRfidDialog";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
import PendingCutsPanel from "../../wms/PendingCutsPanel";
import { c5StepText, progressOf, queueText } from "../printerLabels";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askReason: () => Promise.resolve("connector PC mati"),
  askConfirm: () => Promise.resolve(true) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ok = (data) => Promise.resolve({ data, headers: {} });
const LAYOUT = { width_dots: 827, height_dots: 260, width_mm: 70, height_mm: 22, dpi: 300, rfid: true, elements: [] };
const PREVIEW = {
  kind: "rfid_tag", source: "po:po1", source_label: "PO-2026-0456", requested: 3, missing: [], blocked: null,
  rows: [
    { roll_id: "r1", roll_no: "RL-001", action: "new_epc", code: "tanpa_tag", product_name: "LILYSA", qty: 52.5, unit: "yard", lot: "Lot 7" },
    { roll_id: "r2", roll_no: "RL-002", action: "skip", code: "chip_terbukti", reason: "Chip sudah terbukti" },
    { roll_id: "r3", roll_no: "RL-003", action: "write_epc", code: "tag_belum_chip", epc_tail: "A316E9", product_name: "LILYSA", qty: 50, unit: "yard", lot: "Lot 7" },
  ],
  print_roll_ids: ["r1", "r3"], print_count: 2, new_epc: 1, write_epc: 1,
  skipped: [{ roll_id: "r2", roll_no: "RL-002", code: "chip_terbukti", reason: "Chip sudah terbukti" }],
  skip_groups: [{ code: "chip_terbukti", label: "Chip sudah terbukti", count: 1, roll_nos: ["RL-002"],
    reason: "Chip sudah terbukti: label RFID pernah terkonfirmasi tercetak (PJ00012) — Label rusak/hilang → Ganti tag (EPC baru)." }],
  warehouse: { id: "wh1", name: "Rancamalang Gudang Woven", code: "RCM-WOVEN" },
  printer: { state: "offline", warning: "Connector printer tidak aktif (terakhir terlihat 2026-12-17 08:00 UTC) — label menunggu sampai connector di PC gudang menyala.",
    printers: [{ id: "p1", name: "CP30EN-RCM-WOVEN-1", online: false, printer_state: "ready", last_heartbeat: null }] },
  queue: { ahead_jobs: 1, ahead_labels: 6 },
  note: "EPC baru dibuat sistem saat job dibuat lalu DITULIS ke chip oleh printer; chip dibaca balik (^HV).",
  can_create: true,
  label_preview: { roll_no: "RL-001", layout: LAYOUT, dpi: 300, printer_name: "CP30EN-RCM-WOVEN-1", epc_pending: true },
};
const JOB = {
  id: "rpj1", job_number: "PJ00052", kind: "rfid_tag", item_count: 2, status: "printing", source_label: "PO-2026-0456",
  counts: { pending: 0, started: 1, confirmed: 1, failed: 0, unknown: 0, follow_up: 0, cancelled: 0 },
  items: [{ item_id: "i1", seq: 1, roll_no: "RL-001", status: "confirmed" }, { item_id: "i2", seq: 2, roll_no: "RL-003", status: "started" }],
  printer: { state: "ready", warning: "" }, now_printing: { item_id: "i2", seq: 2, roll_no: "RL-003" },
  manual_mark: { allowed: false, permission: "approve" },
};

let mounted = [];
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  mounted.push({ host, root });
  return host;
}
const $ = (tid) => document.querySelector(`[data-testid="${tid}"]`);

beforeAll(() => { Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" }); });
beforeAll(() => { Element.prototype.scrollIntoView = () => {}; });   // jsdom tidak punya (ErrorNotice memakainya)
beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  setAccessContext({ role: "admin" });
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  setAccessContext(null);
});

test("progres, antrean & langkah C5 (murni)", () => {
  expect(progressOf(JOB)).toMatchObject({ total: 2, done: 1, failed: 0, follow: 0, pct: 50,
    text: "1 dari 2 tercetak" });
  expect(progressOf({ item_count: 3, counts: { confirmed: 1, cancelled: 1 } }).total).toBe(2);
  expect(queueText({ ahead_jobs: 1, ahead_labels: 6 })).toBe("1 cetakan di depan, 6 label lagi sebelum giliran ini");
  expect(queueText({ ahead_jobs: 0, ahead_labels: 0 })).toBe("Giliran berikutnya");
  expect(c5StepText({ job_number: "PJ00052", source_label: "PO-1", verify_open: { read: 3, expected: 45 } }))
    .toBe('Tempel label sesuai urutan (#1, #2, …), lalu di C5 buka Cek label cetak dan pilih "PJ00052, PO-1". Sudah terbaca 3 dari 45.');
});

test("dialog konfirmasi: ringkasan, printer, roll dilewati, pratinjau → Cetak → panel progres", async () => {
  mockPost.mockImplementation((url) => (url === "/api/rfid/print-jobs/preview" ? ok(PREVIEW)
    : ok({ ...JOB, status: "queued" })));
  mockGet.mockImplementation(() => ok(JOB));
  const onCreated = jest.fn();
  await mount(<PrintRfidDialog source="po:po1" onClose={() => {}} onCreated={onCreated} />);
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: [], source: "po:po1" });
  expect($("print-rfid-dialog").textContent).toContain("PO-2026-0456");
  expect($("print-rfid-warehouse").textContent).toBe("Rancamalang Gudang Woven (RCM-WOVEN)");
  expect($("print-rfid-printer-state").textContent).toContain("PC printer terputus");
  expect($("print-rfid-printer-warning").textContent).toContain("label menunggu");
  expect($("print-rfid-queue").textContent).toBe("1 cetakan di depan, 6 label");
  expect($("print-rfid-summary").textContent).toContain("3 roll, 2 label RFID akan dicetak");
  expect($("print-rfid-summary").textContent).toContain("1 kode tag baru, 1 kode tag yang sudah ada");
  expect($("print-rfid-skip-chip_terbukti").textContent).toContain("RL-002");
  expect($("print-rfid-skip-chip_terbukti").textContent).toContain("Ganti tag");
  expect($("print-rfid-label-preview").textContent).toContain("300 dpi");
  expect($("print-rfid-note").textContent).toContain("DITULIS ke chip");
  await act(async () => { $("print-rfid-order-toggle").click(); });
  expect([...$("print-rfid-order").querySelectorAll("li")].map((li) => li.textContent.slice(0, 7)))
    .toEqual(["1RL-001", "2RL-003"]);                                   // urutan cetak = urutan dokumen, tanpa yang dilewati
  const btn = $("print-rfid-confirm-btn");
  expect(btn.textContent).toContain("Cetak 2 label RFID");
  await act(async () => { btn.click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs", { roll_ids: ["r1", "r3"], kind: "rfid_tag", source: "po:po1" });
  expect(onCreated).toHaveBeenCalled();
  expect($("print-rfid-progress")).not.toBeNull();                     // dialog berganti menjadi panel progres
  expect($("print-job-progress-counts").textContent).toBe("1 dari 2 tercetak");
  expect($("print-job-progress-now").textContent).toBe("Sedang dicetak: #2 RL-003");
  expect($("print-job-progress-source").textContent).toBe("PO-2026-0456");
  expect($("print-item-seq-i1").textContent).toBe("1");
});

test("tidak bisa dibuat (lintas gudang / semua dilewati) → tombol mati + alasan", async () => {
  mockPost.mockImplementation(() => ok({ ...PREVIEW, can_create: false, print_count: 0, print_roll_ids: [],
    blocked: "Roll berada di lebih dari satu gudang — satu job = satu gudang. Pilih per gudang." }));
  await mount(<PrintRfidDialog rollIds={["r1", "r9"]} onClose={() => {}} />);
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: ["r1", "r9"], source: "" });
  expect($("print-rfid-blocked").textContent).toContain("Pilih per gudang");
  expect($("print-rfid-confirm-btn").disabled).toBe(true);
});

test("tombol dokumen: tautan job terakhir dokumen; tersembunyi tanpa izin pindai gudang", async () => {
  mockGet.mockImplementation((url) => (url === "/api/rfid/print-jobs" ? ok({ jobs: [JOB] }) : ok(JOB)));
  await mount(<PrintRfidButton source="lot:lot1" testId="lot-print-rfid" />);
  expect(mockGet).toHaveBeenCalledWith("/api/rfid/print-jobs", { params: { source: "lot:lot1", kind: "rfid_tag", limit: 1 } });
  expect($("lot-print-rfid").textContent).toContain("Cetak label RFID");
  expect($("lot-print-rfid-last").textContent).toBe("Label RFID: PJ00052, 1 dari 2");
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  setAccessContext({ role: "staff_gudang", permissions: { wms: ["view"] } });
  await mount(<PrintRfidButton source="lot:lot1" testId="lot-print-rfid" />);
  expect($("lot-print-rfid")).toBeNull();
});

test("review I-2 — dokumen terpotong: dialog menyebut N dari total + roll lain yang disaring", async () => {
  mockPost.mockImplementation(() => ok({ ...PREVIEW, requested: 500, total: 1200, truncated: true, doc_rolls: 1700,
    labelled: 450, in_queue: 50 }));
  await mount(<PrintRfidDialog source="reg:s1" onClose={() => {}} />);
  expect($("print-rfid-truncated").textContent).toContain("500 dari 1200 roll");
  expect($("print-rfid-doc-rest").textContent).toContain("450 roll sudah berlabel RFID");
  expect($("print-rfid-doc-rest").textContent).toContain("50 masih di antrean cetak");
});

test("review I-4 — Tandai Tercetak ditolak 409 berdetail objek: pesan teks, layar tidak runtuh", async () => {
  const JOBQ = { ...JOB, status: "queued", kind: "rfid_tag", items: [{ item_id: "i1", seq: 1, roll_id: "r1", roll_no: "RL-001",
    status: "pending", epc: "E2AA" }], manual_mark: { allowed: true, permission: "approve", reason: "" }, counts: { pending: 1 } };
  mockGet.mockImplementation((url) => {
    if (url === "/api/rfid/untagged-rolls") return ok({ rolls: [], total: 0 });
    if (url === "/api/rfid/print-candidates") return ok({ rolls: [], truncated: true, limit: 500 });
    if (url === "/api/rfid/print-jobs") return ok({ jobs: [JOBQ], total: 1 });
    return ok(JOBQ);
  });
  mockPost.mockImplementation(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "PRINTER_ACTIVE", message: "Printer RFID gudang ini aktif — biarkan printer mencetak." } } } }));
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await act(async () => { $("rfid-job-rpj1").click(); });
  await flush();
  await act(async () => { $("rfid-job-menu").click(); });
  await flush();
  await act(async () => { $("rfid-job-printed").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/rpj1/mark-printed", { reason: "connector PC mati" });
  // GALAT-JENDELA — di jendela cetakannya, bukan di bilah halaman yang tertutup jendela itu.
  expect($("rfid-job-detail-modal").contains($("rfid-job-detail-modal-error"))).toBe(true);
  expect($("rfid-job-detail-modal-error").textContent).toBe("Printer RFID gudang ini aktif — biarkan printer mencetak.");
  expect($("rfid-print-panel")).not.toBeNull();
});

test("review N-6 — dokumen melewati batas pindai: dialog memberi tanda", async () => {
  mockPost.mockImplementation(() => ok({ ...PREVIEW, scan_capped: true, scan_cap: 20000 }));
  await mount(<PrintRfidDialog source="reg:besar" onClose={() => {}} />);
  expect($("print-rfid-scan-capped").textContent).toContain("20000");
});

test("review N-5 — layar potong: tautan job terakhir per baris anak = job yang memuat roll itu", async () => {
  const JOBA = { id: "rpjA", job_number: "PJ00051", source: "cut:P", kind: "rfid_tag", item_count: 1,
    counts: { confirmed: 1 }, items: [{ roll_id: "kidA" }] };
  mockGet.mockImplementation((url, cfg) => {
    if (url === "/api/inventory/pending-cuts") return ok({ items: [] });
    if (url === "/api/inventory/cut-children-unverified") return ok({ items: [
      { id: "kidA", roll_no: "RL-A", parent_roll_id: "P", parent_roll_no: "RL-P", length_remaining: 5, unit: "yard" },
      { id: "kidB", roll_no: "RL-B", parent_roll_id: "P", parent_roll_no: "RL-P", length_remaining: 5, unit: "yard" }] });
    if (url === "/api/rfid/print-jobs") return ok({ jobs: [JOBA], total: 1 });
    return ok({});
  });
  await mount(<PendingCutsPanel whId="" />);
  const calls = mockGet.mock.calls.filter(([u]) => u === "/api/rfid/print-jobs");
  expect(calls.length).toBe(1);                                         // satu kueri untuk semua tombol layar
  expect(calls[0][1].params.source_in).toBe("cut:P");
  expect($("cut-print-rfid-kidA-last").textContent).toBe("Label RFID: PJ00051, 1 dari 1");
  expect($("cut-print-rfid-kidB-last")).toBeNull();                     // job saudara tidak ditempelkan ke roll lain
});

test("KODE Task 8 — roll berlabel kode lama: dialog menyebut GANTI TAG (EPC baru, label lama dicabut), bukan label teks", async () => {
  const ganti = { roll_id: "r4", roll_no: "RL-004", action: "retag", code: "kode_berubah", epc_tail: "B2C3D4",
    product_name: "KAIN BARU", qty: 40, unit: "yard", lot: "Lot 2" };
  mockPost.mockImplementation(() => ok({ ...PREVIEW, rows: [...PREVIEW.rows, ganti], print_roll_ids: ["r1", "r3", "r4"],
    print_count: 3, retag: 1 }));
  await mount(<PrintRfidDialog rollIds={["r1", "r2", "r3", "r4"]} onClose={() => {}} />);
  expect($("print-rfid-retag").textContent).toContain("1 roll ganti tag karena kode produknya diganti (label lama dicabut)");
  expect($("print-rfid-text-reprint")).toBeNull();
  await act(async () => { $("print-rfid-order-toggle").click(); });
  expect($("print-rfid-order").textContent).toContain("Ganti tag, lama …B2C3D4");
  expect($("print-rfid-confirm-btn").disabled).toBe(false);
  expect($("print-rfid-retag-form")).toBeNull();                       // alasan hanya di dialog Ganti tag massal
});
