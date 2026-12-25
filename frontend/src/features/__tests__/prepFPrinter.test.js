// PREP-F — antrean printer label RFID (CP30EN): kesehatan connector ≠ printer, tindak lanjut hasil tidak pasti
// (izin approve, bukti C72 untuk sukses RFID, alasan wajib), cetak ulang teks vs ganti tag, pratinjau 70 × 22 mm,
// daftar berhalaman bisa diunduh, status job/label berbahasa Indonesia.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import PrinterQueuePanel, { PrintJobDetail } from "../rfid/PrinterQueuePanel";
import LabelPreview from "../rfid/LabelPreview";
import { PrinterProfileModal, RollTagActionModal } from "../rfid/PrinterModals";
import {
  actionsFor, cancellableItems, capabilityText, evidenceRequired, jobProgress, printerHealth, JOB_STATUS, ITEM_STATUS,
} from "../rfid/printerLabels";

jest.mock("../../services/apiClient", () => {
  const fn = { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() };
  return { __esModule: true, default: fn, API: "/api" };
});
jest.mock("../../config/roles", () => ({ canCurrent: jest.fn(() => true) }));
jest.mock("../../components/KNSelect", () => {
  const Sel = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value} onChange={(e) => onValueChange?.(e.target.value)}>
      {options.map((o) => <option key={`${o.value}`} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: Sel, KNSelect: Sel };
});
const axios = require("../../services/apiClient").default;
const roles = require("../../config/roles");

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let host; let root;
async function mount(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
}
beforeEach(() => { roles.canCurrent.mockImplementation(() => true); });
afterEach(async () => {
  if (root) await act(async () => { root.unmount(); });
  host?.remove(); root = null;
  document.body.innerHTML = "";
  jest.clearAllMocks();
});
const $ = (sel) => document.body.querySelector(sel);
const click = async (el) => { await act(async () => { el.click(); }); await flush(); };
const typeText = async (el, value) => {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
const choose = async (el, value) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
};

const JOBS = [
  { id: "j1", job_number: "PJ-0001", kind: "rfid_tag", status: "needs_review", item_count: 10, warehouse_name: "RCM Woven",
    counts: { confirmed: 7, failed: 2, unknown: 1, pending: 0, started: 0 }, review_open: 3, created_at: "2026-11-09T02:00:00Z",
    created_by: "Admin", lease: null, printed_by_device: "rdev1" },
  { id: "j2", job_number: "PJ-0002", kind: "rfid_tag", status: "printing", item_count: 2, warehouse_name: "RCM Woven",
    counts: { confirmed: 1, pending: 1 }, created_at: "2026-11-09T03:00:00Z", created_by: "Admin",
    lease: { device_name: "CP30EN-1", expires_at: "2999-01-01T00:00:00Z" }, lease_live: true },
];
const FOLLOW = [
  { job_id: "j1", job_number: "PJ-0001", kind: "rfid_tag", item_id: "i3", roll_no: "R-003", epc: "E200000000000000AABBCCDD",
    reason: "unknown", print_status: "unknown", encode_status: "unknown", warehouse_name: "RCM Woven",
    started_at: "2026-11-09T02:01:00Z", evidence: { detail: "timeout" } },
  { job_id: "j1", job_number: "PJ-0001", kind: "rfid_tag", item_id: "i4", roll_no: "R-004", epc: "E200000000000000AABBCCEE",
    reason: "failed", print_status: "failed", encode_status: "confirmed", chip_written: true, warehouse_name: "RCM Woven" },
];
const STATUS = { warehouses: [{ warehouse_id: "wh1", warehouse_name: "RCM Woven", printers: [
  { id: "rdev1", name: "CP30EN-1", online: true, last_heartbeat: new Date().toISOString(), printer_state: "paper_out",
    printer_ready: false, printer_checked_at: new Date().toISOString(), connector: { version: "0.1.0", host: "PC-GDG",
      ledger: { pending_results: 2 } }, connector_conflict: null }] }] };

