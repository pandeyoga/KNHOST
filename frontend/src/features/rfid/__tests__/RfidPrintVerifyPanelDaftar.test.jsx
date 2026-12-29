// ADAPTASI P5 (spec mode adaptasi §6.6, rencana Task 8) — daftar "Cetak & Verifikasi": cari (nomor roll / produk / lot),
// saring produk · lot · dokumen asal, kelompok per dokumen asal + "Pilih semua di dokumen ini", "Pilih semua" pada hasil
// saring, ringkasan "N roll · X yd", urutan stabil per nomor roll. Urutan pilihan tetap = urutan cetak.
// Kerangka mount sama dengan `cetakRfidDialog.test.js` (axios & liveClient tiruan; KNSelect = <select> biasa).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RfidPrintVerifyPanel from "../RfidPrintVerifyPanel";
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
const BMM = { source_key: "manual_receipt:bmm1", source_label: "BMM-2612-0001" };
const PO = { source_key: "po:po1", source_label: "PO-2026-0456" };
const NONE = { source_key: "", source_label: "" };
const LIL = { product_id: "p1", sku: "LIL-01", product_name: "LILYSA" };
const KAT = { product_id: "p2", sku: "KAT-02", product_name: "KATUN" };
const UNTAGGED = [
  { id: "r1", roll_no: "RL-010", ...LIL, lot: "LOT 7", length_remaining: 52.5, unit: "yard", ...BMM },
  { id: "r3", roll_no: "RL-009", ...KAT, lot: "LOT 9", length_remaining: 30, unit: "yard", ...PO },
  { id: "r2", roll_no: "RL-002", ...LIL, lot: "LOT 7", length_remaining: 50, unit: "yard", ...BMM },
  { id: "r4", roll_no: "RL-001", ...KAT, lot: "LOT 9", length_remaining: 20, unit: "meter", ...NONE },
];
const TAGGED = [
  { id: "t1", roll_no: "RL-003", ...LIL, lot: "LOT 8", length_remaining: 55, unit: "yard", print_state: "tag_belum_chip", ...BMM },
];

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
async function ketik(el, v) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush(2);
}
async function pilih(el, v) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set;
  await act(async () => { set.call(el, v); el.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush(2);
}
// baris tampil (urutan layar) → id roll
const shown = () => [...document.querySelectorAll('label[data-testid^="rfid-print-cand-"]')]
  .map((el) => el.getAttribute("data-testid").replace("rfid-print-cand-", ""));
const groupTitles = () => [...document.querySelectorAll('[data-testid^="rfid-print-group-title-"]')].map((el) => el.textContent);
const groupIdx = (label) => [...document.querySelectorAll('[data-testid^="rfid-print-group-"][data-source-label]')]
  .find((el) => el.getAttribute("data-source-label") === label).getAttribute("data-testid").replace("rfid-print-group-", "");
const orderBadge = (id) => $(`rfid-print-cand-${id}`).textContent.match(/#(\d+)/)?.[1];

function rute({ untagged = UNTAGGED, tagged = TAGGED, total, printerQr = false } = {}) {
  mockGet.mockImplementation((url) => {
    if (url === "/api/rfid/untagged-rolls") return ok({ rolls: untagged, total: total ?? untagged.length });
    if (url === "/api/rfid/print-candidates") return ok({ rolls: tagged, truncated: false, limit: 500 });
    if (url === "/api/rfid/print-jobs") return ok({ jobs: [], total: 0 });
    if (url === "/api/rfid/printers/tujuan" && printerQr) return ok({ printers: [{ id: "prn_qr", nama: "Printer QR", lokasi: "Gudang", status: "siap", status_label: "Siap" }] });
    return ok({});
  });
}

beforeAll(() => { Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" }); });
beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  mockPost.mockImplementation(() => ok({ rows: [], print_roll_ids: [], print_count: 0, can_create: false, skip_groups: [],
    skipped: [], blocked: "uji" }));
  setAccessContext({ role: "admin" });
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  setAccessContext(null);
});

test("kelompok per dokumen asal (Tanpa dokumen terakhir), urutan stabil per nomor roll di dalam kelompok", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(groupTitles()).toEqual(["BMM-2612-0001", "PO-2026-0456", "Tanpa dokumen"]);
  expect(shown()).toEqual(["r2", "t1", "r1", "r3", "r4"]);           // RL-002, RL-003 (tag belum dicetak), RL-010 | RL-009 | RL-001
  expect($(`rfid-print-group-count-${groupIdx("BMM-2612-0001")}`).textContent).toBe("3 roll");
  expect($("rfid-print-toolbar-count").textContent).toBe("5 roll");
  // muat ulang dengan urutan server lain → urutan layar sama
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  rute({ untagged: [...UNTAGGED].reverse() });
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(shown()).toEqual(["r2", "t1", "r1", "r3", "r4"]);
});

test("kotak cari menyaring per nomor roll / produk / lot", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  const cari = $("rfid-print-search");
  await ketik(cari, "katun");
  expect(shown()).toEqual(["r3", "r4"]);
  await ketik(cari, "rl-010");
  expect(shown()).toEqual(["r1"]);
  await ketik(cari, "LOT 7");                                          // lot persis — LOT 8 (t1) tidak ikut
  expect(shown()).toEqual(["r2", "r1"]);
  expect(groupTitles()).toEqual(["BMM-2612-0001"]);                   // kelompok tanpa baris cocok disembunyikan
  await ketik(cari, "lil-01");                                         // kode produk
  expect(shown()).toEqual(["r2", "t1", "r1"]);
  expect($("rfid-print-toolbar-count").textContent).toBe("3 dari 5 roll");
});

