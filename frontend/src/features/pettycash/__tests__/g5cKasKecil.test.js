// G5-C (KK-1) Tugas 6 — layar Kas Kecil › Pengeluaran & › Reimbursement. Rancangan
// `docs/superpowers/plans/2026-11-29-g5-c-kas-kecil-bkk.md` Tugas 6. Izin menyembunyikan aksi (bukan nama peran);
// form uang ber-Idempotency-Key; nominal di atas batas → tombol "Ajukan"; pengaju tidak memutus sendiri; anulir & tolak
// beralasan; bayar klaim jalur Finance; kas yang terbit (nomor kas, jurnal, bukti kas) di rincian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PettyCashView from "../PettyCashView";
import { REF_LABEL } from "../../purchasing/CashManagementView";
import { butuhOrangKedua } from "../kasKecilDokumenParts";
import { catatanOrangKedua } from "../PengeluaranKasKecilView";
import { ViewPresetProvider } from "../../../context/ViewPresetContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />,
  formatDateId: (v) => v,
}));
jest.mock("../../../components/KNMonthPicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />,
  formatPeriodId: (v) => `periode ${v}`,
}));
jest.mock("../../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, disabled }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      {!options.some((o) => o.value === "") && <option value="" />}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});
const mockAskConfirm = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAskConfirm(...a),
  askReason: (...a) => mockAskReason(...a),
  askText: jest.fn(async () => null),
  askChoice: jest.fn(async () => null),
  REASON_MIN_LENGTH: 5,
  default: {},
}));
jest.mock("../../../context/AppNavContext", () => ({
  __esModule: true,
  useAppNav: () => ({ go: () => {}, canOpen: () => true, openDocument: () => {}, previewsEnabled: true, openDocPreview: () => {} }),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/ /g, " ") : null);
async function flush() {
  for (let i = 0; i < 5; i += 1) {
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
async function ketik(el, nilai) {
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
}
async function submit(host, id) {
  const btn = q(host, id);
  await act(async () => { btn.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await flush();
}
const gets = (akhiran) => mockGet.mock.calls.filter(([u]) => String(u).endsWith(akhiran));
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
  galatKonsol = jest.spyOn(console, "error").mockImplementation(() => {});
  mockAskConfirm.mockImplementation(async () => true);
  mockAskReason.mockImplementation(async () => "nota tidak terbaca");
  mockPost.mockImplementation(async (url) => ({ data: { id: "x", status: "ok", url } }));
});
afterEach(async () => {
  for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
  const panggilan = galatKonsol.mock.calls.map((c) => String(c[0]).slice(0, 200));
  galatKonsol.mockRestore();
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset(); mockAskConfirm.mockReset(); mockAskReason.mockReset();
  document.body.innerHTML = "";
  expect(panggilan).toEqual([]);
});

// ── data ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
const ENT = [{ id: "ent_ksc", code: "KSC", name: "PT Kain Sukacita" }];
const WL = { items: [], total: 0, page: 1, page_size: 25, stage_counts: {} };
const KAT = [{ code: "transportasi", label: "Transportasi", active: true }, { code: "atk", label: "ATK", active: true }];
const REK = [{ id: "rek_k", name: "Kas Kecil KSC", entity_id: "ent_ksc", account_type: "cash", cash_type: "kas_kecil", is_active: true },
  { id: "rek_b", name: "BCA KSC", entity_id: "ent_ksc", account_type: "bank", cash_type: "kas_besar", is_active: true,
    bank_name: "BCA", account_number: "111" }];
const ATURAN_PE = { lampiran: "tidak", batas_tanpa_tagihan: 0, min_orang: "1", batas_orang_kedua: 1000000 };
const PENGAJU = { id: "usr_ani", name: "Ani Kasir" };
const PE = (id, extra = {}) => ({ id, number: `KSC/EXP-0000${id.slice(-1)}`, entity_id: "ent_ksc", status: "draf",
  status_label: "Draf", tanggal: "2026-11-30", uraian: "Bensin antar sample", pihak: "", amount: 50000, ppn_termasuk: 0,
  category: "transportasi", category_label: "Transportasi", account_id: "rek_k", account_name: "Kas Kecil KSC",
  pengaju: PENGAJU, lampiran: [], ...extra });
const PE_LIST = (rows) => ({ items: rows, total: rows.length, page: 1, page_size: 25,
  status_counts: { draf: 1, menunggu_persetujuan: 1, dicatat: 0, ditolak: 0, dibatalkan: 0, dianulir: 0 } });
const RMB = (id, extra = {}) => ({ id, number: `KSC/RMB-0000${id.slice(-1)}`, entity_id: "ent_ksc", status: "diajukan",
  karyawan: { jenis: "pengguna", id: "usr_ani", nama: "Ani Kasir" }, total: 200000, cara_bayar: "finance",
  cara_bayar_label: "Dibayar Finance", periode_gaji: "", created_at: "2026-11-30T03:00:00Z", pengaju: PENGAJU, lampiran: [],
  lines: [{ tanggal: "2026-11-29", category: "transportasi", category_label: "Transportasi", uraian: "Bensin", amount: 150000 },
    { tanggal: "2026-11-30", category: "atk", category_label: "ATK", uraian: "Materai", amount: 50000 }], ...extra });
const ATURAN_RMB = { cara_bayar: ["finance", "slip_gaji"], lampiran: "tidak", min_orang: "1", batas_orang_kedua: 0 };

const user = (perms, id = "usr_ani", name = "Ani Kasir") => ({ id, name, role: "x", permissions: perms });
const kasKecil = (u, preset = null) => {
  const el = <PettyCashView currentUser={u} selectedEntity="ent_ksc" entities={ENT} />;
  return mount(preset ? <ViewPresetProvider preset={preset}>{el}</ViewPresetProvider> : el);
};
const chips = (host) => [...q(host, "pc-bagian").querySelectorAll("button")].map((t) => t.textContent);

// ── chip bagian ───────────────────────────────────────────────────────────────────────────────────────────────────────
describe("Kas Kecil — chip Pengeluaran & Reimbursement", () => {
  test("chip menurut izin view; dimuat saat dipilih; satu-satunya bagian berizin = tanpa chip", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([PE("exp_1")]) });
    let host = await kasKecil(user({ cash_advance: ["view"], petty_expense: ["view"], reimbursement: ["view"] }));
    expect(chips(host)).toEqual(["Pengajuan dana", "Pengeluaran", "Reimbursement"]);
    expect(gets("/kas-kecil/pengeluaran")).toHaveLength(0);
    await click(q(host, "pc-bagian-pengeluaran"));
    expect(mockGet).toHaveBeenCalledWith("/api/kas-kecil/pengeluaran", { params: { page: 1, page_size: 25, entity_id: "ent_ksc" } });
    expect(teks(q(host, "pe-row-status-exp_1"))).toBe("Draf");
    expect(q(host, "pe-create-btn")).toBeNull();   // tanpa petty_expense.create
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";

    host = await kasKecil(user({ cash_advance: ["view"] }));
    expect(q(host, "pc-bagian")).toBeNull();
    host = await kasKecil(user({ petty_expense: ["view", "create"] }));
    expect(q(host, "pc-bagian")).toBeNull();
    expect(q(host, "pe-view")).not.toBeNull();
    expect(q(host, "pe-create-btn")).not.toBeNull();
    expect(q(host, "petty-cash-no-access")).toBeNull();
  });

  test("preset Pusat Persetujuan membuka bagian dengan saringan status", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([]),
      "/kas-kecil/reimbursement": { items: [], total: 0, page: 1, page_size: 25, status_counts: {} } });
    const perms = { cash_advance: ["view"], petty_expense: ["view", "approve"], reimbursement: ["view", "approve"] };
    await kasKecil(user(perms), { view: "petty-cash", bagian: "pengeluaran", status: "menunggu_persetujuan", nonce: 1 });
    expect(mockGet).toHaveBeenCalledWith("/api/kas-kecil/pengeluaran",
      { params: { page: 1, page_size: 25, status: "menunggu_persetujuan", entity_id: "ent_ksc" } });
    mockGet.mockClear();
    await kasKecil(user(perms), { view: "petty-cash", bagian: "reimbursement", status: "diajukan", nonce: 2 });
    expect(mockGet).toHaveBeenCalledWith("/api/kas-kecil/reimbursement",
      { params: { page: 1, page_size: 25, status: "diajukan", entity_id: "ent_ksc" } });
  });
});

