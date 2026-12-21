// ADAPTASI P1c — layar Barang Keluar Manual (spec §6.2, B-4; Review Focus 2 & 3): pindai roll (autofocus + Enter →
// `roll-lookup`), pindai ganda & roll tidak tersedia ditolak dengan alasan, qty sebagian berkoma desimal, galat 409
// berbentuk objek tampil sebagai teks, sesudah posting "Cetak surat jalan" + "Label sisa perlu dicetak ulang".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ManualIssueList from "../ManualIssueList";
import { setAccessContext } from "../../../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPut = jest.fn();
const mockConfirm = jest.fn();
const mockReason = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), patch: jest.fn(),
    delete: jest.fn(), defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } },
  },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true, askConfirm: (...a) => mockConfirm(...a), askReason: (...a) => mockReason(...a),
}));
jest.mock("../../../../components/KNSelect", () => {
  const S = ({ value, onValueChange, options = [], disabled, "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange?.(e.target.value)}>
      <option value="" />
      {options.filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../../components/KNDatePicker", () => ({ value, onChange, "data-testid": tid }) => (
  <input data-testid={tid} value={value || ""} onChange={(e) => onChange?.(e.target.value)} />
));
jest.mock("../../../../components/ExportMenu", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};   // ErrorNotice menggulir ke dirinya

const ok = (data) => Promise.resolve({ data, headers: {} });
const galat = (status, detail) => Promise.reject(Object.assign(new Error(`HTTP ${status}`), { response: { status, data: { detail } } }));
const TUJUAN = [
  { kode: "dijual_luar", label: "Dijual di luar sistem", status_akhir: "delivered", keterangan_wajib: false },
  { kode: "lainnya", label: "Lainnya", status_akhir: "delivered", keterangan_wajib: true },
];
const WH = [{ id: "wh1", name: "Gudang Rancamalang" }, { id: "wh2", name: "Gudang Cigondewah" }];
const USER = { id: "u1", role: "warehouse",
  permissions: { inventory: ["view", "manual_out"], wms: ["view", "scan", "print"], document: ["print"] } };
const LOOKUP = {
  roll_id: "r1", roll_no: "RL-001", product_name: "LILYSA Navy", sku: "LLY-01", lot: "LOT 7", qty: 50.292, unit: "yard",
  status: "available", warehouse_id: "wh1", bin_code: "A1-01", owner_entity_id: "ent_ksc", tersedia: true, alasan: "",
};
const BARIS = (id, nomor, panjang, qty) => ({
  line_id: `ln-${id}`, roll_id: id, qty, roll_no: nomor, product_id: "p1", product_name: "LILYSA Navy", sku: "LLY-01",
  lot: "LOT 7", length_remaining: panjang, unit: "yard", status: "available", bin_code: "A1-01", tersedia: true,
  alasan_tidak_tersedia: "",
});
const DRAFT = {
  id: "bkl1", number: "BKL-2612-0001", entity_id: "ent_ksc", status: "draft", status_label: "Draf", warehouse_id: "wh1",
  warehouse_name: "Gudang Rancamalang", date: "2026-12-21", tujuan: "dijual_luar", tujuan_label: "Dijual di luar sistem",
  status_akhir: "delivered", recipient_name: "Toko Sinar", customer_id: "", vehicle: "D 1234 AB", driver: "Ujang", note: "",
  lines: [BARIS("r1", "RL-001", 50.292, 20.5), BARIS("r2", "RL-002", 48, null), BARIS("r3", "RL-003", 40, 10)],
  line_count: 3, issued: [], parents_needing_label: [], petunjuk: "Barang Keluar Manual mencatat roll yang keluar TANPA pesanan.",
  petunjuk_posting: "", error: null, created_by: { id: "u1", name: "Admin Gudang" },
};
const { lines: _l, issued: _i, ...BARIS_DAFTAR } = DRAFT;
const POSTED = {
  ...DRAFT, status: "posted", status_label: "Sudah diposting",
  lines: [BARIS("r1", "RL-001", 29.792, 20.5), { ...BARIS("r2", "RL-002", 48, null), status: "delivered", tersedia: false,
    alasan_tidak_tersedia: "Roll sudah keluar (Terkirim)." }, BARIS("r3", "RL-003", 30, 10)],
  issued: [
    { roll_id: "c1", roll_no: "RL-001-A", qty: 20.5, unit: "yard", status_akhir: "delivered", child_of: "r1" },
    { roll_id: "r2", roll_no: "RL-002", qty: 48, unit: "yard", status_akhir: "delivered", child_of: null },
    { roll_id: "c3", roll_no: "RL-003-A", qty: 10, unit: "yard", status_akhir: "delivered", child_of: "r3" },
  ],
  parents_needing_label: ["r1", "r3"], total_rolls: 3, total_qty: 78.5,
  posted_by: { id: "u2", name: "Kepala Gudang" }, posted_at: "2026-12-21T03:00:00Z",
};
const DAFTAR = { items: [BARIS_DAFTAR], total: 1, skip: 0, limit: 50, truncated: false, petunjuk: DRAFT.petunjuk };

function rute(peta) {
  const kunci = Object.keys(peta).sort((a, b) => b.length - a.length);
  mockGet.mockImplementation((url, cfg) => {
    const k = kunci.find((p) => url === p || url.startsWith(`${p}/`) || url.startsWith(`${p}?`));
    return k ? peta[k](url, cfg) : ok({});
  });
}
const panggilan = (url) => mockGet.mock.calls.filter(([u]) => u === url);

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
const q = (tid) => document.body.querySelector(`[data-testid="${tid}"]`);
const barisRoll = () => [...document.body.querySelectorAll('tr[data-testid^="bkl-line-"]')];
const teks = (tid) => (q(tid)?.textContent || "").replace(/\s+/g, " ").trim();
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
async function ketik(el, nilai) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype
    : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(4);
}
async function enter(el) {
  await act(async () => { el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
  await flush();
}
const tampil = () => mount(<ManualIssueList user={USER} selectedEntity="ent_ksc" warehouses={WH} tujuan={TUJUAN} />);

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); mockPut.mockReset(); mockConfirm.mockReset(); mockReason.mockReset();
  setAccessContext({ role: "admin" });
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("pindai (autofocus) + Enter → roll-lookup, baris bertambah, gudang ikut roll; pindai ganda ditolak", async () => {
  rute({
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/inventory/manual-issues/roll-lookup": (u, cfg) => ok(cfg.params.code === "E2801160600002040D5A2B3C"
      ? LOOKUP : { ...LOOKUP }),
  });
  await tampil();
  await klik(q("bkl-create"));
  const scan = q("bkl-scan");
  expect(document.activeElement).toBe(scan);
  await ketik(scan, "RL-001");
  await enter(scan);
  const [url, cfg] = panggilan("/api/inventory/manual-issues/roll-lookup")[0];
  expect(url).toBe("/api/inventory/manual-issues/roll-lookup");
  expect(cfg.params).toEqual({ code: "RL-001" });   // gudang belum dipilih → tidak dikirim
  expect(teks("bkl-line-r1")).toContain("RL-001");
  expect(teks("bkl-line-r1")).toContain("LILYSA Navy");
  expect(q("bkl-form-warehouse").value).toBe("wh1");   // gudang = gudang roll pertama
  expect(q("bkl-scan").value).toBe("");
  expect(document.activeElement).toBe(q("bkl-scan"));   // siap pindai berikutnya

  // pindai ulang nomor yang sama → tidak ada permintaan baru, tidak ada baris baru
  await ketik(q("bkl-scan"), "RL-001");
  await enter(q("bkl-scan"));
  expect(teks("bkl-scan-msg")).toContain("Roll sudah ada di daftar");
  expect(panggilan("/api/inventory/manual-issues/roll-lookup")).toHaveLength(1);
  // kode lain (EPC) yang ternyata roll yang sama → tetap satu baris
  await ketik(q("bkl-scan"), "E2801160600002040D5A2B3C");
  await enter(q("bkl-scan"));
  expect(panggilan("/api/inventory/manual-issues/roll-lookup")[1][1].params)
    .toEqual({ code: "E2801160600002040D5A2B3C", warehouse_id: "wh1" });
  expect(teks("bkl-scan-msg")).toContain("Roll sudah ada di daftar");
  expect(barisRoll()).toHaveLength(1);
});

test("roll tidak tersedia tidak ditambah dan alasannya tampil; roll tak ditemukan = kalimat server", async () => {
  rute({
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/inventory/manual-issues/roll-lookup": (u, cfg) => (cfg.params.code === "RL-404"
      ? galat(404, "Roll 'RL-404' tidak ditemukan di PT ini.")
      : ok({ ...LOOKUP, roll_id: "r9", roll_no: "RL-009", tersedia: false,
        alasan: "Roll dicadangkan pesanan KND/SO-2612-0007 — lepas dulu dari dokumen itu." })),
  });
  await tampil();
  await klik(q("bkl-create"));
  await ketik(q("bkl-scan"), "RL-009");
  await enter(q("bkl-scan"));
  expect(q("bkl-line-r9")).toBeNull();
  expect(teks("bkl-scan-msg")).toContain("RL-009");
  expect(teks("bkl-scan-msg")).toContain("dicadangkan pesanan KND/SO-2612-0007");
  await ketik(q("bkl-scan"), "RL-404");
  await enter(q("bkl-scan"));
  expect(teks("bkl-scan-msg")).toContain("Roll 'RL-404' tidak ditemukan di PT ini.");
  expect(barisRoll()).toHaveLength(0);
});

test("qty sebagian \"20,5\" dikirim 20.5; kosong = utuh; ≤ 0 ditolak di layar; keterangan wajib per tujuan", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(DRAFT),
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/inventory/manual-issues/roll-lookup": (u, cfg) => ok(cfg.params.code === "RL-002"
      ? { ...LOOKUP, roll_id: "r2", roll_no: "RL-002", qty: 48 } : LOOKUP),
  });
  await tampil();
  await klik(q("bkl-create"));
  await ketik(q("bkl-scan"), "RL-001");
  await enter(q("bkl-scan"));
  await ketik(q("bkl-scan"), "RL-002");
  await enter(q("bkl-scan"));
  await ketik(q("bkl-line-r1-qty"), "20,5");
  expect(teks("bkl-line-r1-hint")).toMatch(/sebagian — sisa 29,79 yard tetap di gudang/);
  expect(teks("bkl-line-r2-hint")).toContain("utuh");
  await ketik(q("bkl-line-r2-qty"), "0");
  expect(teks("bkl-line-r2-hint")).toMatch(/lebih dari 0/);
  await ketik(q("bkl-form-tujuan"), "lainnya");
  await klik(q("bkl-form-submit"));
  expect(teks("bkl-form-error")).toMatch(/RL-002.*lebih dari 0/);
  await ketik(q("bkl-line-r2-qty"), "");
  await klik(q("bkl-form-submit"));
  expect(teks("bkl-form-error")).toContain("Keterangan wajib diisi untuk tujuan Lainnya");
  expect(mockPost).not.toHaveBeenCalled();
  await ketik(q("bkl-form-tujuan"), "dijual_luar");
  await ketik(q("bkl-form-recipient"), "Toko Sinar");

  mockPost.mockImplementationOnce(() => ok(DRAFT));
  await klik(q("bkl-form-submit"));
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/inventory/manual-issues");
  expect(body).toMatchObject({ warehouse_id: "wh1", tujuan: "dijual_luar", recipient_name: "Toko Sinar" });
  expect(body.lines).toEqual([{ line_id: "", roll_id: "r1", qty: 20.5 }, { line_id: "", roll_id: "r2", qty: null }]);
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect(teks("bkl-detail-number")).toBe("BKL-2612-0001");
});

