// G5-C (BK-1) Tugas 7 — layar Bukti Kas Keluar / Masuk: pop-up bukti per transaksi / per baris mutasi / per bukti, bagian
// Bukti kas di Transaksi Kas (daftar + gabung), tombol di baris Transaksi Kas & Rekonsiliasi Bank (permintaan pemilik
// "harus ada juga di rekonsiliasi"), dan rincian jurnal kas yang mencetak lewat registri. Izin `cash_voucher.*` (bukan nama
// peran); buat & batal ber-Idempotency-Key; cetak = `DocumentActionsBar` jenis `cash_voucher_out|in`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import BuktiKasModal from "../BuktiKasModal";
import BuktiKasView from "../BuktiKasView";
import { modeBukti } from "../buktiKasApi";
import ReconLinesTable from "../../bank/ReconLinesTable";
import JournalDetailModal from "../../JournalDetailModal";
import CashManagementView from "../../../purchasing/CashManagementView";
import { resetDocTypesCache } from "../../../documents/docTypesAccess";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />,
  formatDateId: (v) => v,
}));
jest.mock("../../../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, disabled }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      {!options.some((o) => o.value === "") && <option value="" />}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
const mockAskConfirm = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAskConfirm(...a),
  askReason: (...a) => mockAskReason(...a),
  askText: jest.fn(async () => null),
  askChoice: jest.fn(async () => null),
  REASON_MIN_LENGTH: 5,
  default: {},
}));
jest.mock("../../../../context/AppNavContext", () => ({
  __esModule: true,
  useAppNav: () => ({ go: () => {}, canOpen: () => false, openDocument: () => {}, previewsEnabled: false, openDocPreview: () => {},
    role: "" }),
}));
jest.mock("../../../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/ /g, " ") : null);
async function flush() {
  for (let i = 0; i < 6; i += 1) {
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  }
}
const roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function pilih(el, nilai) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function submit(host, id) {
  const btn = q(host, id);
  await act(async () => { btn.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await flush();
}
const posts = (akhiran) => mockPost.mock.calls.filter(([u]) => String(u).endsWith(akhiran));
function routeGet(peta) {
  mockGet.mockImplementation((url) => {
    const kunci = Object.keys(peta).filter((k) => String(url).endsWith(k)).sort((a, b) => b.length - a.length)[0];
    if (!kunci) return Promise.resolve({ data: [] });
    const isi = typeof peta[kunci] === "function" ? peta[kunci]() : peta[kunci];
    return Promise.resolve({ data: isi });
  });
}

let galatKonsol;
beforeEach(() => {
  resetDocTypesCache();
  galatKonsol = jest.spyOn(console, "error").mockImplementation(() => {});
  mockAskConfirm.mockImplementation(async () => true);
  mockAskReason.mockImplementation(async () => "salah cetak, buat ulang");
  mockPost.mockImplementation(async () => ({ data: {} }));
});
afterEach(async () => {
  for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
  const panggilan = galatKonsol.mock.calls.map((c) => String(c[0]).slice(0, 200));
  galatKonsol.mockRestore();
  mockGet.mockReset(); mockPost.mockReset(); mockAskConfirm.mockReset(); mockAskReason.mockReset();
  document.body.innerHTML = "";
  expect(panggilan).toEqual([]);
});

const ENT = [{ id: "ent_ksc", code: "KSC", name: "PT Kain Sukacita", short_name: "Sukacita" }];
const DOC_TYPES = [{ doc_type: "cash_voucher_out", label: "Bukti Kas Keluar (BKK)", module: "cash_voucher", esignable: false },
  { doc_type: "cash_voucher_in", label: "Bukti Kas Masuk (BKM)", module: "cash_voucher", esignable: false }];
const ITEM = (id, amount, extra = {}) => ({ cash_id: id, number: `KSC/CASH-0${id.slice(-2)}`, txn_date: "2026-11-30",
  description: `Bensin ${id}`, category: "operasional", amount, ref_type: "manual", ref_label: "kas manual",
  status_kas: "posted", kas_batal: false, akun_lawan: [{ code: "6-4000", name: "Beban Operasional" }], ...extra });
const BKK = (id, items, extra = {}) => ({ id, number: "KSC/BKK-2611-0001", jenis: "bkk", direction: "out", entity_id: "ent_ksc",
  account_id: "rek_k", account_name: "Kas Kecil KSC", status: "aktif", status_label: "Aktif", judul: "Bukti Kas Keluar",
  doc_type: "cash_voucher_out", mode: items.length > 1 ? "gabung" : "per_transaksi", sumber: "", tanggal: "2026-11-30",
  cash_ids: items.map((i) => i.cash_id), items, total: items.reduce((s, i) => s + i.amount, 0), dibuat_oleh: "Fina",
  ada_batal: items.some((i) => i.kas_batal), ...extra });
const user = (perms) => ({ id: "usr_fin", name: "Fina", role: "x", permissions: { document: ["view", "print"], ...perms } });

describe("BuktiKasModal", () => {
  test("kas tanpa bukti: Buat bukti kas (per transaksi, ber-Idempotency-Key) → kartu bernomor + cetak registri", async () => {
    let ada = false;
    const doc = BKK("bkv_1", [ITEM("cash_01", 25000)]);
    routeGet({ "/pdf/doc-types": DOC_TYPES, "/bukti-kas/kas/cash_01": () => ({ cash_id: "cash_01", bukti: ada ? { id: "bkv_1" } : null }),
      "/bukti-kas/bkv_1": doc });
    mockPost.mockImplementation(async () => { ada = true; return { data: doc }; });
    const host = await mount(<BuktiKasModal cashId="cash_01" currentUser={user({ cash_voucher: ["view", "create"] })} entities={ENT}
      onClose={() => {}} />);
    expect(teks(q(host, "bukti-kas-kosong"))).toContain("belum dibuatkan bukti kas");
    await click(q(host, "bukti-kas-buat"));
    const [[url, body, cfg]] = posts("/bukti-kas");
    expect([url, body]).toEqual(["/api/bukti-kas", { cash_ids: ["cash_01"] }]);
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^bkv-/);
    expect(teks(q(host, "bukti-kas-number-bkv_1"))).toBe("KSC/BKK-2611-0001");
    expect(teks(q(host, "bukti-kas-mode-bkv_1"))).toBe("Isi Per transaksi");
    expect(teks(q(host, "bukti-kas-item-cash_01"))).toContain("6-4000 Beban Operasional");
    expect(teks(q(host, "bukti-kas-total-bkv_1"))).toContain("25.000");
    expect(q(host, "doc-actions-cash_voucher_out")).not.toBeNull();
    expect(q(host, "doc-act-preview")).not.toBeNull();   // cetak = registri PDF (document.print + cash_voucher.view)
    expect(q(host, "bukti-kas-batal-bkv_1")).toBeNull();   // tanpa cash_voucher.void
  });

  test("tanpa izin membuat: kalimat, tanpa tombol; batal beralasan untuk cash_voucher.void; kas batal ditandai", async () => {
    routeGet({ "/bukti-kas/kas/cash_02": { cash_id: "cash_02", bukti: null } });
    let host = await mount(<BuktiKasModal cashId="cash_02" currentUser={user({ cash_voucher: ["view"] })} onClose={() => {}} />);
    expect(q(host, "bukti-kas-buat")).toBeNull();
    expect(teks(q(host, "bukti-kas-kosong"))).toContain("oleh pemegang izin membuat bukti kas");
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";

    const doc = BKK("bkv_2", [ITEM("cash_03", 10000, { kas_batal: true, status_kas: "void" }), ITEM("cash_04", 5000)]);
    routeGet({ "/bukti-kas/bkv_2": doc });
    host = await mount(<BuktiKasModal voucherId="bkv_2" currentUser={user({ cash_voucher: ["view", "void"] })} onClose={() => {}} />);
    expect(q(host, "bukti-kas-ada-batal-bkv_2")).not.toBeNull();
    expect(teks(q(host, "bukti-kas-item-batal-cash_03"))).toBe("Batal");
    expect(teks(q(host, "bukti-kas-mode-bkv_2"))).toBe("Isi Gabungan 2 transaksi");
    await click(q(host, "bukti-kas-batal-bkv_2"));
    expect(mockAskReason.mock.calls[0][0].title).toBe("Batalkan Bukti Kas Keluar KSC/BKK-2611-0001?");
    const [[url, body, cfg]] = posts("/bkv_2/batal");
    expect([url, body]).toEqual(["/api/bukti-kas/bkv_2/batal", { alasan: "salah cetak, buat ulang" }]);
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^bkvb-/);
  });

  test("baris mutasi: kas belum berbukti → Buat bukti kas (n transaksi) lewat POST /bukti-kas/mutasi/{id}", async () => {
    routeGet({ "/bukti-kas/mutasi/stl_1": { line_id: "stl_1", status: "matched", bukti: [],
      kas_belum: [ITEM("cash_05", 6500), ITEM("cash_06", 3500)], bisa_buat: true } });
    const host = await mount(<BuktiKasModal lineId="stl_1" currentUser={user({ cash_voucher: ["view", "create"] })} onClose={() => {}} />);
    expect(teks(q(host, "bukti-kas-buat")).trim()).toBe("Buat bukti kas (2 transaksi)");
    await click(q(host, "bukti-kas-buat"));
    const [[url, body, cfg]] = posts("/bukti-kas/mutasi/stl_1");
    expect([url, body]).toEqual(["/api/bukti-kas/mutasi/stl_1", {}]);
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^bkv-/);
  });

  test("modeBukti", () => {
    expect(modeBukti({ mode: "per_transaksi", cash_ids: ["a"] })).toBe("Per transaksi");
    expect(modeBukti({ mode: "gabung", cash_ids: ["a", "b", "c"] })).toBe("Gabungan 3 transaksi");
    expect(modeBukti({ mode: "per_transaksi", sumber: "mutasi:stl_1", cash_ids: ["a"] })).toBe("Dari mutasi bank");
  });
});