test("saringan produk, lot, dan dokumen asal (dropdown)", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  const opts = (tid) => [...$(tid).querySelectorAll("option")].map((o) => o.textContent);
  expect(opts("rfid-print-f-source")).toEqual(["Semua dokumen", "BMM-2612-0001 (3)", "PO-2026-0456 (1)", "Tanpa dokumen (1)"]);
  await pilih($("rfid-print-f-product"), "p2");
  expect(shown()).toEqual(["r3", "r4"]);
  await pilih($("rfid-print-f-source"), "po:po1");                    // saringan dokumen = kunci dokumen
  expect(shown()).toEqual(["r3"]);
  await pilih($("rfid-print-f-product"), "");
  await pilih($("rfid-print-f-source"), "");
  await pilih($("rfid-print-f-lot"), "LOT 8");
  expect(shown()).toEqual(["t1"]);
});

test("'Pilih semua di dokumen ini' hanya memilih baris tersaring kelompok itu; urutan pilihan = urutan cetak", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await ketik($("rfid-print-search"), "lot 7");
  const g = groupIdx("BMM-2612-0001");
  expect($(`rfid-print-group-selectall-${g}`).textContent).toBe("Pilih semua di dokumen ini");
  await click($(`rfid-print-group-selectall-${g}`));
  expect([orderBadge("r2"), orderBadge("r1")]).toEqual(["1", "2"]);
  await ketik($("rfid-print-search"), "");
  expect(orderBadge("t1")).toBeUndefined();                           // satu dokumen, tetapi di luar saringan → tidak dipilih
  expect($(`rfid-print-group-selectall-${g}`).textContent).toBe("Pilih semua di dokumen ini");
  expect($("rfid-print-create").textContent).toContain("Cetak label RFID (2)");
  await click($("rfid-print-create"));
  await flush();
  // semua pilihan satu dokumen → asal job = kunci dokumen itu (roll_ids tetap pilihan berurutan)
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: ["r2", "r1"], source: "manual_receipt:bmm1" });
});

test("'Pilih semua' bekerja pada hasil saring; tekan lagi = batal pilih hasil itu saja", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await click($(`rfid-print-group-selectall-${groupIdx("BMM-2612-0001")}`));   // r2, t1, r1
  await pilih($("rfid-print-f-product"), "p2");
  await click($("rfid-print-selectall"));
  expect([orderBadge("r3"), orderBadge("r4")]).toEqual(["4", "5"]);  // ditambahkan sesudah pilihan lama, urutan layar
  expect($("rfid-print-selectall").textContent).toBe("Batal pilih semua");
  await click($("rfid-print-selectall"));
  await pilih($("rfid-print-f-product"), "");
  expect(["r2", "t1", "r1"].map(orderBadge)).toEqual(["1", "2", "3"]); // pilihan di luar saringan tetap
  expect(orderBadge("r3")).toBeUndefined();
  await click($("rfid-print-selectall"));                              // tanpa saringan = semua roll
  expect(shown().map(orderBadge)).toEqual(["1", "2", "3", "4", "5"]);
  await click($("rfid-print-selectall"));
  expect(shown().map(orderBadge)).toEqual([undefined, undefined, undefined, undefined, undefined]);
});

test("ringkasan pilihan 'N roll · X yd', satuan campur per satuan, pilihan di luar saringan disebut", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect($("rfid-print-summary").textContent).toBe("Belum ada roll dipilih");
  await click($(`rfid-print-group-selectall-${groupIdx("BMM-2612-0001")}`));
  expect($("rfid-print-summary").textContent).toBe("Dipilih 3 roll · 157,5 yd");
  await click($("rfid-print-cand-r4").querySelector("input"));
  expect($("rfid-print-summary").textContent).toBe("Dipilih 4 roll · 157,5 yd + 20 m");
  await ketik($("rfid-print-search"), "katun");
  expect($("rfid-print-summary-hidden").textContent).toContain("3 di luar saringan");
  await click($("rfid-print-clear-selection"));
  expect($("rfid-print-summary").textContent).toBe("Belum ada roll dipilih");
});