function mockApi() {
  axios.get.mockImplementation((url) => {
    if (url.endsWith("/rfid/printers/queue")) return Promise.resolve({ data: { jobs: JOBS } });
    if (url.endsWith("/rfid/printers/follow-up")) return Promise.resolve({ data: { items: FOLLOW } });
    if (url.endsWith("/rfid/printer-status")) return Promise.resolve({ data: STATUS });
    if (url.endsWith("/rfid/print-jobs/j1")) return Promise.resolve({ data: { ...JOBS[0], items: [
      { item_id: "i1", roll_no: "R-001", epc: "E2000000000000000000AA01", status: "confirmed", print_status: "confirmed",
        encode_status: "confirmed", evidence: { source: "printer_readback" } },
      { item_id: "i3", roll_no: "R-003", epc: "E200000000000000AABBCCDD", status: "unknown", print_status: "unknown",
        encode_status: "unknown", evidence: { source: "connector_recovery", detail: "Connector berhenti" } }] } });
    return Promise.reject(new Error(`tak terduga ${url}`));
  });
  axios.post.mockResolvedValue({ data: { status: "confirmed" } });
}

// Pola UI 16 Nov — saringan chip kini dropdown (FilterSelect); pilih nilai seperti pengguna memilih opsi.
async function pilih(el, v) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await act(async () => {}); await act(async () => {});
}

test("label status & aturan tindakan sama dengan server", () => {
  expect(JOB_STATUS.needs_review[1]).toBe("Perlu Ditinjau");
  expect(ITEM_STATUS.unknown[1]).toBe("Tidak pasti");
  expect(actionsFor({ reason: "failed" })).toEqual(["reprint", "close"]);
  expect(actionsFor({ reason: "unknown" })).toEqual(["confirm_success", "confirm_failed", "reprint"]);
  expect(evidenceRequired("rfid_tag", "confirm_success")).toBe("c72_scan");
  expect(evidenceRequired("qr_label", "confirm_success")).toBeNull();
  expect(jobProgress(JOBS[0])).toBe("7 tercetak, 2 gagal, 1 tidak pasti");
  const h = printerHealth(STATUS.warehouses[0].printers[0]);
  expect(h.connector[1]).toBe("PC printer tersambung");
  expect(h.printer[1]).toBe("Kertas habis");
});

test("panel: connector aktif TERPISAH dari status printer; tindak lanjut & job; unduh CSV tersedia", async () => {
  mockApi();
  await mount(<PrinterQueuePanel whId="wh1" />);
  const health = $("[data-testid='printer-health-rdev1']").textContent;
  expect(health).toContain("PC printer tersambung");
  expect(health).toContain("Kertas habis");
  expect(health).toContain("2 hasil menunggu terkirim");
  const fu = $("[data-testid='printer-follow-up']").textContent;
  expect(fu).toContain("Hasil tidak pasti");
  expect(fu).toContain("chip sudah tertulis");
  expect($("[data-testid='printer-follow-up-pager-export']")).not.toBeNull();
  expect($("[data-testid='printer-jobs-pager-export']")).not.toBeNull();
  expect($("[data-testid='printer-job-j2']")).not.toBeNull();         // saringan bawaan: sedang berjalan
  expect($("[data-testid='printer-job-j1']")).toBeNull();
  await pilih($("[data-testid='printer-jobs-filter']"), "review");
  expect($("[data-testid='printer-job-j1']").textContent).toContain("Perlu Ditinjau");
  expect($("[data-testid='printer-queue-panel']").textContent).not.toMatch(/needs_review|stale_started|confirm_success/);
  expect(axios.get).toHaveBeenCalledWith("/api/rfid/printers/follow-up", { params: { warehouse_id: "wh1" } });
});

