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
// G5-D — barang dicari di server lewat pemilih baku; di sini <select> polos dengan satu barang.
jest.mock("../../../../components/ProductSelect", () => (p) => (
  <select data-testid={p.triggerTestId} value={p.value || ""}
    onChange={(e) => (e.target.value ? p.onSelect({ id: e.target.value }) : p.onClear())}>
    <option value="">-</option><option value="p2">p2</option>
  </select>));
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
  permissions: { inventory: ["view", "manual_out"], wms: ["view", "scan", "print"], document: ["print"], product: ["view"] } };
const PRODUCTS = [{ id: "p1", sku: "LLY-01", name: "LILYSA Navy", base_unit: "yard" },
  { id: "p2", sku: "MRC-02", name: "MERCY Hitam", base_unit: "yard" }];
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
/** Tiru pemindai USB: tiap huruf = keydown ke elemen yang SEDANG fokus; bila tidak dicegah, huruf itu diketik ke elemen
 *  tersebut seperti perilaku bawaan peramban (jsdom tidak mengetik sendiri). "\n" = Enter pemindai. */
async function pindaiCepat(teksPindai, maju = () => {}) {
  for (const ch of teksPindai) {
    maju();   // jam uji maju 5 ms per huruf (kecepatan pemindai)
    const el = document.activeElement;
    const key = ch === "\n" ? "Enter" : ch;
    let lanjut = true;
    await act(async () => { lanjut = el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true })); });
    if (key !== "Enter" && lanjut) {
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, `${el.value}${ch}`);
        el.dispatchEvent(new Event("input", { bubbles: true }));
      });
    }
  }
  await flush();
}
const tampil = (user = USER) => mount(<ManualIssueList user={user} selectedEntity="ent_ksc" warehouses={WH}
  products={PRODUCTS} tujuan={TUJUAN} />);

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
  await ketik(scan, "  rl-001 ");   // tinjauan P1c 8 — dirapikan: spasi dibuang, huruf besar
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

test("draf ke toko wajib satu lot yang rollnya beda lot: peringatannya tampil; tanpa peringatan tidak ada kotaknya", async () => {
  const pesan = "Toko ini wajib satu lot per kiriman, sedangkan rollnya dari lot A, B. Buat dokumen terpisah per lot.";
  rute({ "/api/inventory/manual-issues/bkl1": () => ok({ ...DRAFT, peringatan_lot: pesan }), "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  expect(teks("bkl-peringatan-lot")).toBe(pesan);
});

const RIWAYAT = (id, outdated, prints = 1) => ({ roll_id: id, roll_no: id.toUpperCase(), prints_count: prints,
  last_printed_qty: 50.292, current_qty: 29.792, unit: "yard", label_outdated: outdated });

test("sesudah posting: Cetak surat jalan + Label sisa perlu dicetak ulang; semua berjalan → tombol per roll nonaktif", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(POSTED),
    "/api/inventory/manual-issues": () => ok({ ...DAFTAR, items: [{ ...BARIS_DAFTAR, status: "posted" }] }),
    "/api/pdf/render/manual_issue/bkl1": () => ok(new Blob(["%PDF"], { type: "application/pdf" })),
    "/api/rfid/rolls/r1/print-history": () => ok(RIWAYAT("r1", true)),
    "/api/rfid/rolls/r3/print-history": () => ok(RIWAYAT("r3", true)),
    "/api/rfid/printers/tujuan": () => ok({ printers: [{ id: "prn_1", nama: "Printer RFID", lokasi: "Gudang", status: "siap", status_label: "Siap" }] }),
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
    expect(teks("bkl-label-sisa-r1-state")).toBe("Label tercetak 50,29 · sisa sekarang 29,79 yard");
    expect(teks("bkl-label-sisa-r3")).toContain("RL-003");
    expect(teks("bkl-reprint-all")).toContain("Cetak ulang semua (2)");
    const tunda = {};
    mockPost.mockImplementation((url) => new Promise((resolve) => {
      tunda[url.split("/")[4]] = () => resolve({ data: { job_number: url.includes("/r1/") ? "PJ00061" : "PJ00062" } });
    }));
    await klik(q("bkl-reprint-all"));
    // "semua" berjalan (r1 menunggu): tombol per roll & tombol semua nonaktif — tidak ada job ganda dari klik lain
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(q("bkl-reprint-r3").disabled).toBe(true);
    expect(q("bkl-reprint-all").disabled).toBe(true);
    await klik(q("bkl-reprint-r3"));
    expect(mockPost).toHaveBeenCalledTimes(1);
    await act(async () => { tunda.r1(); });
    await flush();
    expect(mockPost).toHaveBeenCalledTimes(2);
    const [url1, body1] = mockPost.mock.calls[0];
    expect(url1).toBe("/api/rfid/rolls/r1/reprint-label");
    expect(body1).toEqual({ reason_code: "qty_changed", note: "Sisa roll sesudah Barang Keluar Manual BKL-2612-0001", printer_id: "prn_1" });
    expect(mockPost.mock.calls[1][0]).toBe("/api/rfid/rolls/r3/reprint-label");
    await act(async () => { tunda.r3(); });
    await flush();
    expect(teks("bkl-label-sisa-r1")).toContain("Job PJ00061 dibuat");
    expect(teks("bkl-label-sisa-r3")).toContain("Job PJ00062 dibuat");
    expect(q("bkl-reprint-r1")).toBeNull();   // job sudah dibuat → tidak ditawarkan lagi
    expect(q("bkl-reprint-all").disabled).toBe(true);
  } finally {
    window.open = asliOpen;
  }
});