test("posting ditolak 409 berbentuk objek → teks; POSTING_TERHENTI menyuruh hubungi admin gudang", async () => {
  rute({ "/api/inventory/manual-issues/bkl1": () => ok(DRAFT), "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  expect(teks("bkl-gate-note")).toBe("Gate keluar RFID belum mengenali dokumen ini — bila gate aktif, lapor ke admin.");
  mockConfirm.mockResolvedValue(true);
  mockPost.mockImplementationOnce(() => galat(409, { code: "ROLL_DICADANGKAN",
    message: "Baris 2: Roll RL-002 dicadangkan pesanan KND/SO-2612-0007 — lepas dulu dari dokumen itu." }));
  await klik(q("bkl-post"));
  const opsi = mockConfirm.mock.calls[0][0];
  expect(opsi.message).toContain("3 roll keluar");
  expect(opsi.message).toContain("2 sebagian");
  expect(opsi.message).toContain("Dijual di luar sistem");
  expect(teks("bkl-detail-error")).toContain("Roll RL-002 dicadangkan pesanan KND/SO-2612-0007");
  expect(teks("bkl-detail-error")).not.toContain("[object Object]");
  mockPost.mockImplementationOnce(() => galat(409, { code: "POSTING_TERHENTI",
    message: "Roll RL-002 tidak lagi dipegang dokumen ini." }));
  await klik(q("bkl-post"));
  expect(teks("bkl-detail-error")).toContain("Roll RL-002 tidak lagi dipegang dokumen ini.");
  expect(teks("bkl-detail-error")).toContain("hubungi admin gudang");
});

test("draf dengan roll yang tak tersedia: alasan per baris, Posting nonaktif beralasan", async () => {
  const draf = { ...DRAFT, lines: [DRAFT.lines[0], { ...DRAFT.lines[1], tersedia: false,
    alasan_tidak_tersedia: "Roll dicadangkan pesanan KND/SO-2612-0007 — lepas dulu dari dokumen itu." }] };
  rute({ "/api/inventory/manual-issues/bkl1": () => ok(draf), "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  expect(teks("bkl-detail-line-r2")).toContain("dicadangkan pesanan KND/SO-2612-0007");
  expect(q("bkl-post").disabled).toBe(true);
  expect(teks("bkl-post-blocked")).toContain("1 roll tidak tersedia");
});

test("sesudah posting: Cetak surat jalan + Label sisa perlu dicetak ulang (per roll + semua)", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(POSTED),
    "/api/inventory/manual-issues": () => ok({ ...DAFTAR, items: [{ ...BARIS_DAFTAR, status: "posted" }] }),
    "/api/pdf/render/manual_issue/bkl1": () => ok(new Blob(["%PDF"], { type: "application/pdf" })),
  });
  const buka = jest.fn(() => ({}));
  const asliOpen = window.open;
  window.open = buka;
  URL.createObjectURL = jest.fn(() => "blob:sj");
  URL.revokeObjectURL = jest.fn();
  try {
    await tampil();
    await klik(q("bkl-row-bkl1"));
    expect(q("bkl-post")).toBeNull();
    expect(teks("bkl-print-sj")).toContain("Cetak surat jalan");
    await klik(q("bkl-print-sj"));
    const [u, cfg] = panggilan("/api/pdf/render/manual_issue/bkl1")[0];
    expect(u).toBe("/api/pdf/render/manual_issue/bkl1");
    expect(cfg.params).toMatchObject({ format: "pdf", download: false });
    expect(buka).toHaveBeenCalledWith("blob:sj", "_blank");
    expect(q("bkl-print-sj-error")).toBeNull();
    buka.mockReturnValueOnce(null);   // pemblokir pop-up → kalimat, bukan diam
    await klik(q("bkl-print-sj"));
    expect(teks("bkl-print-sj-error")).toContain("Peramban memblokir tab baru");
    expect(teks("bkl-detail-issued")).toContain("RL-001-A");

    expect(teks("bkl-label-sisa")).toContain("Label sisa perlu dicetak ulang");
    expect(teks("bkl-label-sisa-r1")).toContain("RL-001");
    expect(teks("bkl-label-sisa-r3")).toContain("RL-003");
    mockPost.mockImplementation((url) => ok({ id: `job-${url.split("/")[4]}`, job_number: url.includes("/r1/") ? "PJ00061" : "PJ00062" }));
    await klik(q("bkl-reprint-r1"));
    expect(mockPost).toHaveBeenCalledTimes(1);
    const [url1, body1] = mockPost.mock.calls[0];
    expect(url1).toBe("/api/rfid/rolls/r1/reprint-label");
    expect(body1).toEqual({ reason_code: "qty_changed", note: "Sisa roll sesudah Barang Keluar Manual BKL-2612-0001" });
    expect(teks("bkl-label-sisa-r1")).toContain("PJ00061");
    await klik(q("bkl-reprint-all"));
    expect(mockPost).toHaveBeenCalledTimes(2);   // r1 sudah dibuatkan job → hanya r3
    expect(mockPost.mock.calls[1][0]).toBe("/api/rfid/rolls/r3/reprint-label");
    expect(teks("bkl-label-sisa-r3")).toContain("PJ00062");
  } finally {
    window.open = asliOpen;
  }
});

test("cetak ulang ditolak (roll belum ber-tag) → kalimat server di baris itu", async () => {
  rute({ "/api/inventory/manual-issues/bkl1": () => ok(POSTED), "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  mockPost.mockImplementationOnce(() => galat(400, "Roll belum punya tag RFID aktif — cetak ulang teks hanya untuk roll yang chip-nya masih baik."));
  await klik(q("bkl-reprint-r1"));
  expect(teks("bkl-label-sisa-r1")).toContain("Roll belum punya tag RFID aktif");
});
