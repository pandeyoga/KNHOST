// KODE Task 8 (pemilik 22 Des) — "Ganti tag (EPC baru)" MASSAL dari Cetak & Verifikasi: dialog konfirmasi gaya Paket A
// (`PrintRfidDialog mode="retag"`: jumlah label, printer tujuan & statusnya, pratinjau label pertama, catatan "EPC baru
// ditulis ke chip, label lama dicabut", alasan + catatan wajib) → SATU permintaan `POST /rfid/rolls/replace-tag` = satu job.
// Kerangka mount sama dengan `cetakRfidDialog.test.js` (axios & liveClient tiruan; KNSelect = <select> biasa).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PrintRfidDialog from "../PrintRfidDialog";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
import RetagRollsPanel, { filterRetagRows, retagFilterOptions } from "../RetagRollsPanel";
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
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} aria-label={p["aria-label"]} value={p.value ?? ""}
      onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ok = (data) => Promise.resolve({ data, headers: {} });
const LAYOUT = { width_dots: 827, height_dots: 260, width_mm: 70, height_mm: 22, dpi: 300, rfid: true, elements: [] };
const PV = {
  kind: "rfid_tag", mode: "retag", source: "retag", source_label: "Ganti tag", requested: 3, missing: [], blocked: null,
  rows: [
    { roll_id: "k2", roll_no: "RL-102", action: "retag", code: "ganti_tag", epc_tail: "A1B2C3D4", product_name: "LILYSA", qty: 50, unit: "yard", lot: "LOT 7" },
    { roll_id: "k1", roll_no: "RL-101", action: "retag", code: "ganti_tag", epc_tail: "E5F6A7B8", product_name: "LILYSA", qty: 52.5, unit: "yard", lot: "LOT 7" },
    { roll_id: "k3", roll_no: "RL-103", action: "skip", code: "bergerak", reason: "Roll sedang dalam perpindahan TRF-9" },
  ],
  print_roll_ids: ["k2", "k1"], print_count: 2, retag: 2, new_epc: 0, write_epc: 0,
  skipped: [{ roll_id: "k3", roll_no: "RL-103", code: "bergerak", reason: "Roll sedang dalam perpindahan TRF-9" }],
  skip_groups: [{ code: "bergerak", label: "Sedang dalam perpindahan", count: 1, roll_nos: ["RL-103"],
    reason: "Roll sedang dalam perpindahan TRF-9 — selesaikan/batalkan dulu sebelum mengganti tag." }],
  warehouse: { id: "wh1", name: "Rancamalang Gudang Woven", code: "RCM-WOVEN" },
  printer: { state: "ready", warning: "", printers: [{ id: "p1", name: "CP30EN-RCM-WOVEN-1", online: true, printer_state: "ready", last_heartbeat: null }] },
  queue: { ahead_jobs: 0, ahead_labels: 0 },
  note: "EPC baru ditulis ke chip, label lama dicabut: EPC baru dibuat sistem saat job dibuat lalu DITULIS ke chip oleh printer.",
  can_create: true,
  label_preview: { roll_no: "RL-102", layout: LAYOUT, dpi: 300, printer_name: "CP30EN-RCM-WOVEN-1", epc_pending: true },
};
const JOB = {
  id: "rpjG", job_number: "PJ00099", kind: "rfid_tag", item_count: 2, status: "queued", source: "retag", source_label: "Ganti tag",
  counts: { pending: 2, started: 0, confirmed: 0, failed: 0, unknown: 0, follow_up: 0, cancelled: 0 },
  items: [{ item_id: "i1", seq: 1, roll_no: "RL-102", status: "pending" }, { item_id: "i2", seq: 2, roll_no: "RL-101", status: "pending" }],
  printer: { state: "ready", warning: "" }, manual_mark: { allowed: false, permission: "approve" },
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
const click = async (el) => { await act(async () => { el.click(); }); await flush(2); };
async function isi(el, v) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
  await act(async () => { set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush(2);
}
async function pilih(el, v) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set;
  await act(async () => { set.call(el, v); el.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush(2);
}

beforeAll(() => { Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" }); });
beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  setAccessContext({ role: "admin" });
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  setAccessContext(null);
});

test("dialog Ganti tag massal: pratinjau tanpa efek, catatan EPC baru/label lama dicabut, alasan wajib → satu permintaan", async () => {
  mockPost.mockImplementation((url) => (url === "/api/rfid/rolls/replace-tag/preview" ? ok(PV)
    : ok({ job: JOB, replaced: [], ditolak: PV.skipped })));
  mockGet.mockImplementation(() => ok(JOB));
  const onCreated = jest.fn();
  await mount(<PrintRfidDialog mode="retag" rollIds={["k2", "k1", "k3"]} title="Ganti tag (EPC baru)" defaultReason="kode_berubah"
    onClose={() => {}} onCreated={onCreated} />);
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/rolls/replace-tag/preview", { roll_ids: ["k2", "k1", "k3"] });
  expect(mockPost).not.toHaveBeenCalledWith("/api/rfid/print-jobs/preview", expect.anything());
  expect($("print-rfid-confirm").textContent).toContain("Ganti tag (EPC baru)");
  expect($("print-rfid-summary").textContent).toContain("3 roll · 2 label RFID akan dicetak");
  expect($("print-rfid-retag-summary").textContent).toContain("2 roll mendapat tag baru; tag lamanya berlaku sampai label barunya tercetak");   // G1-B — aturan pemilik 23 Des
  expect($("print-rfid-retag-summary").textContent).toContain("satu job, satu tugas cek di C5");
  expect($("print-rfid-skip-bergerak").textContent).toContain("RL-103");
  expect($("print-rfid-printer-state").textContent).toContain("Printer siap");
  expect($("print-rfid-label-preview").textContent).toContain("EPC dibuat saat job dibuat");
  expect($("print-rfid-note").textContent).toContain("EPC baru ditulis ke chip, label lama dicabut");
  await click($("print-rfid-order-toggle"));
  expect([...$("print-rfid-order").querySelectorAll("li")].map((li) => li.textContent.slice(0, 7))).toEqual(["1RL-102", "2RL-101"]);
  expect($("print-rfid-order").textContent).toContain("Ganti tag (EPC baru) · lama …A1B2C3D4");
  expect($("print-rfid-retag-reason").value).toBe("kode_berubah");
  const btn = $("print-rfid-confirm-btn");
  expect(btn.textContent).toContain("Ganti tag 2 label");
  expect(btn.disabled).toBe(true);                                     // catatan alasan wajib (min. 5 huruf)
  await pilih($("print-rfid-retag-reason"), "print_issue");
  await isi($("print-rfid-retag-note"), "  LILYSA dicetak ulang per batch ");
  expect(btn.disabled).toBe(false);
  await click(btn);
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/rolls/replace-tag",
    { roll_ids: ["k2", "k1"], reason_code: "print_issue", note: "LILYSA dicetak ulang per batch" });
  expect(mockPost.mock.calls.filter(([u]) => u === "/api/rfid/rolls/replace-tag")).toHaveLength(1);   // satu job
  expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "rpjG", job_number: "PJ00099" }));
  expect($("print-rfid-progress")).not.toBeNull();                     // dialog berganti menjadi panel progres
});