describe("Bagian Bukti kas (Transaksi Kas)", () => {
  const REK = [{ id: "rek_k", name: "Kas Kecil KSC", entity_id: "ent_ksc", account_type: "cash", cash_type: "kas_kecil", is_active: true },
    { id: "rek_b", name: "BCA KSC", entity_id: "ent_ksc", account_type: "bank", cash_type: "kas_besar", is_active: true }];
  test("daftar dimuat dari server + saringan jenis; Gabung: rekening + arah → centang ≥ 2 kas → satu bukti", async () => {
    const doc = BKK("bkv_9", [ITEM("cash_11", 20000), ITEM("cash_12", 35000)]);
    routeGet({ "/bukti-kas": { items: [BKK("bkv_1", [ITEM("cash_01", 25000)])], total: 1, page: 1, page_size: 25 },
      "/bank-accounts": REK, "/bukti-kas/calon": { items: [ITEM("cash_11", 20000), ITEM("cash_12", 35000), ITEM("cash_13", 45000)] },
      "/bukti-kas/bkv_9": doc, "/pdf/doc-types": DOC_TYPES });
    mockPost.mockImplementation(async () => ({ data: doc }));
    const host = await mount(<BuktiKasView currentUser={user({ cash_voucher: ["view", "create"] })} selectedEntity="ent_ksc"
      entities={ENT} />);
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas", { params: { page: 1, page_size: 25, entity_id: "ent_ksc" } });
    expect(teks(q(host, "bukti-kas-row-mode-bkv_1"))).toBe("Per transaksi");
    await click(q(host, "bukti-kas-gabung-btn"));
    await pilih(q(host, "bukti-kas-gabung-account-select"), "rek_k");
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas/calon", { params: { account_id: "rek_k", direction: "out", entity_id: "ent_ksc" } });
    await click(q(host, "bukti-kas-gabung-cek-cash_11"));
    expect(q(host, "bukti-kas-gabung-submit").disabled).toBe(true);   // satu kas: pakai tombol per baris
    await click(q(host, "bukti-kas-gabung-cek-cash_12"));
    expect(teks(q(host, "bukti-kas-gabung-total"))).toContain("55.000");
    await submit(host, "bukti-kas-gabung-submit");
    const [[url, body, cfg]] = posts("/bukti-kas");
    expect([url, body]).toEqual(["/api/bukti-kas", { cash_ids: ["cash_11", "cash_12"] }]);
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^bkvg-/);
    expect(teks(q(host, "bukti-kas-number-bkv_9"))).toBe("KSC/BKK-2611-0001");   // bukti baru langsung dibuka
  });

  test("Transaksi Kas: tombol Bukti kas per baris hanya untuk cash_voucher.view; bagian Bukti kas ikut", async () => {
    const KAS = { id: "cash_1", number: "KSC/CASH-00057", direction: "out", amount: 41600, status: "posted", ref_type: "manual",
      cash_type: "kas_kecil", entity_id: "ent_ksc", category: "operasional", description: "Ongkos", txn_date: "2026-11-30" };
    routeGet({ "/cash-transactions/summary": { kas_kecil: {}, kas_besar: {}, kas_kecil_per_entity: {} },
      "/cash-transactions": { items: [KAS], total: 1 }, "/entities": ENT, "/bukti-kas": { items: [], total: 0, page: 1, page_size: 25 },
      "/bukti-kas/kas/cash_1": { cash_id: "cash_1", bukti: null } });
    let host = await mount(<CashManagementView currentUser={user({ cash: ["view"] })} selectedEntity="ent_ksc" />);
    expect(q(host, "cash-row-cash_1")).not.toBeNull();
    await click(q(host, "cash-row-cash_1"));        // G7-L4: Bukti kas di jendela rincian baris
    expect(q(document.body, "cash-bukti-cash_1")).toBeNull();
    expect(q(host, "bukti-kas-section")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await mount(<CashManagementView currentUser={user({ cash: ["view"], cash_voucher: ["view"] })} selectedEntity="ent_ksc" />);
    expect(q(host, "bukti-kas-section")).not.toBeNull();
    await click(q(host, "cash-row-cash_1"));
    await click(q(document.body, "cash-bukti-cash_1"));
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas/kas/cash_1");
    expect(q(host, "bukti-kas-modal")).not.toBeNull();
  });
});