test("tinjau hasil tidak pasti: sukses RFID wajib bukti C72 + alasan, lalu POST ke endpoint resolve", async () => {
  mockApi();
  await mount(<PrinterQueuePanel whId="wh1" />);
  await click($("[data-testid='printer-follow-up-resolve-i3']"));
  const ev = $("[data-testid='print-resolve-evidence']");
  expect([...ev.options].map((o) => o.value)).toEqual(["c72_scan"]);  // dipaksa bukti baca EPC
  expect($("[data-testid='print-resolve-submit']").disabled).toBe(true);
  await typeText($("[data-testid='print-resolve-note']"), "C72 membaca EPC di meja");
  await click($("[data-testid='print-resolve-submit']"));
  expect(axios.post).toHaveBeenCalledWith("/api/rfid/print-jobs/j1/items/i3/resolve",
    { action: "confirm_success", note: "C72 membaca EPC di meja", evidence_type: "c72_scan", evidence_ref: "" });
});

test("item gagal: pilihan cetak ulang (EPC baru) / tutup; peringatan chip tertulis", async () => {
  mockApi();
  await mount(<PrinterQueuePanel whId="wh1" />);
  await click($("[data-testid='printer-follow-up-resolve-i4']"));
  expect([...$("[data-testid='print-resolve-action']").options].map((o) => o.value)).toEqual(["reprint", "close"]);
  expect($("[data-testid='print-resolve-chip-written']").textContent).toContain("dimusnahkan");
  expect($("[data-testid='print-resolve-hint']").textContent).toContain("kode tag baru");
});

test("tanpa izin approve: tombol Tinjau disembunyikan, ada petunjuk", async () => {
  roles.canCurrent.mockImplementation((m, a) => !(m === "wms" && a === "approve"));
  mockApi();
  await mount(<PrinterQueuePanel whId="wh1" />);
  expect($("[data-testid='printer-follow-up-resolve-i3']")).toBeNull();
  expect($("[data-testid='printer-follow-up-noperm']").textContent).toContain("izin persetujuan");
});

test("rincian job: tiga dimensi (job · printer · verifikasi C72) dan bukti per label", async () => {
  mockApi();
  await mount(<PrinterQueuePanel whId="wh1" />);
  await pilih($("[data-testid='printer-jobs-filter']"), "review");
  await click($("[data-testid='printer-job-j1']"));
  const dims = $("[data-testid='print-job-dims']").textContent;
  expect(dims).toContain("Perlu Ditinjau");
  expect(dims).toContain("Belum diverifikasi");
  const row = $("[data-testid='print-item-i3']").textContent;
  expect(row).toContain("Tidak pasti");
  expect(row).toContain("Dipulihkan PC printer");
  expect($("[data-testid='print-item-resolve-i3']")).not.toBeNull();
  expect($("[data-testid='print-item-resolve-i1']")).toBeNull();
});

test("ganti tag vs cetak ulang teks: endpoint berbeda, alasan wajib, ganti tag butuh approve", async () => {
  axios.post.mockResolvedValue({ data: { job: { job_number: "PJ-0009" }, new_tag: { epc: "E2NEW" }, old_tag: { epc: "E2OLD" } } });
  await mount(<RollTagActionModal roll={{ roll_id: "r1", roll_no: "R-001", epc: "E2OLD" }} mode="replace" />);
  expect($("[data-testid='roll-tag-action-mode']").value).toBe("replace");
  expect($("[data-testid='roll-tag-action-submit']").disabled).toBe(true);
  await typeText($("[data-testid='roll-tag-action-note']"), "tag sobek kena forklift");
  await click($("[data-testid='roll-tag-action-submit']"));
  expect(axios.post).toHaveBeenCalledWith("/api/rfid/rolls/r1/replace-tag", { reason_code: "damaged", note: "tag sobek kena forklift" });
  expect($("[data-testid='roll-tag-action-result']").textContent).toContain("E2OLD berlaku sampai label baru tercetak");   // G1-B — aturan pemilik 23 Des
  await act(async () => { root.unmount(); }); root = null; document.body.innerHTML = "";
  roles.canCurrent.mockImplementation((m, a) => !(m === "wms" && a === "approve"));
  // KODE Task 8 (R-T8a) — cetak ulang label roll ber-tag = ganti tag: jawaban job EPC baru + EPC lama yang dipensiunkan
  axios.post.mockResolvedValue({ data: { job_number: "PJ-0010", items: [{ epc: "E2000000000000000000BEEF" }],
    replaced: [{ old_epc: "E2000000000000000000D1D1" }] } });
  await mount(<RollTagActionModal roll={{ roll_id: "r1", roll_no: "R-001", epc: "E2OLD" }} mode="replace" />);
  const opts = [...$("[data-testid='roll-tag-action-mode']").options].map((o) => o.value);
  expect(opts).toEqual(["reprint"]);                                  // tanpa approve: hanya cetak ulang label
  await choose($("[data-testid='roll-tag-action-reason']"), "text_lost");
  await typeText($("[data-testid='roll-tag-action-note']"), "label teks hilang");
  await click($("[data-testid='roll-tag-action-submit']"));
  expect(axios.post).toHaveBeenCalledWith("/api/rfid/rolls/r1/reprint-label", { reason_code: "text_lost", note: "label teks hilang" });
  expect($("[data-testid='roll-tag-action-result']").textContent).toContain("ode tag baru …0000BEEF ditulis ke chip");
  expect($("[data-testid='roll-tag-action-result']").textContent).toContain("ag lama …0000D1D1 berlaku sampai label baru tercetak");
  expect($("[data-testid='roll-tag-action-hint']").textContent).toContain("kode tag baru");
});