test("Ganti tag massal tanpa izin persetujuan gudang: tombol konfirmasi mati walau dialog dibuka", async () => {
  setAccessContext({ role: "staff_gudang", permissions: { wms: ["view", "scan", "print"] } });
  mockPost.mockImplementation(() => ok(PV));
  await mount(<PrintRfidDialog mode="retag" rollIds={["k2", "k1"]} onClose={() => {}} />);
  await isi($("print-rfid-retag-note"), "label rusak satu batch");
  expect($("print-rfid-confirm-btn").disabled).toBe(true);
  expect($("print-rfid-confirm-btn").getAttribute("title")).toContain("wms.approve");
});

const BMM = { source_key: "manual_receipt:bmm1", source_label: "BMM-2612-0001" };
const KODE = [
  { id: "k1", roll_no: "RL-101", product_id: "p3", sku: "KF-WV26000001-L-ABC-001", product_name: "KAIN BARU", kode_lama: "KNWVN0012",
    lot: "LOT 2", length_remaining: 40, unit: "yard", print_state: "kode_berubah", ...BMM },
  { id: "k2", roll_no: "RL-102", product_id: "p3", sku: "KF-WV26000001-L-ABC-001", product_name: "KAIN BARU", kode_lama: "KNWVN0012",
    lot: "LOT 2", length_remaining: 45, unit: "yard", print_state: "kode_berubah", ...BMM },
];
const UNTAGGED = [{ id: "u1", roll_no: "RL-001", product_id: "p1", sku: "LIL-01", product_name: "LILYSA", lot: "LOT 7",
  length_remaining: 52.5, unit: "yard", ...BMM }];
const TAG_BIASA = { id: "t9", roll_no: "RL-009", product_id: "p1", sku: "LIL-01", product_name: "LILYSA", lot: "LOT 7",
  length_remaining: 50, unit: "yard", print_state: "tag_belum_chip", ...BMM };