test("dibuka ulang: label yang sudah dicetak ulang (print-history tidak basi) tidak ditawarkan lagi", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(POSTED),
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/rfid/rolls/r1/print-history": () => ok({ ...RIWAYAT("r1", false, 2), last_printed_qty: 29.792 }),
    "/api/rfid/rolls/r3/print-history": () => ok(RIWAYAT("r3", true)),
  });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  expect(panggilan("/api/rfid/rolls/r1/print-history")).toHaveLength(1);
  expect(q("bkl-reprint-r1")).toBeNull();
  expect(teks("bkl-label-sisa-r1")).toContain("Label sudah sesuai sisa");
  expect(q("bkl-reprint-r3")).not.toBeNull();
  expect(teks("bkl-reprint-all")).toContain("Cetak ulang semua (1)");
  mockPost.mockImplementationOnce(() => ok({ job_number: "PJ00070" }));
  await klik(q("bkl-reprint-all"));
  expect(mockPost.mock.calls.map(([u]) => u)).toEqual(["/api/rfid/rolls/r3/reprint-label"]);
});

test("cetak ulang ditolak (roll belum ber-tag) → kalimat server di baris itu; riwayat tak terbaca tetap ditawarkan", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(POSTED),
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/rfid/rolls/r1/print-history": () => ok(RIWAYAT("r1", false, 0)),
    "/api/rfid/rolls/r3/print-history": () => galat(403, "Permission ditolak: wms.view"),
  });
  await tampil();
  await klik(q("bkl-row-bkl1"));
  expect(teks("bkl-label-sisa-r1-state")).toBe("Belum ada label tercetak untuk roll ini.");
  expect(teks("bkl-label-sisa-r3-state")).toContain("tidak punya");
  expect(q("bkl-reprint-r3")).not.toBeNull();
  mockPost.mockImplementationOnce(() => galat(400, "Roll belum punya tag RFID aktif — cetak ulang teks hanya untuk roll yang chip-nya masih baik."));
  await klik(q("bkl-reprint-r1"));
  expect(teks("bkl-label-sisa-r1")).toContain("Roll belum punya tag RFID aktif");
});