// ── Pengeluaran ───────────────────────────────────────────────────────────────────────────────────────────────────────
describe("Kas Kecil › Pengeluaran", () => {
  const perms = { petty_expense: ["view", "create"] };
  test("form: rekening kas kecil, kategori, nominal → draf ber-Idempotency-Key; catatan batas lokasi", async () => {
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([]), "/bank-accounts": REK,
      "/kas-kecil/pengeluaran/aturan": ATURAN_PE, "/kas-kecil/pengeluaran/exp_9": PE("exp_9") });
    mockPost.mockImplementation(async () => ({ data: PE("exp_9") }));
    const host = await kasKecil(user(perms));
    await click(q(host, "pe-create-btn"));
    expect(q(host, "pe-form")).not.toBeNull();
    expect(mockGet).toHaveBeenCalledWith("/api/bank-accounts", { params: { entity_id: "ent_ksc" } });
    expect(mockGet).toHaveBeenCalledWith("/api/kas-kecil/pengeluaran/aturan",
      { params: { entity_id: "ent_ksc", account_id: "rek_k" } });   // rekening kas kecil tunggal terisi otomatis
    await ketik(q(host, "pe-form-category"), "transportasi");
    await ketik(q(host, "pe-form-uraian"), "Bensin antar sample");
    await ketik(q(host, "pe-form-amount"), "1500000");
    expect(teks(q(host, "pe-form-note"))).toBe("Di atas Rp 1.000.000 untuk lokasi rekening ini — pengeluaran menunggu persetujuan orang kedua.");
    await ketik(q(host, "pe-form-amount"), "50000");
    expect(teks(q(host, "pe-form-note"))).toBe("Sampai Rp 1.000.000 langsung dicatat; di atasnya menunggu persetujuan orang kedua.");
    await submit(host, "pe-form-submit");
    const [[url, body, cfg]] = posts("/kas-kecil/pengeluaran");
    expect(url).toBe("/api/kas-kecil/pengeluaran");
    expect(body).toEqual({ tanggal: expect.any(String), account_id: "rek_k", category: "transportasi",
      uraian: "Bensin antar sample", amount: 50000, pihak: "", ppn_termasuk: 0 });
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^pe-/);
    expect(teks(q(host, "pe-detail-number"))).toBe("KSC/EXP-00009");   // rincian dibuka sesudah simpan
    expect(teks(q(host, "pe-toast"))).toContain("disimpan sebagai draf");
  });

  test("rincian draf: di bawah batas = Catat, di atas batas = Ajukan; catat bertanya dulu lalu POST /catat", async () => {
    const doc = PE("exp_1");
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": () => PE_LIST([doc]),
      "/kas-kecil/pengeluaran/aturan": ATURAN_PE, "/kas-kecil/pengeluaran/exp_1": () => doc });
    const host = await kasKecil(user(perms));
    await click(q(host, "pe-open-exp_1"));
    expect(teks(q(host, "pe-catat-btn")).trim()).toBe("Catat");
    expect(q(host, "pe-lampiran-unggah")).not.toBeNull();
    expect(teks(q(host, "pe-lampiran-kosong"))).toContain("Belum ada bukti");
    await click(q(host, "pe-catat-btn"));
    expect(mockAskConfirm.mock.calls[0][0].title).toBe("Catat KSC/EXP-00001?");
    const [[url, body, cfg]] = posts("/exp_1/catat");
    expect([url, body]).toEqual(["/api/kas-kecil/pengeluaran/exp_1/catat", {}]);
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^pec-/);
    expect(gets("/kas-kecil/pengeluaran/exp_1").length).toBeGreaterThan(1);   // rincian dibaca ulang sesudah aksi
  });

  test("di atas batas → tombol Ajukan; bukti wajib (di_atas_batas) tampil berwarna peringatan", async () => {
    const doc = PE("exp_2", { amount: 1500000 });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([doc]),
      "/kas-kecil/pengeluaran/aturan": { ...ATURAN_PE, lampiran: "di_atas_batas" }, "/kas-kecil/pengeluaran/exp_2": doc });
    const host = await kasKecil(user(perms));
    await click(q(host, "pe-open-exp_2"));
    expect(teks(q(host, "pe-catat-btn")).trim()).toBe("Ajukan");
    expect(teks(q(host, "pe-detail-note"))).toContain("menunggu persetujuan orang kedua");
    expect(teks(q(host, "pe-lampiran-kosong"))).toContain("Bukti wajib dilampirkan");
    await click(q(host, "pe-catat-btn"));
    expect(mockAskConfirm.mock.calls[0][0].title).toBe("Ajukan KSC/EXP-00002 ke orang kedua?");
    expect(posts("/exp_2/catat")).toHaveLength(1);
  });

  test("menunggu: penyetuju (bukan pengaju) Setujui/Tolak beralasan; pengaju hanya melihat kalimat", async () => {
    const doc = PE("exp_3", { status: "menunggu_persetujuan", amount: 1500000 });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([doc]), "/kas-kecil/pengeluaran/exp_3": doc });
    const penyetuju = user({ petty_expense: ["view", "approve"] }, "usr_budi", "Budi Manajer");
    let host = await kasKecil(penyetuju);
    await click(q(host, "pe-open-exp_3"));
    expect(q(host, "pe-approve-btn")).not.toBeNull();
    await click(q(host, "pe-reject-btn"));
    expect(mockAskReason.mock.calls[0][0].title).toBe("Tolak KSC/EXP-00003?");
    expect(posts("/exp_3/reject")[0][1]).toEqual({ alasan: "nota tidak terbaca" });
    await click(q(host, "pe-approve-btn"));
    expect(posts("/exp_3/approve")).toHaveLength(1);
    expect(q(host, "pe-batal-btn")).toBeNull();   // bukan pengaju & tanpa void

    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ petty_expense: ["view", "create", "approve"] }));
    await click(q(host, "pe-open-exp_3"));
    expect(q(host, "pe-approve-btn")).toBeNull();
    expect(teks(q(host, "pe-tunggu-orang-lain"))).toContain("disetujui atau ditolak oleh orang lain");
    expect(q(host, "pe-batal-btn")).not.toBeNull();   // pengaju boleh membatalkan pengajuannya
  });

  test("dicatat: kas, jurnal, bukti kas tampil; Anulir beralasan hanya untuk petty_expense.void", async () => {
    const doc = PE("exp_4", { status: "dicatat", cash_number: "KSC/CASH-00012", account_code: "6-4000",
      kas: { id: "cash_1", number: "KSC/CASH-00012", status: "posted", gl_status: "posted", journal_entry_id: "je_1",
        journal_entry_number: "JE-0042", bukti_kas_id: "bkv_1", bukti_kas_number: "KSC/BKK-2611-0001" } });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([doc]), "/kas-kecil/pengeluaran/exp_4": doc });
    let host = await kasKecil(user({ petty_expense: ["view"] }));
    await click(q(host, "pe-open-exp_4"));
    expect(teks(q(host, "pe-kas-number"))).toBe("KSC/CASH-00012");
    expect(teks(q(host, "pe-kas-journal"))).toBe("Jurnal JE-0042");
    expect(teks(q(host, "pe-kas-bukti"))).toBe("Bukti kas KSC/BKK-2611-0001");
    expect(teks(q(host, "pe-detail-category"))).toBe("Transportasi · akun 6-4000");
    expect(q(host, "pe-anulir-btn")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ petty_expense: ["view", "void"] }, "usr_fin", "Fina"));
    await click(q(host, "pe-open-exp_4"));
    await click(q(host, "pe-anulir-btn"));
    expect(mockAskReason.mock.calls[0][0]).toMatchObject({ title: "Anulir KSC/EXP-00004?", reasonRequired: true });
    expect(posts("/exp_4/anulir")[0][1]).toEqual({ alasan: "nota tidak terbaca" });
  });

  test("G5-C R2 (N5): pengeluaran yang membuat saldo minus (pengaturan peringatkan) menampilkan peringatannya", async () => {
    const doc = PE("exp_5", { status: "dicatat",
      saldo_peringatan: "Saldo buku Kas Kecil KSC hanya Rp 50.000, kurang dari pengeluaran Rp 80.000: saldo buku kas kecil jadi minus." });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/pengeluaran": PE_LIST([doc]), "/kas-kecil/pengeluaran/exp_5": doc });
    const host = await kasKecil(user({ petty_expense: ["view"] }));
    await click(q(host, "pe-open-exp_5"));
    expect(teks(q(host, "pe-saldo-peringatan"))).toContain("jadi minus");
  });

  test("pembantu: butuh orang kedua & kalimat catatan", () => {
    expect(butuhOrangKedua({ min_orang: "2", batas_orang_kedua: 0 }, 1)).toBe(true);
    expect(butuhOrangKedua({ min_orang: "1", batas_orang_kedua: 0 }, 9e9)).toBe(false);
    expect(butuhOrangKedua({ min_orang: "1", batas_orang_kedua: 1000000 }, 1000000)).toBe(false);
    expect(butuhOrangKedua({ min_orang: "1", batas_orang_kedua: 1000000 }, 1000001)).toBe(true);
    expect(catatanOrangKedua({ min_orang: "1", batas_orang_kedua: 0 }, 5)).toBe("");
    expect(catatanOrangKedua({ min_orang: "2" }, 5)).toContain("Semua pengeluaran kas kecil PT ini");
    expect(REF_LABEL.petty_expense).toBe("pengeluaran kas kecil");
    expect(REF_LABEL.reimbursement_claim).toBe("klaim reimbursement");
  });
});