function rute() {
  mockGet.mockImplementation((url) => {
    if (url === "/api/rfid/untagged-rolls") return ok({ rolls: UNTAGGED, total: UNTAGGED.length });
    if (url === "/api/rfid/print-candidates") return ok({ rolls: [...KODE, TAG_BIASA], truncated: false, limit: 500 });
    if (url === "/api/rfid/print-jobs") return ok({ jobs: [], total: 0 });
    return ok({});
  });
  mockPost.mockImplementation(() => ok({ ...PV, rows: [], print_roll_ids: [], print_count: 0, retag: 0, can_create: false,
    blocked: "uji", skip_groups: [], skipped: [] }));
}

test("Cetak & Verifikasi: aksi massal 'Ganti tag (EPC baru)' memakai roll terpilih dalam urutan pilihan", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  const tombol = $("rfid-print-retag");
  expect(tombol.textContent).toContain("Ganti tag (EPC baru) (0)");
  expect(tombol.disabled).toBe(true);
  expect($("rfid-print-cand-kode-k1").getAttribute("title")).toContain("ganti tag: EPC baru ditulis ke chip");
  await click($("rfid-print-cand-k2").querySelector("input"));
  await click($("rfid-print-cand-k1").querySelector("input"));
  expect(tombol.textContent).toContain("Ganti tag (EPC baru) (2)");
  await click(tombol);
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/rolls/replace-tag/preview", { roll_ids: ["k2", "k1"] });
  expect($("print-rfid-dialog")).not.toBeNull();
  // semua roll terpilih "kode berubah" → alasan bawaan "Kode produk diganti" (dialog bisa dibuat di sini: pratinjau uji)
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  rute();
  mockPost.mockImplementation(() => ok(PV));
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await click($("rfid-print-cand-k2").querySelector("input"));
  await click($("rfid-print-retag"));
  await flush();
  expect($("print-rfid-retag-reason").value).toBe("kode_berubah");
  await click($("print-rfid-cancel"));
  await click($("rfid-print-cand-t9").querySelector("input"));        // + roll bertag biasa → alasan umum
  await click($("rfid-print-retag"));
  await flush();
  expect($("print-rfid-retag-reason").value).toBe("damaged");
  await click($("print-rfid-cancel"));
  // tinjauan Task 8 — roll TANPA tag tidak diganti tagnya (pakai "Cetak label RFID"): tombol mati + keterangan
  await click($("rfid-print-cand-u1").querySelector("input"));
  expect($("rfid-print-retag").disabled).toBe(true);
  expect($("rfid-print-retag").getAttribute("title")).toContain("Cetak label RFID");
  expect($("rfid-print-retag-untagged").textContent).toContain("1 belum bertag");
  expect($("rfid-print-create").disabled).toBe(false);
});

test("tanpa izin persetujuan gudang (wms.approve) tombol 'Ganti tag (EPC baru)' tidak tampil", async () => {
  setAccessContext({ role: "staff_gudang", permissions: { wms: ["view", "scan", "print"] } });
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect($("rfid-print-create")).not.toBeNull();
  expect($("rfid-print-retag")).toBeNull();
});

// ═══ pengendali 22 Des (kekhawatiran 3) — panel "Ganti Tag (EPC baru)": cari roll BERTAG hidup, saring, pilih semua hasil ═══
const LIL = { product_id: "pL", product_name: "LILYSA 01", sku: "LIL-01", template_id: "tL", template_name: "LILYSA" };
const BERTAG = [
  { id: "a1", roll_no: "RL-201", ...LIL, lot: "LOT 7", length_remaining: 50, unit: "yard", warehouse_id: "wh1", warehouse_name: "Gudang Woven", epc_tail: "AAAA0001", tag_status: "active", blocked: null },
  { id: "a2", roll_no: "RL-202", ...LIL, lot: "LOT 8", length_remaining: 45, unit: "yard", warehouse_id: "wh1", warehouse_name: "Gudang Woven", epc_tail: "AAAA0002", tag_status: "active", blocked: null },
  { id: "a3", roll_no: "RL-203", ...LIL, lot: "LOT 7", length_remaining: 40, unit: "yard", warehouse_id: "wh1", warehouse_name: "Gudang Woven", epc_tail: "AAAA0003", tag_status: "active",
    blocked: { code: "di_antrean", reason: "Masih di antrean / tinjauan cetak PJ00077" } },
  { id: "b1", roll_no: "RL-301", product_id: "pK", product_name: "KATUN 02", sku: "KAT-02", template_id: "tK", template_name: "KATUN",
    lot: "LOT 9", length_remaining: 30, unit: "yard", warehouse_id: "wh1", warehouse_name: "Gudang Woven", epc_tail: "BBBB0001", tag_status: "active", blocked: null },
];