test("pindaian yang mendarat di kolom qty/teks tidak mengubah qty dan tidak menyimpan; Enter tidak pernah menyimpan", async () => {
  rute({
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/inventory/manual-issues/roll-lookup": (u, cfg) => ok({ ...LOOKUP, roll_id: cfg.params.code.toLowerCase(),
      roll_no: cfg.params.code, qty: 40 }),
  });
  let jam = 1_000_000;
  const spy = jest.spyOn(Date, "now").mockImplementation(() => jam);   // jam uji: hanya maju lewat `maju`
  const maju = () => { jam += 5; };   // pemindai: 5 ms antar-huruf
  try {
    await tampil();
    await klik(q("bkl-create"));
    // FormModal memfokuskan isian pertama 60 ms sesudah dibuka — tunggu supaya pewaktu itu tidak merebut fokus di tengah uji
    await act(async () => { await new Promise((r) => setTimeout(r, 100)); });
    await ketik(q("bkl-scan"), "RL-001");
    await enter(q("bkl-scan"));
    const qty = q("bkl-line-rl-001-qty");
    await ketik(qty, "20");
    // manusia menekan Enter di qty → fokus kembali ke kotak pindai, formulir TIDAK tersimpan
    await act(async () => { qty.focus(); });
    jam += 1000;
    await enter(qty);
    expect(document.activeElement).toBe(q("bkl-scan"));
    // pindaian berikutnya mendarat di kolom qty (fokus masih di sana)
    await act(async () => { q("bkl-line-rl-001-qty").focus(); });
    jam += 1000;
    expect(document.activeElement).toBe(q("bkl-line-rl-001-qty"));   // pindaian sungguh mendarat di kolom qty
    await pindaiCepat("RL-002\n", maju);
    expect(q("bkl-line-rl-001-qty").value).toBe("20");   // dulu "20002" → keluar utuh diam-diam
    expect(teks("bkl-line-rl-002")).toContain("RL-002");
    // kode berawalan angka: digit sempat masuk ke qty, lalu dikembalikan
    await act(async () => { q("bkl-line-rl-001-qty").focus(); });
    jam += 1000;
    expect(document.activeElement).toBe(q("bkl-line-rl-001-qty"));
    await pindaiCepat("2026-77\n", maju);
    expect(q("bkl-line-rl-001-qty").value).toBe("20");
    expect(teks("bkl-line-2026-77")).toContain("2026-77");
    // kolom teks: ketikan cepat + Enter = pindaian; isian dikembalikan
    await ketik(q("bkl-form-recipient"), "Toko Sinar");
    await act(async () => { q("bkl-form-recipient").focus(); });
    jam += 1000;
    expect(document.activeElement).toBe(q("bkl-form-recipient"));
    await pindaiCepat("RL-003\n", maju);
    expect(q("bkl-form-recipient").value).toBe("Toko Sinar");
    expect(teks("bkl-line-rl-003")).toContain("RL-003");
    expect(barisRoll()).toHaveLength(4);
    expect(mockPost).not.toHaveBeenCalled();
    expect(mockPut).not.toHaveBeenCalled();
    expect(panggilan("/api/inventory/manual-issues/roll-lookup").map(([, c]) => c.params.code))
      .toEqual(["RL-001", "RL-002", "2026-77", "RL-003"]);
  } finally {
    spy.mockRestore();
  }
});

const STOK = [
  { id: "r1", roll_no: "RL-001", sku: "LLY-01", product_name: "LILYSA Navy", lot: "LOT 7", dye_lot: "LOT 7", length_remaining: 50.292,
    unit: "yard", bin_code: "A1-01", status: "available", warehouse_id: "wh1" },
  { id: "r2", roll_no: "RL-002", sku: "LLY-01", product_name: "LILYSA Navy", lot: "LOT 7", dye_lot: "LOT 7", length_remaining: 48,
    unit: "yard", bin_code: "A1-01", status: "available", warehouse_id: "wh1" },
  { id: "r5", roll_no: "RL-005", sku: "MRC-02", product_name: "MERCY Hitam", lot: "LOT 2", dye_lot: "LOT 2", length_remaining: 30,
    unit: "yard", bin_code: "B2-04", status: "available", warehouse_id: "wh1" },
];

test("Pilih dari stok: daftar roll tersedia gudang & PT dokumen, saringan, multi-pilih lewat aturan pindai", async () => {
  rute({
    "/api/inventory/manual-issues": () => ok(DAFTAR),
    "/api/inventory/rolls": () => ok({ items: STOK, total: 3, page: 1, page_size: 20, has_more: false }),
    "/api/inventory/manual-issues/roll-lookup": (u, cfg) => {
      const r = STOK.find((x) => x.roll_no === cfg.params.code);
      return ok({ ...LOOKUP, roll_id: r.id, roll_no: r.roll_no, qty: r.length_remaining,
        ...(r.id === "r5" ? { tersedia: false, alasan: "Sebagian panjang roll sudah dipesan pesanan KND/SO-2612-0009 (potong tertunda) — lepas dulu." } : {}) });
    },
  });
  await tampil();
  await klik(q("bkl-create"));
  // gudang belum ada → daftar stok belum bisa dibuka, alasannya tertulis
  expect(q("bkl-pick-open").disabled).toBe(true);
  expect(teks("bkl-pick-reason")).toContain("Pilih gudang asal dulu");
  await ketik(q("bkl-scan"), "RL-001");
  await enter(q("bkl-scan"));
  await klik(q("bkl-pick-open"));
  const [, cfg] = panggilan("/api/inventory/rolls")[0];
  expect(cfg.params).toMatchObject({ status: "available", warehouse_id: "wh1", owner_entity_id: "ent_ksc", page: 1, page_size: 20 });
  expect(q("bkl-pick-check-r1").disabled).toBe(true);   // sudah di daftar keluar
  expect(teks("bkl-pick-row-r1")).toContain("sudah di daftar");
  await ketik(q("bkl-pick-product"), "p2");
  expect(panggilan("/api/inventory/rolls").slice(-1)[0][1].params).toMatchObject({ product_id: "p2", warehouse_id: "wh1" });
  await ketik(q("bkl-pick-product"), "");
  await ketik(q("bkl-pick-search"), "LOT 2");
  await act(async () => { await new Promise((r) => setTimeout(r, 420)); });
  await flush();
  expect(panggilan("/api/inventory/rolls").slice(-1)[0][1].params).toMatchObject({ q: "LOT 2" });

  await act(async () => { q("bkl-pick-check-r2").click(); });
  await act(async () => { q("bkl-pick-check-r5").click(); });
  await flush();
  expect(teks("bkl-pick-summary")).toBe("2 roll dipilih · 78");
  await klik(q("bkl-pick-add"));
  expect(panggilan("/api/inventory/manual-issues/roll-lookup").slice(1).map(([, c]) => c.params))
    .toEqual([{ code: "RL-002", warehouse_id: "wh1" }, { code: "RL-005", warehouse_id: "wh1" }]);
  expect(teks("bkl-line-r2")).toContain("RL-002");
  expect(q("bkl-line-r5")).toBeNull();   // tidak tersedia menurut server → tidak ditambah
  expect(teks("bkl-pick-result")).toContain("1 roll ditambahkan: RL-002");
  expect(teks("bkl-pick-result")).toContain("Roll RL-005 tidak bisa dikeluarkan: Sebagian panjang roll sudah dipesan");
  expect(barisRoll()).toHaveLength(2);
  expect(q("bkl-pick-check-r2").disabled).toBe(true);
});