test("kosong vs tidak ada hasil saring: dua keadaan berbeda; batas daftar disebut saat menyaring", async () => {
  rute({ untagged: [], tagged: [] });
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(document.body.textContent).toContain("Tidak ada roll tanpa tag di gudang ini.");
  expect($("rfid-print-search")).toBeNull();
  expect($("rfid-print-filter-empty")).toBeNull();
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];

  rute({ total: 900 });                                                // server punya 900, baru 4 dimuat
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect($("rfid-print-filter-limit")).toBeNull();                     // tanpa saringan: catatan batas biasa saja
  expect($("rfid-print-cand-limit")).not.toBeNull();
  await ketik($("rfid-print-search"), "tidak-ada-roll-ini");
  expect(shown()).toEqual([]);
  expect($("rfid-print-filter-empty").textContent).toContain("Tidak ada roll yang cocok");
  expect(document.body.textContent).not.toContain("Tidak ada roll tanpa tag di gudang ini.");
  expect($("rfid-print-filter-limit")).toBeNull();                    // kotak cari disaring server di semua roll
  await click($("rfid-print-filter-clear"));
  expect(shown()).toHaveLength(5);
  expect($("rfid-print-search").value).toBe("");
});

// ── tindak lanjut tinjauan P5 ──────────────────────────────────────────────────────────────────────────────────────
const GRN = (id, roll_no, ref) => ({ id, roll_no, ...KAT, lot: "LOT 9", length_remaining: 10, unit: "yard",
  source_key: `grn:${ref}`, source_label: "Penerimaan KATUN" });

test("kelompok per kunci dokumen: dua penerimaan berlabel sama = dua kelompok berakhiran; pilih semua hanya kunci itu", async () => {
  rute({ untagged: [GRN("g1", "RL-101", "wms_aaa111"), GRN("g2", "RL-102", "wms_bbb222"), GRN("g3", "RL-103", "wms_aaa111"),
    { ...GRN("g4", "RL-104", "wms_aaa111"), lot: "LOT 5" }], tagged: [] });
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(groupTitles()).toEqual(["Penerimaan KATUN · #A111", "Penerimaan KATUN · #B222"]);
  const opts = [...$("rfid-print-f-source").querySelectorAll("option")].map((o) => o.textContent);
  expect(opts).toEqual(["Semua dokumen", "Penerimaan KATUN · #A111 (3)", "Penerimaan KATUN · #B222 (1)"]);
  await pilih($("rfid-print-f-lot"), "LOT 9");                         // g4 (LOT 5) tersaring keluar
  const a = [...document.querySelectorAll("[data-source-key]")].find((el) => el.getAttribute("data-source-key") === "grn:wms_aaa111")
    .getAttribute("data-testid").replace("rfid-print-group-", "");
  await click($(`rfid-print-group-selectall-${a}`));
  expect(["g1", "g3"].map(orderBadge)).toEqual(["1", "2"]);
  expect(orderBadge("g2")).toBeUndefined();                            // label sama, dokumen lain → tidak ikut
  await pilih($("rfid-print-f-lot"), "");
  expect(orderBadge("g4")).toBeUndefined();                            // dokumen sama, di luar saringan → tidak ikut
  await pilih($("rfid-print-f-source"), "grn:wms_bbb222");
  expect(shown()).toEqual(["g2"]);
});

test("dokumen tanpa nomor tidak tampil sebagai awalan polos atau 'Tanpa dokumen'", async () => {
  rute({ untagged: [{ ...UNTAGGED[1], source_key: "po:hilang", source_label: "" }, UNTAGGED[3]], tagged: [] });
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(groupTitles()).toEqual(["Dokumen tanpa nomor", "Tanpa dokumen"]);
});