test("pratinjau 70 × 22 mm memakai dot dari server dan menandai tulis chip", async () => {
  const layout = { width_dots: 559, height_dots: 176, width_mm: 70, height_mm: 22, dpi: 203, rfid: true,
    epc_display: "E200-0000-0000-0000-1234-5678", warnings: ["Teks terpotong agar muat: title"], elements: [
      { type: "qr", x: 8, y: 13, size: 150, mag: 6 },
      { type: "text", x: 170, y: 66, h: 26, w: 24, text: "Roll RL-0001", role: "roll_no" }] };
  await mount(<LabelPreview layout={layout} />);
  expect($("[data-testid='label-preview-caption']").textContent).toContain("70 × 22 mm · 203 dpi = 559 × 176 dot");
  expect($("[data-testid='label-preview-caption']").textContent).toContain("kode tag ditulis ke chip");
  expect($("[data-testid='label-preview-roll_no']").textContent).toBe("Roll RL-0001");
  expect($("[data-testid='label-preview-warnings']").textContent).toContain("terpotong");
});


// ─── PRN-ERP (18 Des 2026) — kesiapan CP30EN sebelum dicolok ──────────────────────────────────────────────────────
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const PROFILE = { template: "rfid_70x22", dpi: 203, label_width_mm: 70, label_height_mm: 22, offset_x_dots: 0,
  offset_y_dots: 0, label_top: 0, darkness: null, print_speed: null, rfid_position: "", rfid_tries: 1,
  rfid_error_mode: "N", void_length_dots: null, encode_report: "hv", confirm_without_readback: false,
  qr_magnification: null, media_rfid: true, orientation: "" };

function mockProfileApi() {
  axios.get.mockImplementation((url) => (url.endsWith("/rfid/printers/p1/profile")
    ? Promise.resolve({ data: { name: "CP30EN-1", profile_key: "abc123", profile: PROFILE, capabilities: ["rfid"],
      connection: {} } }) : Promise.reject(new Error(url))));
  axios.post.mockResolvedValue({ data: { layout: null, zpl: "^XA\n^FXTANPA CHIP^FS\n^XZ",
    zpl_note: "ZPL tanpa blok chip RFID (^RS/^RFW/^RFR/^HV dihapus)" } });
  axios.put.mockImplementation((url, body) => Promise.resolve({ data: { name: "CP30EN-1", profile_key: "x",
    profile: body.profile, capabilities: body.capabilities, connection: body.connection } }));
}