test("saringan panel Ganti Tag (murni): artikel · produk · lot · gudang dengan jumlah", () => {
  const o = retagFilterOptions(BERTAG);
  expect(o.artikel.map((x) => [x.label, x.count])).toEqual([["KATUN", 1], ["LILYSA", 3]]);
  expect(o.lot.map((x) => x.label)).toEqual(["LOT 7", "LOT 8", "LOT 9"]);
  expect(filterRetagRows(BERTAG, { artikel: "tL", product: "", lot: "", warehouse: "" }).map((r) => r.id)).toEqual(["a1", "a2", "a3"]);
  expect(filterRetagRows(BERTAG, { artikel: "LILYSA", product: "", lot: "LOT 7", warehouse: "" }).map((r) => r.id)).toEqual([]);
});

test("panel Ganti Tag: cari di server, saring artikel, pilih semua hasil (tanpa roll terhalang) → satu job", async () => {
  mockGet.mockImplementation((url, cfg) => (url === "/api/rfid/retag-candidates"
    ? ok({ rolls: cfg?.params?.q ? BERTAG.filter((r) => r.template_name === "LILYSA") : BERTAG, truncated: false, limit: 500 })
    : ok(JOB)));
  mockPost.mockImplementation((url, body) => (url === "/api/rfid/rolls/replace-tag/preview"
    ? ok({ ...PV, rows: body.roll_ids.map((id, i) => ({ roll_id: id, roll_no: `RL-${i}`, action: "retag", code: "ganti_tag", epc_tail: "X" })),
      print_roll_ids: body.roll_ids, print_count: body.roll_ids.length, retag: body.roll_ids.length, skipped: [], skip_groups: [] })
    : ok({ job: { ...JOB, item_count: body.roll_ids.length }, replaced: [], ditolak: [] })));
  await mount(<RetagRollsPanel whId="wh1" />);
  expect(mockGet).toHaveBeenCalledWith("/api/rfid/retag-candidates", { params: { warehouse_id: "wh1" } });
  expect($("rfid-retag-card").textContent).toContain("(4)");
  expect($("rfid-retag-row-a3").querySelector("input").disabled).toBe(true);           // masih di antrean
  expect($("rfid-retag-blocked-a3").textContent).toContain("PJ00077");
  await act(async () => {
    const el = $("rfid-retag-search");
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, "lilysa");
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await click($("rfid-retag-search-btn"));
  await flush();
  expect(mockGet).toHaveBeenLastCalledWith("/api/rfid/retag-candidates", { params: { warehouse_id: "wh1", q: "lilysa" } });
  expect($("rfid-retag-row-b1")).toBeNull();
  await pilih($("rfid-retag-f-lot"), "LOT 7");
  expect($("rfid-retag-selectall").textContent).toBe("Pilih semua hasil (1)");          // a1 (a3 terhalang)
  await pilih($("rfid-retag-f-lot"), "");
  await click($("rfid-retag-row-a2").querySelector("input"));                            // urutan pilihan = urutan cetak
  await click($("rfid-retag-selectall"));
  expect($("rfid-retag-summary").textContent).toContain("Dipilih 2 roll");
  expect($("rfid-retag-open").textContent).toContain("Ganti tag (EPC baru) (2)");
  await click($("rfid-retag-open"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/rolls/replace-tag/preview", { roll_ids: ["a2", "a1"] });
  expect($("print-rfid-retag-reason").value).toBe("print_issue");
  await isi($("print-rfid-retag-note"), "LILYSA dicetak ulang sesudah deploy");
  await click($("print-rfid-confirm-btn"));
  await flush();
  const kirim = mockPost.mock.calls.filter(([u]) => u === "/api/rfid/rolls/replace-tag");
  expect(kirim).toEqual([["/api/rfid/rolls/replace-tag",
    { roll_ids: ["a2", "a1"], reason_code: "print_issue", note: "LILYSA dicetak ulang sesudah deploy" }]]);   // SATU job
  expect($("rfid-retag-msg").textContent).toContain("Job PJ00099 dibuat — 2 label EPC baru");
});

test("panel Ganti Tag tidak tampil tanpa izin persetujuan gudang (wms.approve)", async () => {
  setAccessContext({ role: "staff_gudang", permissions: { wms: ["view", "scan", "print"] } });
  await mount(<RetagRollsPanel whId="wh1" />);
  expect($("rfid-retag-panel")).toBeNull();
  expect(mockGet).not.toHaveBeenCalled();
});