test("asal job: satu dokumen → kunci dokumen di pratinjau & pembuatan job; campuran dokumen → rfid_screen", async () => {
  rute();
  mockPost.mockImplementation((url, body) => (url === "/api/rfid/print-jobs/preview"
    ? ok({ source: body.source, source_label: "", rows: [], print_roll_ids: body.roll_ids, print_count: body.roll_ids.length,
      new_epc: body.roll_ids.length, write_epc: 0, can_create: true, blocked: null, skip_groups: [], skipped: [],
      printer: { state: "ready", warning: "", printers: [] }, queue: { ahead_jobs: 0, ahead_labels: 0 } })
    : ok({ id: "rpjX", job_number: "PJ-X", item_count: body.roll_ids.length, kind: "rfid_tag", status: "queued", counts: {} })));
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await click($("rfid-print-cand-t1").querySelector("input"));        // RL-003 (BMM) lalu RL-010 (BMM)
  await click($("rfid-print-cand-r1").querySelector("input"));
  await click($("rfid-print-create"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: ["t1", "r1"], source: "manual_receipt:bmm1" });
  await click($("print-rfid-confirm-btn"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs",
    { roll_ids: ["t1", "r1"], kind: "rfid_tag", source: "manual_receipt:bmm1" });
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  mockPost.mockClear();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await click($("rfid-print-cand-r1").querySelector("input"));        // BMM + PO = campuran
  await click($("rfid-print-cand-r3").querySelector("input"));
  await click($("rfid-print-create"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: ["r1", "r3"], source: "rfid_screen" });
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
  mockPost.mockClear();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  await click($("rfid-print-cand-r4").querySelector("input"));        // tanpa dokumen → rfid_screen
  await click($("rfid-print-create"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs/preview", { roll_ids: ["r4"], source: "rfid_screen" });
});

test("KODE Task 4 — roll berlabel kode lama: tanda 'kode berubah' & bisa dicari dengan kode lama di label", async () => {
  const kode = { id: "k1", roll_no: "RL-020", product_id: "p3", sku: "KF-WV26000001-L-ABC-001", product_name: "KAIN BARU",
    kode_lama: "KNWVN0012-L-NVYX-XA-XX-XX", lot: "LOT 2", length_remaining: 40, unit: "yard", print_state: "kode_berubah",
    ...NONE };
  rute({ tagged: [...TAGGED, kode] });
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  const tanda = $("rfid-print-cand-kode-k1");
  expect(tanda.textContent).toBe("kode berubah");
  expect(tanda.getAttribute("title")).toContain("KNWVN0012-L-NVYX-XA-XX-XX");
  expect($("rfid-print-cand-kode-t1")).toBeNull();
  await ketik($("rfid-print-search"), "knwvn0012-l-nvyx");
  expect(shown()).toEqual(["k1"]);
});

test("KODE perbaikan (i) — roll berlabel QR saja yang kodenya berubah: tampil sekali, tanda QR, Cetak ulang label QR", async () => {
  const qr = { id: "q1", roll_no: "RL-030", product_id: "p3", sku: "KF-WV26000001-L-ABC-001", product_name: "KAIN BARU",
    kode_lama: "KNWVN0012-L-NVYX-XA-XX-XX", lot: "LOT 2", length_remaining: 40, unit: "yard", print_state: "kode_berubah",
    label_jenis: "qr", ...NONE };
  const { print_state: _p, label_jenis: _l, kode_lama: _k, ...polos } = qr;   // roll yang sama di daftar "tanpa tag"
  rute({ untagged: [...UNTAGGED, polos], tagged: [...TAGGED, qr], printerQr: true });
  mockPost.mockImplementation((url) => (url === "/api/rfid/print-jobs"
    ? ok({ id: "job_q", job_number: "PJ00090", item_count: 1, kind: "qr_label" }) : ok({})));
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect(shown().filter((id) => id === "q1")).toEqual(["q1"]);           // sekali, bukan dua
  expect($("rfid-print-cand-kode-q1").textContent).toBe("kode berubah, label QR");
  expect($("rfid-print-cand-kode-q1").getAttribute("title")).toContain("KNWVN0012-L-NVYX-XA-XX-XX");
  const tombol = $("rfid-print-qr-kode");
  expect(tombol.disabled).toBe(true);
  await click($("rfid-print-cand-q1").querySelector("input"));
  await click($("rfid-print-cand-r4").querySelector("input"));           // roll lain terpilih tidak ikut label QR
  expect(tombol.textContent).toContain("(1)");
  expect($("rfid-print-retag").disabled).toBe(true);                     // tanpa tag → bukan Ganti tag
  await click(tombol);
  await flush();
  expect(mockPost.mock.calls.filter(([u]) => u === "/api/rfid/print-jobs")).toEqual([]);   // G3-B — printer dipilih dulu
  expect($("kirim-label-qr-printer")).not.toBeNull();
  await click($("kirim-label-qr-kirim"));
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs", { roll_ids: ["q1"], kind: "qr_label", source: "rfid_screen", printer_id: "prn_qr" },
    { headers: { "Idempotency-Key": expect.any(String) } });
  expect($("rfid-print-msg").textContent).toContain("PJ00090");
});

test("KODE perbaikan (i) — tanpa roll QR kode berubah: tombol label QR tidak tampil", async () => {
  rute();
  await mount(<RfidPrintVerifyPanel whId="wh1" selectedEntity="ent_ksc" />);
  expect($("rfid-print-qr-kode")).toBeNull();
});