test("PRN — label status batal, ringkasan, kemampuan bawaan hanya RFID", () => {
  expect(JOB_STATUS.cancelled[1]).toBe("Dibatalkan");
  expect(ITEM_STATUS.cancelled[1]).toBe("Dibatalkan");
  expect(jobProgress({ counts: { confirmed: 1, cancelled: 2 } })).toBe("1 tercetak, 2 dibatalkan");
  expect(capabilityText(undefined)).toBe("Tag RFID 70 × 22 mm");
  expect(capabilityText(["rfid", "qr"])).toBe("Tag RFID 70 × 22 mm + Label QR 58 × 40 mm");
  expect(cancellableItems({ items: [{ status: "pending" }, { status: "started" }, { status: "cancelled" }] })).toHaveLength(1);
});

test("PRN B1/K5/M5/I1/M13 — profil: jenis label, tanpa 'anggap tertulis', tanpa ^RVE saja, kalibrasi ^MD/^PR/^LS", async () => {
  mockProfileApi();
  await mount(<PrinterProfileModal deviceId="p1" canConfigure />);
  await wait(350);
  expect($("[data-testid='printer-profile-cap-rfid']").checked).toBe(true);
  expect($("[data-testid='printer-profile-cap-qr']").checked).toBe(false);
  expect($("[data-testid='printer-profile-caps']").textContent).toContain("TANPA inlay");
  expect($("[data-testid='printer-profile-confirm-without']")).toBeNull();      // M5 — opsi dihapus
  expect($("[data-testid='printer-profile-chip-rule']").textContent).toContain("tidak pasti");
  const reports = [...$("[data-testid='printer-profile-report']").options].map((o) => o.value);
  expect(reports).toEqual(["hv", "hv+rv", "none"]);                              // I1 — "rv" saja tidak ada
  await choose($("[data-testid='printer-profile-orientation']"), "I");
  await typeText($("[data-testid='printer-profile-darkness']"), "6");
  await typeText($("[data-testid='printer-profile-print_speed']"), "3");
  await typeText($("[data-testid='printer-profile-label_shift_dots']"), "-10");
  await click($("[data-testid='printer-profile-cap-qr']"));
  expect(document.body.textContent).toContain("IP printer (catatan saja, PC printer memakai setelannya sendiri)");
  expect(document.body.textContent).toContain("ZPL contoh (tanpa blok chip RFID)");
  expect($("[data-testid='printer-profile-zpl-note']").textContent).toContain("tanpa blok chip");
  await click($("[data-testid='printer-profile-save']"));
  const [url, body] = axios.put.mock.calls[0];
  expect(url).toBe("/api/rfid/printers/p1/profile");
  expect(body.capabilities).toEqual(["rfid", "qr"]);
  expect(body.profile).toMatchObject({ confirm_without_readback: false, orientation: "I", darkness: 6, print_speed: 3,
    label_shift_dots: -10 });
});

test("PRN K6 — tanpa izin konfigurasi perangkat: profil hanya dilihat (izin, bukan nama peran)", async () => {
  mockProfileApi();
  await mount(<PrinterProfileModal deviceId="p1" canConfigure={false} />);
  await flush();
  expect($("[data-testid='printer-profile-readonly']").textContent).toContain("izin konfigurasi perangkat RFID");
  expect($("[data-testid='printer-profile-save']")).toBeNull();
  expect($("[data-testid='printer-profile-cap-qr']").disabled).toBe(true);
});

const JOB3 = { id: "j3", job_number: "PJ-0003", kind: "rfid_tag", status: "printing", item_count: 3,
  counts: { pending: 2, started: 1 }, lease_live: true, lease: { device_name: "CP30EN-1", expires_at: "2999-01-01T00:00:00Z" },
  items: [
    { item_id: "a1", roll_no: "R-101", epc: "E2000000000000000000A101", status: "started" },
    { item_id: "a2", roll_no: "R-102", epc: "E2000000000000000000A102", status: "pending" },
    { item_id: "a3", roll_no: "R-103", epc: "E2000000000000000000A103", status: "pending" }] };