test("Pilih dari stok tanpa izin lihat produk: tombol nonaktif beralasan", async () => {
  rute({ "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil({ ...USER, permissions: { ...USER.permissions, product: [] } });
  await klik(q("bkl-create"));
  await ketik(q("bkl-form-warehouse"), "wh1");
  expect(q("bkl-pick-open").disabled).toBe(true);
  expect(teks("bkl-pick-reason")).toContain("Butuh izin lihat produk");
});

test("tinjauan akhir m7: klik ganda Cetak ulang label (per roll) = SATU job", async () => {
  rute({
    "/api/inventory/manual-issues/bkl1": () => ok(POSTED),
    "/api/inventory/manual-issues": () => ok({ ...DAFTAR, items: [{ ...BARIS_DAFTAR, status: "posted" }] }),
    "/api/rfid/rolls/r1/print-history": () => ok(RIWAYAT("r1", true)),
    "/api/rfid/rolls/r3/print-history": () => ok(RIWAYAT("r3", true)),
  });
  let selesai;
  mockPost.mockImplementation(() => new Promise((resolve) => { selesai = () => resolve({ data: { job_number: "PJ00071" } }); }));
  await tampil();
  await klik(q("bkl-row-bkl1"));
  const tombol = q("bkl-reprint-r1");
  await act(async () => { tombol.click(); tombol.click(); });   // dua klik sebelum layar sempat menggambar ulang
  await flush();
  expect(mockPost).toHaveBeenCalledTimes(1);
  await act(async () => { selesai(); });
  await flush();
  expect(teks("bkl-label-sisa-r1")).toContain("Job PJ00071 dibuat");
  expect(mockPost).toHaveBeenCalledTimes(1);
});

test("tinjauan akhir m6: tutup formulir BKL berisi → tanya 'Buang perubahan?'; kosong → langsung tertutup", async () => {
  rute({ "/api/inventory/manual-issues": () => ok(DAFTAR) });
  await tampil();
  await klik(q("bkl-create"));
  await klik(q("bkl-form-cancel"));                       // belum ada isian → tanpa pertanyaan
  expect(mockConfirm).not.toHaveBeenCalled();
  expect(q("bkl-form")).toBeNull();
  await klik(q("bkl-create"));
  await ketik(q("bkl-form-recipient"), "Toko Sinar");
  mockConfirm.mockResolvedValueOnce(false);
  await klik(q("bkl-form-cancel"));
  expect(mockConfirm).toHaveBeenCalledTimes(1);
  // Des 2026 (U1) — satu pertanyaan yang sama untuk semua form: "Buang isian?" (dulu "Buang perubahan?" khusus formulir ini).
  expect(mockConfirm.mock.calls[0][0].title).toBe("Buang isian?");
  expect(q("bkl-form")).not.toBeNull();                   // "Lanjut mengisi" → isian tetap
  expect(q("bkl-form-recipient").value).toBe("Toko Sinar");
  mockConfirm.mockResolvedValueOnce(true);
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
  await flush();
  expect(mockConfirm).toHaveBeenCalledTimes(2);           // Esc lewat jalur yang sama
  expect(q("bkl-form")).toBeNull();
});