describe("Rekonsiliasi Bank & rincian jurnal", () => {
  const LINE = (id, status, extra = {}) => ({ id, status, direction: "out", amount: 6500, stmt_date: "2026-11-30",
    description: "biaya adm", allocations: [], matched_txns: status === "matched" ? [{ id: "cash_05", number: "KSC/CASH-0005", allocated: 6500 }] : [],
    suggestions: [], ...extra });
  test("baris tercocok punya tombol Bukti kas (cash_voucher.view) → bukti kas kas baris itu", async () => {
    routeGet({ "/bukti-kas/mutasi/stl_1": { line_id: "stl_1", status: "matched", bukti: [], kas_belum: [ITEM("cash_05", 6500)], bisa_buat: true } });
    const props = { lines: [LINE("stl_1", "matched"), LINE("stl_2", "unmatched")], busy: "", onAction: () => {}, onOpenMatch: () => {},
      onReload: () => {}, onError: () => {}, onNotify: () => {}, canEdit: false, userId: "usr_fin" };
    let host = await mount(<ReconLinesTable {...props} perms={{ cash: ["view"] }} />);
    await click(q(host, "recon-line-stl_1"));
    expect(q(host, "recon-bukti-stl_1")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await mount(<ReconLinesTable {...props} perms={{ cash: ["view"], cash_voucher: ["view", "create"] }} />);
    await click(q(host, "recon-line-stl_2"));
    expect(q(host, "recon-bukti-stl_2")).toBeNull();   // belum tercocok = belum ada kas
    await click(q(host, "recon-line-stl_1"));
    await click(q(host, "recon-bukti-stl_1"));
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas/mutasi/stl_1");
    expect(q(host, "bukti-kas-buat")).not.toBeNull();
  });

  test("G5-fix M-1: baris titipan dana (kas masuk titipan) punya tombol Bukti kas; titipan tanpa kas tidak", async () => {
    routeGet({ "/bukti-kas/mutasi/stl_3": { line_id: "stl_3", status: "holding", bukti: [],
      kas_belum: [{ ...ITEM("cash_07", 350000), direction: "in" }], bisa_buat: true } });
    const titip = (id, cash) => LINE(id, "holding", { direction: "in", amount: 350000, holding_remaining: 350000,
      holding: cash ? { cash_txn_id: cash, cash_number: "KSC/CASH-0007" } : {} });
    const props = { lines: [titip("stl_3", "cash_07"), titip("stl_4", "")], busy: "", onAction: () => {},
      onOpenMatch: () => {}, onReload: () => {}, onError: () => {}, onNotify: () => {}, canEdit: false, userId: "usr_fin" };
    const host = await mount(<ReconLinesTable {...props} perms={{ cash: ["view"], cash_voucher: ["view", "create"] }} />);
    await click(q(host, "recon-line-stl_4"));
    expect(q(host, "recon-bukti-stl_4")).toBeNull();
    await click(q(host, "recon-line-stl_3"));
    await click(q(host, "recon-bukti-stl_3"));
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas/mutasi/stl_3");
    expect(q(host, "bukti-kas-buat")).not.toBeNull();
  });

  test("jurnal kas + currentUser berizin → Bukti Kas Keluar dari registri (cetak cepat disembunyikan); tanpa currentUser = cetak cepat", async () => {
    const JE = { id: "je_1", number: "JE-0042", date: "2026-11-30", description: "Kas keluar", created_by: "Fina",
      source_type: "cash_transaction", source_id: "cash_07", entity_id: "ent_ksc", source_doc: null, total_debit: 41600, total_credit: 41600,
      lines: [{ account_code: "6-4000", account_name: "Beban", debit: 41600, credit: 0 },
        { account_code: "1-1110", account_name: "Kas Kecil", debit: 0, credit: 41600 }] };
    const sm = () => ({ label: "Transaksi kas", tone: "" });
    routeGet({ "/bukti-kas/kas/cash_07": { cash_id: "cash_07", bukti: null } });
    let host = await mount(<JournalDetailModal je={JE} sourceMeta={sm} entities={ENT} onClose={() => {}} />);
    expect(q(host, "gl-print-payment-voucher")).not.toBeNull();
    expect(q(host, "gl-journal-bukti-kas")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await mount(<JournalDetailModal je={JE} sourceMeta={sm} entities={ENT} onClose={() => {}}
      currentUser={user({ cash_voucher: ["view"] })} />);
    expect(q(host, "gl-print-payment-voucher")).toBeNull();
    expect(teks(q(host, "gl-journal-bukti-kas")).trim()).toBe("Bukti Kas Keluar");
    await click(q(host, "gl-journal-bukti-kas"));
    expect(mockGet).toHaveBeenCalledWith("/api/bukti-kas/kas/cash_07");
    expect(q(host, "bukti-kas-modal")).not.toBeNull();
  });
});