test("PRN K-A — batalkan label menunggu: hanya label pending, alasan wajib, item pilihan dikirim", async () => {
  axios.get.mockImplementation((url) => (url.endsWith("/rfid/print-jobs/j3") ? Promise.resolve({ data: JOB3 })
    : Promise.reject(new Error(url))));
  axios.post.mockResolvedValue({ data: { cancelled: ["a3"], rejected: [], retired_epcs: ["E2000000000000000000A103"] } });
  await mount(<PrintJobDetail jobId="j3" onClose={() => {}} />);
  expect($("[data-testid='print-job-cancel']").textContent).toContain("(2)");
  await click($("[data-testid='print-job-cancel']"));
  expect($("[data-testid='print-cancel-item-a1']")).toBeNull();          // label yang sedang dicetak tidak bisa
  expect($("[data-testid='print-cancel-submit']").disabled).toBe(true);
  // G1-B (pemilik 23 Des) — tag lama tidak lagi berhenti saat label baru dibuat, jadi batal tidak membuat roll tanpa tag
  expect($("[data-testid='print-cancel-hint']").textContent).toContain("tetap memakai tag lamanya");
  await click($("[data-testid='print-cancel-item-a2']"));               // hanya a3
  await typeText($("[data-testid='print-cancel-reason']"), "salah pilih roll");
  await click($("[data-testid='print-cancel-submit']"));
  expect(axios.post).toHaveBeenCalledWith("/api/rfid/print-jobs/j3/cancel", { reason: "salah pilih roll", item_ids: ["a3"] });
  expect($("[data-testid='print-cancel-result']").textContent).toContain("1 label dibatalkan");
  expect($("[data-testid='print-cancel-result']").textContent).toContain("1 kode tag baru tidak dipakai lagi");
});

test("PRN K-A — tanpa izin persetujuan tombol batal tidak tampil", async () => {
  roles.canCurrent.mockImplementation((m, a) => !(m === "wms" && a === "approve"));
  axios.get.mockImplementation(() => Promise.resolve({ data: JOB3 }));
  await mount(<PrintJobDetail jobId="j3" onClose={() => {}} />);
  expect($("[data-testid='print-job-detail']")).not.toBeNull();
  expect($("[data-testid='print-job-cancel']")).toBeNull();
});

test("PRN P7 — Tinjau menyatakan apakah EPC sudah terbaca PERANGKAT; kartu printer menyebut jenis label", async () => {
  mockApi();
  const follow = [{ ...FOLLOW[0], device_read: null }];
  axios.get.mockImplementation((url) => {
    if (url.endsWith("/rfid/printers/follow-up")) return Promise.resolve({ data: { items: follow } });
    if (url.endsWith("/rfid/printers/queue")) return Promise.resolve({ data: { jobs: JOBS } });
    if (url.endsWith("/rfid/printer-status")) return Promise.resolve({ data: STATUS });
    return Promise.reject(new Error(url));
  });
  await mount(<PrinterQueuePanel whId="wh1" />);
  expect($("[data-testid='printer-health-caps-rdev1']").textContent).toContain("Tag RFID 70 × 22 mm");
  await click($("[data-testid='printer-follow-up-resolve-i3']"));
  expect($("[data-testid='print-resolve-device-read']").textContent).toContain("belum terbaca perangkat");
  expect($("[data-testid='print-resolve-hint']").textContent).toContain("diketik/ditempel tidak dihitung");
});

test("PRN label — judul dipotong tengah & huruf diperkecil tampil sama di pratinjau", async () => {
  const layout = { width_dots: 559, height_dots: 176, width_mm: 70, height_mm: 22, dpi: 203, rfid: true, warnings: [],
    elements: [{ type: "text", x: 146, y: 10, h: 20, w: 16, text: "CHARITY EMBRO PRINT 18398..ST 04 KHAKI A", role: "title" },
      { type: "text", x: 146, y: 98, h: 22, w: 18, text: "Lot LOT-1 | 52,5 yard", role: "lot_qty" }] };
  await mount(<LabelPreview layout={layout} />);
  const t = $("[data-testid='label-preview-title']");
  expect(t.textContent).toBe("CHARITY EMBRO PRINT 18398..ST 04 KHAKI A");
  expect(t.getAttribute("font-size")).toBe("20");
  expect($("[data-testid='label-preview-lot_qty']").textContent).toContain("52,5 yard");
});