// ── Reimbursement ─────────────────────────────────────────────────────────────────────────────────────────────────────
describe("Kas Kecil › Reimbursement", () => {
  const RMB_LIST = (rows) => ({ items: rows, total: rows.length, page: 1, page_size: 25,
    status_counts: { draf: 0, diajukan: 1, disetujui: 1, ditolak: 0, dibatalkan: 0, dianulir: 0, belum_dibayar: 1 } });

  test("form: karyawan HR, baris berkategori, slip gaji + periode → draf ber-Idempotency-Key", async () => {
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([]), "/kas-kecil/reimbursement/aturan": ATURAN_RMB,
      "/kas-kecil/reimbursement/karyawan": [{ id: "emp_joko", code: "EMP-01", name: "Joko Sopir" }],
      "/kas-kecil/reimbursement/rmb_9": RMB("rmb_9", { status: "draf" }) });
    mockPost.mockImplementation(async () => ({ data: RMB("rmb_9", { status: "draf" }) }));
    const host = await kasKecil(user({ reimbursement: ["view", "create"] }));
    await click(q(host, "rmb-create-btn"));
    expect(mockGet).toHaveBeenCalledWith("/api/kas-kecil/reimbursement/karyawan", { params: { entity_id: "ent_ksc" } });
    expect([...q(host, "rmb-form-oleh").querySelectorAll("option")].map((o) => o.textContent))
      .toEqual(["", "Saya sendiri (Ani Kasir)", "Joko Sopir · EMP-01"]);
    await ketik(q(host, "rmb-form-oleh"), "emp_joko");
    expect(q(host, "rmb-form-line-category-0").value).toBe("transportasi");   // kategori aktif pertama
    await ketik(q(host, "rmb-form-line-uraian-0"), "Tol antar sample");
    await ketik(q(host, "rmb-form-line-amount-0"), "75000");
    await click(q(host, "rmb-form-line-tambah"));
    await ketik(q(host, "rmb-form-line-category-1"), "atk");
    await ketik(q(host, "rmb-form-line-uraian-1"), "Materai");
    await ketik(q(host, "rmb-form-line-amount-1"), "10000");
    expect(teks(q(host, "rmb-form-total"))).toContain("85.000");
    expect(q(host, "rmb-form-periode")).toBeNull();
    await ketik(q(host, "rmb-form-cara"), "slip_gaji");
    await ketik(q(host, "rmb-form-periode"), "2026-12");
    await submit(host, "rmb-form-submit");
    const [[url, body, cfg]] = posts("/kas-kecil/reimbursement");
    expect(url).toBe("/api/kas-kecil/reimbursement");
    expect(body).toEqual({ karyawan: { jenis: "karyawan", id: "emp_joko" }, cara_bayar: "slip_gaji", periode_gaji: "2026-12",
      catatan: "", lines: [{ tanggal: expect.any(String), category: "transportasi", uraian: "Tol antar sample", amount: 75000 },
        { tanggal: expect.any(String), category: "atk", uraian: "Materai", amount: 10000 }] });
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^rmb-/);
    expect(teks(q(host, "rmb-detail-number"))).toBe("KSC/RMB-00009");
  });

  test("diajukan: penyetuju Setujui (konfirmasi nominal) / Tolak beralasan; pengaju tidak memutus", async () => {
    const doc = RMB("rmb_1");
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc]), "/kas-kecil/reimbursement/rmb_1": doc });
    let host = await kasKecil(user({ reimbursement: ["view", "approve"] }, "usr_budi", "Budi Manajer"));
    await click(q(host, "rmb-open-rmb_1"));
    expect([...q(host, "rmb-detail-lines").querySelectorAll("tbody tr")].map((tr) => tr.children[1].textContent))
      .toEqual(["Transportasi", "ATK"]);
    await click(q(host, "rmb-approve-btn"));
    expect(mockAskConfirm.mock.calls[0][0].title).toBe("Setujui KSC/RMB-00001?");
    expect(posts("/rmb_1/approve")).toHaveLength(1);
    await click(q(host, "rmb-reject-btn"));
    expect(posts("/rmb_1/reject")[0][1]).toEqual({ alasan: "nota tidak terbaca" });
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ reimbursement: ["view", "create", "approve"] }));
    await click(q(host, "rmb-open-rmb_1"));
    expect(q(host, "rmb-approve-btn")).toBeNull();
    expect(q(host, "rmb-tunggu-orang-lain")).not.toBeNull();
  });

  test("belum dibayar (jalur Finance): Bayar di baris untuk reimbursement.pay → rekening + tanggal, ber-Idempotency-Key", async () => {
    const doc = RMB("rmb_2", { status: "disetujui", gl_status: "posted", hutang: { amount: 200000, status: "open" },
      hutang_label: "Belum dibayar" });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc]), "/kas-kecil/reimbursement/rmb_2": doc,
      "/bank-accounts": REK });
    let host = await kasKecil(user({ reimbursement: ["view"] }));
    expect(q(host, "rmb-pay-rmb_2")).toBeNull();
    expect(teks(q(host, "rmb-row-hutang-rmb_2"))).toBe("Belum dibayar");
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ reimbursement: ["view", "pay"] }, "usr_fin", "Fina"));
    await click(q(host, "rmb-pay-rmb_2"));
    expect(q(host, "rmb-pay-modal")).not.toBeNull();
    expect(mockGet).toHaveBeenCalledWith("/api/bank-accounts", { params: { entity_id: "ent_ksc" } });
    await ketik(q(host, "rmb-pay-date"), "2026-11-30");
    await submit(host, "rmb-pay-submit");
    expect(mockAskConfirm.mock.calls[0][0].title).toBe("Bayar klaim KSC/RMB-00002 ke Ani Kasir?");
    const [[url, body, cfg]] = posts("/rmb_2/bayar");
    expect(url).toBe("/api/kas-kecil/reimbursement/rmb_2/bayar");
    expect(body).toEqual({ account_id: "rek_b", tanggal: "2026-11-30" });   // rekening bank tunggal terisi otomatis
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^rmbp-/);
    expect(teks(q(host, "rmb-toast"))).toContain("dibayar ke Ani Kasir");
  });

  test("G5-fix I-2: dibayar dari kas kecil melebihi saldo (peringatkan) → peringatan di toast dan rincian", async () => {
    const ingat = "Saldo buku Kas Kecil KSC hanya Rp 50.000, kurang dari pembayaran reimbursement Rp 200.000: saldo buku kas "
      + "kecil jadi minus. Periksa saldo di Rekening & Saldo atau isi ulang kas kecil.";
    const doc = RMB("rmb_6", { status: "disetujui", gl_status: "posted", hutang: { amount: 200000, status: "open" },
      hutang_label: "Belum dibayar" });
    const dibayar = { ...doc, hutang: { amount: 200000, status: "paid", saldo_peringatan: ingat }, hutang_label: "Dibayar" };
    let sudah = false;
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": () => RMB_LIST([sudah ? dibayar : doc]),
      "/kas-kecil/reimbursement/rmb_6": dibayar, "/bank-accounts": REK });
    mockPost.mockImplementation(async () => { sudah = true; return { data: dibayar }; });
    const host = await kasKecil(user({ reimbursement: ["view", "pay"] }, "usr_fin", "Fina"));
    await click(q(host, "rmb-pay-rmb_6"));
    await submit(host, "rmb-pay-submit");
    expect(posts("/rmb_6/bayar")).toHaveLength(1);
    expect(teks(q(host, "rmb-toast"))).toContain("jadi minus");
    await click(q(host, "rmb-open-rmb_6"));
    expect(teks(q(host, "rmb-saldo-peringatan"))).toBe(ingat);
  });

  test("slip gaji: status masukan gaji di rincian; Anulir beralasan untuk reimbursement.void", async () => {
    const doc = RMB("rmb_3", { status: "disetujui", cara_bayar: "slip_gaji", cara_bayar_label: "Lewat slip gaji",
      periode_gaji: "2026-12", gl_status: "posted", journal_entry_number: "JE-0050",
      hutang: { amount: 200000, status: "lewat_gaji" }, hutang_label: "Dibayar lewat slip gaji",
      gaji: { status: "approved", status_label: "Disahkan", periode: "2026-12", run_number: "" } });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc]), "/kas-kecil/reimbursement/rmb_3": doc });
    const host = await kasKecil(user({ reimbursement: ["view", "pay", "void"] }, "usr_fin", "Fina"));
    expect(q(host, "rmb-pay-rmb_3")).toBeNull();   // jalur slip gaji tidak dibayar Finance
    await click(q(host, "rmb-open-rmb_3"));
    expect(teks(q(host, "rmb-gaji"))).toBe("Slip gaji periode 2026-12: Disahkan");
    expect(teks(q(host, "rmb-detail-cara"))).toBe("Lewat slip gaji · periode 2026-12");
    expect(q(host, "rmb-bayar-btn")).toBeNull();
    await click(q(host, "rmb-anulir-btn"));
    expect(mockAskReason.mock.calls[0][0].message).toBeTruthy();
    expect(posts("/rmb_3/anulir")[0][1]).toEqual({ alasan: "nota tidak terbaca" });
  });

  test("G5-C R1 (T4 M1): masukan gaji dibatalkan → kalimat, Kirim ulang ke slip gaji (approve) dan Bayar (pay)", async () => {
    const doc = RMB("rmb_4", { status: "disetujui", cara_bayar: "slip_gaji", cara_bayar_label: "Lewat slip gaji",
      periode_gaji: "2026-12", gl_status: "posted", hutang: { amount: 200000, status: "lewat_gaji" },
      gaji: { status: "cancelled", status_label: "Dibatalkan", periode: "2026-12", run_number: "" } });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([{ ...doc, gaji: undefined }]),
      "/kas-kecil/reimbursement/rmb_4": doc,
      "/bank-accounts": REK });
    let host = await kasKecil(user({ reimbursement: ["view"] }, "usr_fin", "Fina"));
    await click(q(host, "rmb-open-rmb_4"));
    expect(teks(q(host, "rmb-gaji-batal"))).toContain("Masukan gaji klaim ini dibatalkan");
    expect(q(host, "rmb-kirim-ulang-btn")).toBeNull();
    expect(q(host, "rmb-bayar-btn")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ reimbursement: ["view", "approve", "pay"] }, "usr_fin", "Fina"));
    await click(q(host, "rmb-open-rmb_4"));
    await click(q(host, "rmb-kirim-ulang-btn"));
    expect(posts("/rmb_4/approve")).toHaveLength(1);
    await click(q(host, "rmb-bayar-btn"));
    expect(q(host, "rmb-pay-modal")).not.toBeNull();
  });

  test("G5-C R2 (N4): kiriman ke slip gaji gagal (hutang terbuka tanpa masukan) → Kirim ulang & Bayar tetap ada", async () => {
    const doc = RMB("rmb_6", { status: "disetujui", cara_bayar: "slip_gaji", periode_gaji: "2026-12", gl_status: "posted",
      hutang: { amount: 200000, status: "open", pay_input_id: "", gaji_error: "Ani sudah tidak aktif sebagai karyawan." } });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc]), "/kas-kecil/reimbursement/rmb_6": doc,
      "/bank-accounts": REK });
    const host = await kasKecil(user({ reimbursement: ["view", "approve", "pay"] }, "usr_fin", "Fina"));
    expect(q(host, "rmb-pay-rmb_6")).not.toBeNull();   // baris daftar juga menawarkan Bayar
    await click(q(host, "rmb-row-rmb_6"));   // baris dibuka (kolom aksi = Bayar)
    expect(teks(q(host, "rmb-gaji-error"))).toContain("sudah tidak aktif");
    expect(q(host, "rmb-kirim-ulang-btn")).not.toBeNull();
  });

  test("G5-C R3 (R2-B1): masukan gaji hidup belum tersambung → tanpa Bayar, Kirim ulang + kalimat", async () => {
    const hutang = { amount: 70000, status: "open", pay_input_id: "", gaji_error: "galat kiriman lama" };
    const baris = RMB("rmb_7", { status: "disetujui", cara_bayar: "slip_gaji", periode_gaji: "2026-12", gl_status: "posted",
      hutang });
    const rinci = { ...baris, gaji: { input_id: "pinp_7", status: "approved", status_label: "Disahkan", periode: "2026-12",
      tersambung: false } };
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([baris]), "/kas-kecil/reimbursement/rmb_7": rinci,
      "/bank-accounts": REK });
    const host = await kasKecil(user({ reimbursement: ["view", "approve", "pay"] }, "usr_fin", "Fina"));
    await click(q(host, "rmb-row-rmb_7"));
    expect(teks(q(host, "rmb-gaji-belum-tersambung"))).toContain("belum tersambung");
    expect(q(host, "rmb-kirim-ulang-btn")).not.toBeNull();
    expect(q(host, "rmb-bayar-btn")).toBeNull();
  });

  test("G5-C R3 (R2-n1): pembalik anulir tertinggal pending tanpa klaim → kalimat + Ulangi (reimbursement.void)", async () => {
    const doc = RMB("rmb_8", { status: "dianulir", cara_bayar: "finance", hutang: { amount: 90000, status: "batal" },
      alasan_anulir: "salah input", anulir_gl_status: "pending" });
    const diproses = { ...doc, id: "rmb_9", number: "KSC/RMB-00009", saga_lock: { token: "t", op: "reimbursement_anulir" } };
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc, diproses]),
      "/kas-kecil/reimbursement/rmb_8": doc, "/kas-kecil/reimbursement/rmb_9": diproses });
    const host = await kasKecil(user({ reimbursement: ["view", "void"] }));
    await click(q(host, "rmb-open-rmb_9"));
    expect(q(host, "rmb-pembalik-gagal")).toBeNull();   // masih diproses: bukan tertinggal
    await click(q(host, "rmb-open-rmb_8"));
    expect(teks(q(host, "rmb-pembalik-gagal"))).toContain("belum terbit");
    await click(q(host, "rmb-ulang-pembalik-btn"));
    expect(posts("/rmb_8/anulir")[0][1]).toEqual({ alasan: "salah input" });
  });

  test("G5-C R2 (N3): jurnal pembalik anulir gagal → kalimat + Ulangi jurnal pembalik (reimbursement.void)", async () => {
    const doc = RMB("rmb_5", { status: "dianulir", cara_bayar: "slip_gaji", hutang: { amount: 200000, status: "batal" },
      alasan_anulir: "klaim ganda", anulir_gl_status: "failed", anulir_gl_error: "akun beban dinonaktifkan" });
    routeGet({ "/expense-categories": KAT, "/kas-kecil/reimbursement": RMB_LIST([doc]), "/kas-kecil/reimbursement/rmb_5": doc });
    let host = await kasKecil(user({ reimbursement: ["view"] }));
    await click(q(host, "rmb-open-rmb_5"));
    expect(teks(q(host, "rmb-pembalik-gagal"))).toContain("akun beban dinonaktifkan");
    expect(q(host, "rmb-ulang-pembalik-btn")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil(user({ reimbursement: ["view", "void"] }));
    await click(q(host, "rmb-open-rmb_5"));
    await click(q(host, "rmb-ulang-pembalik-btn"));
    expect(posts("/rmb_5/anulir")[0][1]).toEqual({ alasan: "klaim ganda" });
  });
});