test("PRN label 6 baris — pratinjau menggambar warna & grade (rata kanan) di baris yang sama, sesuai tata letak server", async () => {
  // Bentuk elemen = keluaran `rfid_label_template.layout` (203 dpi, data nyata CHARITY … / ST 04 BIRU).
  const layout = { width_dots: 559, height_dots: 176, width_mm: 70, height_mm: 22, dpi: 203, rfid: true, warnings: [],
    elements: [{ type: "qr", x: 8, y: 25, size: 126, mag: 6 },
      { type: "text", x: 146, y: 8, h: 22, w: 18, text: "CHARITY EMBRO PRINT 18398 / ST 04", role: "title" },
      { type: "text", x: 481, y: 39, h: 20, w: 16, text: "Grade A", role: "grade", align: "right" },
      { type: "text", x: 146, y: 39, h: 20, w: 16, text: "Warna 001 BIRU", role: "color" },
      { type: "text", x: 146, y: 64, h: 20, w: 16, text: "KSC · WP7243 · KNPRT0085-X-BIRX-XA-XX-XX", role: "codes" },
      { type: "text", x: 146, y: 89, h: 22, w: 20, text: "Roll RL-2611-000123", role: "roll_no" },
      { type: "text", x: 146, y: 116, h: 20, w: 16, text: "Lot LOT-2611-0042 | 52,5 yard", role: "lot_qty" },
      { type: "text", x: 146, y: 141, h: 20, w: 16, text: "EPC ..12345678", role: "epc" }] };
  await mount(<LabelPreview layout={layout} />);
  const g = $("[data-testid='label-preview-grade']");
  const w = $("[data-testid='label-preview-color']");
  expect(g.textContent).toBe("Grade A");
  expect(w.textContent).toBe("Warna 001 BIRU");
  expect(Number(g.getAttribute("x"))).toBeGreaterThan(Number(w.getAttribute("x")));
  expect(g.getAttribute("y")).toBe(w.getAttribute("y"));
  expect($("[data-testid='label-preview-codes']").textContent).toBe("KSC · WP7243 · KNPRT0085-X-BIRX-XA-XX-XX");
  expect($("[data-testid='label-preview-epc']").textContent).toBe("EPC ..12345678");
  expect(document.querySelectorAll("[data-testid^='label-preview-'] text, svg text").length).toBeGreaterThanOrEqual(7);
});


test("PRN M7 — job lama tanpa status/id label tetap bisa dibatalkan (semua label menunggu)", async () => {
  const lama = { id: "jL", job_number: "PJ-LAMA", kind: "rfid_tag", status: "queued", item_count: 2,
    items: [{ roll_no: "R-L1", epc: "E2000000000000000000L001" }, { roll_no: "R-L2", epc: "E2000000000000000000L002" }] };
  axios.get.mockImplementation(() => Promise.resolve({ data: lama }));
  axios.post.mockResolvedValue({ data: { cancelled: ["x1", "x2"], rejected: [], retired_epcs: [] } });
  await mount(<PrintJobDetail jobId="jL" onClose={() => {}} />);
  expect($("[data-testid='print-job-cancel']").textContent).toContain("(2)");
  await click($("[data-testid='print-job-cancel']"));
  expect($("[data-testid='print-cancel-legacy']")).not.toBeNull();
  await typeText($("[data-testid='print-cancel-reason']"), "sisa job uji UAT");
  await click($("[data-testid='print-cancel-submit']"));
  expect(axios.post).toHaveBeenCalledWith("/api/rfid/print-jobs/jL/cancel", { reason: "sisa job uji UAT", item_ids: null });
});

test("PRN M14 — antrean Label QR menampilkan peringatan bila gudang tanpa printer Label QR", () => {
  const { queuedLabelText } = require("../../utils/labelQueue");
  expect(queuedLabelText({ job_number: "PJ-9", item_count: 2 })).toBe("Antrean PJ-9: 2 label menunggu printer gudang.");
  expect(queuedLabelText({ job_number: "PJ-9", item_count: 2, printer_warning: "Belum ada printer Label QR" }))
    .toContain("Belum ada printer Label QR");
});

test("PRN I2 — sesi verifikasi web: EPC tempel hanya catatan, label ditempel ditandai 'bukan bukti'", async () => {
  const RfidPrintVerifyPanel = require("../rfid/RfidPrintVerifyPanel").default;
  const job = { id: "jv", job_number: "PJ-V", kind: "rfid_tag", status: "printed", item_count: 2, counts: { confirmed: 2 },
    items: [{ item_id: "v1", roll_id: "r1", roll_no: "R-1", epc: "E2000000000000000000V001", status: "confirmed" },
      { item_id: "v2", roll_id: "r2", roll_no: "R-2", epc: "E2000000000000000000V002", status: "confirmed" }] };
  axios.get.mockImplementation((url) => {
    if (url.endsWith("/rfid/untagged-rolls")) return Promise.resolve({ data: { rolls: [] } });
    if (url.endsWith("/rfid/print-jobs")) return Promise.resolve({ data: { jobs: [job] } });
    if (url.endsWith("/rfid/print-jobs/jv")) return Promise.resolve({ data: job });
    return Promise.reject(new Error(url));
  });
  axios.post.mockResolvedValue({ data: { id: "s1", status: "open", matched_count: 1, expected_count: 2,
    expected: job.items.map((i) => ({ epc: i.epc, item_id: i.item_id })), proof_epcs: [job.items[0].epc],
    manual_epcs: [job.items[1].epc], scanned_epcs: job.items.map((i) => i.epc), manual_only: [job.items[1].epc] } });
  await mount(<RfidPrintVerifyPanel whId="wh1" />);
  await click($("[data-testid='rfid-job-jv']"));
  await click($("[data-testid='rfid-job-verify']"));
  expect($("[data-testid='rfid-verify-proof-note']").textContent).toContain("hanya catatan");
  expect($("[data-testid='rfid-verify-send']").textContent).toContain("bukan bukti");
  expect($("[data-testid='rfid-verify-manual-v2']").textContent).toContain("bukan bukti");
  expect($("[data-testid='rfid-verify-manual-v1']")).toBeNull();          // dibaca perangkat → centang
});

test("PRN-LABEL3 — pratinjau elemen rata kanan (^FB R): angka besar, grade & asal berjangkar di tepi kanan blok", async () => {
  const { previewAnchor } = require("../rfid/printerLabels");
  // Bentuk = keluaran `rfid_label_template.layout` (300 dpi, roll RL-46609).
  const layout = { width_dots: 827, height_dots: 260, width_mm: 70, height_mm: 22, dpi: 300, rfid: true, warnings: [],
    elements: [{ type: "qr", x: 12, y: 35, size: 189, mag: 9 },
      { type: "text", x: 219, y: 12, h: 30, w: 24, text: "LOKAL", role: "origin", align: "right", block_w: 596 },
      { type: "text", x: 219, y: 12, h: 38, w: 33, text: "LILYSA", role: "title" },
      { type: "text", x: 219, y: 171, h: 83, w: 58, text: "55 yd", role: "qty_big", align: "right", block_w: 596 },
      { type: "text", x: 219, y: 171, h: 30, w: 24, text: "LOT 7", role: "lot" }] };
  await mount(<LabelPreview layout={layout} />);
  const big = $("[data-testid='label-preview-qty_big']");
  expect(big.textContent).toBe("55 yd");
  expect(big.getAttribute("x")).toBe("815");                         // 219 + 596 = tepi kanan area cetak
  expect(big.getAttribute("text-anchor")).toBe("end");
  expect(big.getAttribute("font-size")).toBe("83");
  expect($("[data-testid='label-preview-origin']").getAttribute("text-anchor")).toBe("end");
  expect($("[data-testid='label-preview-lot']").getAttribute("text-anchor")).toBe("start");
  expect(previewAnchor({ x: 10, align: "right", block_w: 100 })).toEqual({ x: 110, anchor: "end" });
  expect(previewAnchor({ x: 10 })).toEqual({ x: 10, anchor: "start" });
});
