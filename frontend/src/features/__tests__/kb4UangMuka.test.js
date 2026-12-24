// Kas & Bank bagian 4 (Tugas 4b) — layar uang muka: Kas Kecil › Uang muka terbuka (chip; uang muka karyawan & pemasok vs
// saldo akun, selisih + keterangan) dan Kas & Bank › Pindah saldo uang muka pemasok (tab tersembunyi; pratinjau per
// pemasok, penahan berkalimat, Siapkan / Setujui / Tolak / Lanjutkan, tombol mati beralasan, riwayat usulan). Rancangan
// `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.4–§5.6. Izin menyembunyikan aksi (bukan nama peran);
// sidik yang dilihat dikirim saat menyetujui; angka berubah sejak disiapkan = Setujui mati dengan kalimat server.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PettyCashView from "../pettycash/PettyCashView";
import UangMukaPemasokView from "../finance/cutover/UangMukaPemasokView";
import { PESAN_ANGKA_BERUBAH, alasanTidakBisaSiapkan, tombolPenahan } from "../finance/cutover/uangMukaPemasokShared";
import { checkValueText } from "../finance/ClosingChecklistPanel";
import { sourceLabel } from "../finance/glSourceLabels";
import { HUB_TABS } from "../../config/hubTabs";
import { queueLink } from "../approvals/inboxTabs";
import { ViewPresetProvider } from "../../context/ViewPresetContext";
import { notifySuccess } from "../../utils/feedback";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a),
    patch: () => Promise.resolve({ data: {} }), put: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />,
  formatDateId: (v) => v,
}));
const mockAskConfirm = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAskConfirm(...a),
  askReason: (...a) => mockAskReason(...a),
  askText: jest.fn(async () => null),
  askChoice: jest.fn(async () => null),
  REASON_MIN_LENGTH: 5,
  default: {},
}));
const mockGo = jest.fn();
const mockCanOpen = jest.fn(() => true);
jest.mock("../../context/AppNavContext", () => ({
  __esModule: true,
  useAppNav: () => ({ go: mockGo, canOpen: (v) => mockCanOpen(v), openDocument: () => {}, previewsEnabled: true,
    openDocPreview: () => {} }),
}));
jest.mock("../../utils/feedback", () => ({ __esModule: true, notifySuccess: jest.fn(), notifyError: jest.fn(),
  notifyInfo: jest.fn(), notifyWarning: jest.fn() }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\u00a0/g, " ") : null);
const rp = (n) => new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(n)
  .replace(/\u00a0/g, " ");
async function flush() {
  for (let i = 0; i < 4; i += 1) {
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
async function submit(host, id) {
  const btn = q(host, id);
  await act(async () => { btn.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await flush();
}
const gets = (akhiran) => mockGet.mock.calls.filter(([u]) => String(u).endsWith(akhiran));
const posts = (akhiran) => mockPost.mock.calls.filter(([u]) => String(u).endsWith(akhiran));
const galat = (status, detail) => ({ __galat: { response: { status, data: { detail } } } });
/** Rute GET palsu: akhiran URL → data (fungsi = dipanggil tiap kali; `galat()` = ditolak). */
function routeGet(peta) {
  mockGet.mockImplementation((url) => {
    const kunci = Object.keys(peta).filter((k) => String(url).endsWith(k)).sort((a, b) => b.length - a.length)[0];
    if (!kunci) return Promise.resolve({ data: [] });
    const isi = typeof peta[kunci] === "function" ? peta[kunci]() : peta[kunci];
    return isi && isi.__galat ? Promise.reject(isi.__galat) : Promise.resolve({ data: isi });
  });
}

// Tiap layar baru dirender tanpa galat/peringatan React di konsol.
let galatKonsol;
beforeEach(() => { galatKonsol = jest.spyOn(console, "error").mockImplementation(() => {}); mockCanOpen.mockImplementation(() => true); });
afterEach(async () => {
  for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
  const panggilan = galatKonsol.mock.calls.map((c) => String(c[0]).slice(0, 200));
  galatKonsol.mockRestore();
  mockGet.mockReset(); mockPost.mockReset(); mockAskConfirm.mockReset(); mockAskReason.mockReset(); mockGo.mockReset();
  notifySuccess.mockReset(); document.body.innerHTML = "";
  expect(panggilan).toEqual([]);
});

// ── Kas Kecil › Uang muka terbuka ────────────────────────────────────────────────────────────────────────────────────
const WL = { items: [], total: 0, page: 1, page_size: 25, stage_counts: {} };
const SEMUA_IZIN = { cash_advance: ["view", "create"], cash_settlement: ["view"], cash: ["view"], accounting: ["view", "manage"] };
const PD = (id, number, dicairkan, lpj, sisa, extra = {}) => ({ id, number, kegiatan: `Kegiatan ${number}`, status: lpj ? "settled" : "disbursed",
  dicairkan, dipertanggungjawabkan: lpj, sisa, lpj_number: lpj ? `LPJ-${number}` : "", lpj_jatuh_tempo: lpj ? "" : "2026-12-05", ...extra });
const BARIS_PEMASOK = [
  { supplier_id: "sup_a", nama: "Pemasok Alfa", dari_kas: 3000000, dipotong_terjurnal: 1000000, dari_kasus: 500000, refund_kasus: 200000, sisa: 2300000 },
  { supplier_id: "sup_b", nama: "Pemasok Beta", dari_kas: 400000, dipotong_terjurnal: 0, dari_kasus: 0, refund_kasus: 0, sisa: 400000 },
];
const INFO = [{ supplier_id: "sup_a", nama: "Pemasok Alfa", advance_balance: 3300000, sisa: 2300000,
  kalimat: "Saldo uang muka di kartu pemasok Pemasok Alfa Rp 3.300.000 (semua PT, tidak berkurang oleh potongan kontrabon) berbeda dengan buku pembantu PT ini Rp 2.300.000 — hanya keterangan." }];
const UMT_PINDAH = {
  entity_id: "ent_ksc", pt: "Sukacita", pemasok_pindah: true, aktif_sejak: "2026-11-28T02:00:00Z",
  karyawan: { akun: "1-1400", total: 1100000, pemegang: [
    { pemegang: { jenis: "pengguna", id: "usr_sari", nama: "Sari Staf" }, total: 1100000,
      pd: [PD("ca1", "KSC/PD-0001", 1000000, 0, 1000000), PD("ca2", "KSC/PD-0002", 300000, 200000, 100000)] },
    { pemegang: { jenis: "karyawan", id: "emp_9", nama: "Joko Sopir" }, total: 0, pd: [] },
  ].filter((g) => g.pd.length) },
  pemasok: { akun: "1-1410", baris: BARIS_PEMASOK, total: 2700000, advance_balance_info: INFO },
  akun: [
    { akun: "1-1400", nama: "Uang Muka", saldo: 1160000, daftar: 1100000, selisih: 60000, isi: ["karyawan"],
      keterangan: "Akun ini juga memuat biaya dibayar dimuka; selisih sebesar biaya dibayar dimuka itu wajar." },
    { akun: "1-1410", nama: "Uang Muka Pemasok", saldo: 2700000, daftar: 2700000, selisih: 0, isi: ["pemasok"], keterangan: "" },
  ],
};
const UMT_BELUM = {
  ...UMT_PINDAH, pemasok_pindah: false, aktif_sejak: "",
  pemasok: { akun: "1-1400", baris: [], total: 0, advance_balance_info: [] },
  akun: [{ akun: "1-1400", nama: "Uang Muka", saldo: 1100000, daftar: 1100000, selisih: 0, isi: ["karyawan", "pemasok"],
    keterangan: "Akun ini masih memuat uang muka pemasok sampai PT ini memindah saldonya ke akun Uang Muka Pemasok (Pindah saldo uang muka pemasok). Akun ini juga memuat biaya dibayar dimuka; selisih sebesar biaya dibayar dimuka itu wajar." }],
};
const kasKecil = (perms, entity = "ent_ksc", preset = null) => {
  const el = <PettyCashView currentUser={{ role: "x", permissions: perms }} selectedEntity={entity} entities={[]} />;
  return mount(preset ? <ViewPresetProvider preset={preset}>{el}</ViewPresetProvider> : el);
};

describe("Kas Kecil — Uang muka terbuka", () => {
  test("chip ketiga hanya untuk cash.view; dimuat saat dipilih; saldo akun vs daftar dengan selisih + keterangan", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": UMT_PINDAH });
    const host = await kasKecil(SEMUA_IZIN);
    expect([...q(host, "pc-bagian").querySelectorAll("button")].map((t) => t.textContent))
      .toEqual(["Pengajuan dana", "Dana tetap", "Uang muka terbuka"]);
    expect(gets("/uang-muka/terbuka")).toHaveLength(0);
    await click(q(host, "pc-bagian-uang-muka-terbuka"));
    expect(mockGet).toHaveBeenCalledWith("/api/uang-muka/terbuka", { params: { entity_id: "ent_ksc" } });
    expect(q(host, "pc-title")).toBeNull();
    expect(teks(q(host, "umt-mode"))).toBe("Sukacita memakai akun uang muka pemasok 1-1410 sejak 28 Nov 2026.");
    const a1400 = q(host, "umt-account-1-1400");
    expect(teks(a1400)).toContain("1-1400 · Uang Muka");
    expect(teks(a1400)).toContain("uang muka karyawan");
    expect(teks(a1400)).toContain(rp(1160000));
    expect(teks(q(host, "umt-account-diff-1-1400"))).toBe(rp(60000));
    expect(q(host, "umt-account-diff-1-1400").className).toContain("text-kn-warning-text");
    expect(teks(q(host, "umt-account-note-1-1400"))).toContain("biaya dibayar dimuka");
    expect(teks(q(host, "umt-account-diff-1-1410"))).toBe("—");
    expect(q(host, "umt-account-note-1-1410")).toBeNull();
  });

  test("tenggat lewat di Uang muka terbuka memakai lencana yang sama dengan daftar Kas Kecil (tangkapan KB-4 temuan 1)", async () => {
    const umt = JSON.parse(JSON.stringify(UMT_PINDAH));
    const pd = umt.karyawan.pemegang[0].pd[0];
    Object.assign(pd, { lpj_jatuh_tempo: "2026-11-25", tenggat_status: "lewat", tenggat_hari_lewat: 3 });
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": umt });
    const host = await kasKecil(SEMUA_IZIN);
    await click(q(host, "pc-bagian-uang-muka-terbuka"));
    expect(teks(q(host, `umt-pd-tenggat-${pd.id}`))).toBe("Lewat 3 hari");
  });

  test("uang muka karyawan per pemegang (jumlah pemegang, tenggat, LPJ bersisa) dan pemasok per pemasok + keterangan kartu", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": UMT_PINDAH });
    const host = await kasKecil(SEMUA_IZIN);
    await click(q(host, "pc-bagian-uang-muka-terbuka"));
    const pd1 = teks(q(host, "umt-pd-ca1"));
    expect(pd1).toContain("Sari Staf");
    expect(pd1).toContain("KSC/PD-0001");
    expect(pd1).toContain("05 Des 2026");   // tenggat LPJ ditulis pemformat tanggal baku
    expect(teks(q(host, "umt-pd-sisa-ca1"))).toBe(rp(1000000));
    const pd2 = teks(q(host, "umt-pd-ca2"));
    expect(pd2).not.toContain("Sari Staf");   // nama pemegang sekali per kelompok
    expect(pd2).toContain("LPJ-KSC/PD-0002");
    expect(pd2).toContain(rp(200000));
    expect(pd2).toContain("LPJ terjurnal — sisa belum kembali");
    // Nomor PD = DocLink jenis `cash_advance` (belum di registri pratinjau → teks biasa, bukan tautan mati).
    expect(q(host, "umt-pd-number-ca1")).toBeNull();
    expect(teks(q(host, "umt-pd-number-ca1-text"))).toBe("KSC/PD-0001");
    expect(teks(q(host, "umt-holder-total-usr_sari"))).toContain(`Jumlah Sari Staf${rp(1100000)}`);
    expect(teks(q(host, "umt-employee-total"))).toBe(rp(1100000));
    const alfa = teks(q(host, "umt-supplier-row-sup_a"));
    expect(alfa).toContain("Pemasok Alfa");
    expect(alfa).toContain(rp(3000000));
    expect(alfa).toContain(`−${rp(1000000)}`);
    expect(alfa).toContain(`−${rp(200000)}`);
    expect(teks(q(host, "umt-supplier-sisa-sup_a"))).toBe(rp(2300000));
    expect(teks(q(host, "umt-supplier-row-sup_b"))).toContain("—");   // kolom nol tidak ditonjolkan
    expect(teks(q(host, "umt-supplier-total"))).toBe(rp(2700000));
    expect(teks(q(host, "umt-card-info-sup_a"))).toBe(INFO[0].kalimat);
  });

  test("PT belum memindah: satu baris 1-1400 berisi karyawan + pemasok dengan catatan; tautan alat hanya accounting.manage", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": UMT_BELUM });
    let host = await kasKecil(SEMUA_IZIN, "ent_ksc", { view: "petty-cash", bagian: "uang-muka-terbuka", nonce: 4 });
    expect(q(host, "pc-bagian-uang-muka-terbuka").getAttribute("aria-pressed")).toBe("true");   // preset butir tutup buku
    expect(teks(q(host, "umt-mode"))).toBe("Sukacita belum memisah uang muka pemasok — akun 1-1400 memuat uang muka karyawan dan pemasok.");
    expect(teks(q(host, "umt-account-1-1400"))).toContain("uang muka karyawan + uang muka pemasok");
    expect(teks(q(host, "umt-account-note-1-1400"))).toContain("masih memuat uang muka pemasok sampai PT ini memindah saldonya");
    expect(q(host, "umt-account-1-1410")).toBeNull();
    expect(teks(q(host, "umt-supplier-empty"))).toBe("Tidak ada uang muka pemasok yang terbuka di PT ini.");
    await click(q(host, "umt-open-cutover"));
    expect(mockGo).toHaveBeenCalledWith("uang-muka-pemasok");
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await kasKecil({ cash: ["view"] }, "ent_ksc", { view: "petty-cash", bagian: "uang-muka-terbuka", nonce: 5 });
    expect(q(host, "umt-view")).not.toBeNull();
    expect(q(host, "umt-open-cutover")).toBeNull();   // tanpa Akuntansi tingkat kelola: tanpa tautan alat
  });

  test("tanpa cash.view (peran PD/LPJ saja): tanpa chip, preset uang muka membuka Pengajuan dana, rute tidak dipanggil", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": UMT_PINDAH });
    const host = await kasKecil({ cash_advance: ["view", "create"], cash_settlement: ["view"] }, "ent_ksc",
      { view: "petty-cash", bagian: "uang-muka-terbuka", nonce: 6 });
    expect(q(host, "pc-bagian")).toBeNull();
    expect(q(host, "pc-title")).not.toBeNull();
    expect(gets("/uang-muka/terbuka")).toHaveLength(0);
  });

  test("Semua PT: petunjuk memilih PT tanpa memanggil rute; galat server tampil dengan Coba lagi", async () => {
    routeGet({ "/petty-cash/worklist": WL, "/expense-categories": [], "/uang-muka/terbuka": UMT_PINDAH });
    let host = await kasKecil({ cash: ["view"] }, "all", { view: "petty-cash", bagian: "uang-muka-terbuka", nonce: 7 });
    expect(teks(q(host, "umt-pick-entity"))).toContain("Pilih satu PT");
    expect(gets("/uang-muka/terbuka")).toHaveLength(0);
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    routeGet({ "/uang-muka/terbuka": galat(500, "Server sibuk.") });
    host = await kasKecil({ cash: ["view"] }, "ent_ksc", { view: "petty-cash", bagian: "uang-muka-terbuka", nonce: 8 });
    expect(teks(q(host, "umt-error"))).toContain("Server sibuk.");
    routeGet({ "/uang-muka/terbuka": UMT_PINDAH });
    await click([...q(host, "umt-error").querySelectorAll("button")].find((b) => /coba lagi/i.test(b.textContent)));
    expect(q(host, "umt-error")).toBeNull();
    expect(q(host, "umt-accounts")).not.toBeNull();
  });
});

// ── Pindah saldo uang muka pemasok ───────────────────────────────────────────────────────────────────────────────────
const PV = {
  entity_id: "ent_ksc", pt: "Sukacita", aktif: false, aktif_sejak: "", baris: BARIS_PEMASOK, total: 2700000,
  advance_balance_info: INFO, saldo_1_1400: 3800000, akun_1_1400: "1-1400", akun_pemasok: "1-1410", saldo_akun_pemasok: 0,
  penahan: [], baris_jurnal: [{ account_code: "1-1410", debit: 2700000, credit: 0 }, { account_code: "1-1400", debit: 0, credit: 2700000 }],
  sidik: "sidik_a", bisa_siapkan: true, alasan: "", usulan: null, usulan_terakhir: null,
};
const USULAN = { id: "pum_ent_ksc_001", entity_id: "ent_ksc", label: "Pindah saldo uang muka pemasok Sukacita", status: "menunggu",
  total: 2700000, sidik: "sidik_a", akun_1_1400: "1-1400", disiapkan_oleh: "Sinta", disiapkan_oleh_id: "usr_sinta",
  disiapkan_pada: "2026-11-28T01:00:00Z", kontrol: { dua_orang: true, sendiri: false, ditolak: false, pesan: "" },
  jejak: [{ aksi: "siapkan", oleh: "Sinta", pada: "2026-11-28T01:00:00Z", catatan: "Total dipindah Rp 2.700.000" }] };
const DENGAN_USULAN = { ...PV, bisa_siapkan: false, usulan: USULAN, usulan_terakhir: USULAN,
  alasan: "Usulan pindah saldo uang muka pemasok Sukacita yang disiapkan Sinta masih menunggu persetujuan. Setujui atau tolak dulu." };
const izinPenuh = { accounting: ["view", "manage"], cash: ["view"], supplier: ["view"] };
const alat = (perms = izinPenuh, entity = "ent_ksc") => mount(
  <UangMukaPemasokView currentUser={{ role: "finance", permissions: perms }} selectedEntity={entity} />);
const URL_PV = "/uang-muka-pemasok/pindah/ent_ksc/pratinjau";

describe("Pindah saldo uang muka pemasok — pratinjau, siapkan, setujui dengan sidik", () => {
  test("tanpa accounting.manage: layar hanya memberi tahu, pratinjau tidak diminta; Semua PT: petunjuk memilih PT", async () => {
    routeGet({ [URL_PV]: PV });
    let host = await alat({ cash: ["view"], accounting: ["view"] });
    expect(teks(q(host, "pum-no-access"))).toContain("'Akuntansi' tingkat kelola");
    expect(q(host, "pum-prepare")).toBeNull();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    host = await alat(izinPenuh, "all");
    expect(teks(q(host, "pum-pick-entity"))).toContain("Pilih satu PT");
    expect(gets("/pratinjau")).toHaveLength(0);
  });

  test("pratinjau: per pemasok, keterangan kartu, akun sekarang & sesudah, rencana jurnal; Siapkan = satu konfirmasi → POST siapkan", async () => {
    routeGet({ [URL_PV]: PV });
    mockAskConfirm.mockResolvedValue(true);
    mockPost.mockResolvedValue({ data: USULAN });
    const host = await alat();
    expect(teks(q(host, "pum-mode"))).toBe(`Sukacita belum memisah uang muka pemasok · akan dipindah ${rp(2700000)}`);
    expect(teks(q(host, "pum-suppliers-sisa-sup_a"))).toBe(rp(2300000));
    expect(teks(q(host, "pum-suppliers-total"))).toBe(rp(2700000));
    expect(teks(q(host, "pum-card-info-sup_a"))).toBe(INFO[0].kalimat);
    expect(teks(q(host, "pum-account-after-1-1400"))).toBe(rp(1100000));   // 3.800.000 − 2.700.000 (sisa uang muka karyawan)
    expect(teks(q(host, "pum-account-after-1-1410"))).toBe(rp(2700000));
    expect(q(host, "ps-journal").querySelector("thead").textContent).not.toMatch(/Keterangan/);   // tanpa kolom kosong
    expect(teks(q(host, "ps-journal"))).toContain("1-1410");
    expect(q(host, "pum-prepare").disabled).toBe(false);
    expect(q(host, "pum-prepare-why")).toBeNull();
    expect(teks(q(host, "pum-proposals-empty"))).toContain("Belum ada usulan");
    await click(q(host, "pum-prepare"));
    const tanya = mockAskConfirm.mock.calls[0][0];
    expect(tanya.message.replace(/\u00a0/g, " ")).toContain(`Uang muka pemasok ${rp(2700000)} di Sukacita (2 pemasok)`);
    expect(tanya.message).toContain("dari akun 1-1400 ke akun 1-1410");
    expect(posts("/uang-muka-pemasok/pindah/ent_ksc/siapkan")).toHaveLength(1);
    expect(notifySuccess).toHaveBeenCalledWith(`Usulan ${USULAN.label} disiapkan — menunggu persetujuan orang lain.`);
    expect(gets(URL_PV)).toHaveLength(2);   // dimuat ulang sesudah disiapkan
  });

  test("Siapkan dibatalkan di konfirmasi: tidak ada POST; galat siapkan tampil di bilah galat layar", async () => {
    routeGet({ [URL_PV]: PV });
    mockAskConfirm.mockResolvedValueOnce(false);
    const host = await alat();
    await click(q(host, "pum-prepare"));
    expect(mockPost).not.toHaveBeenCalled();
    mockAskConfirm.mockResolvedValueOnce(true);
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: "Usulan pindah saldo uang muka pemasok Sukacita baru saja disiapkan orang lain. Muat ulang." } } });
    await click(q(host, "pum-prepare"));
    expect(teks(q(host, "pum-action-error"))).toContain("baru saja disiapkan orang lain");
  });

  test("penahan berkalimat: Siapkan mati dengan alasan di sebelahnya, kalimat server utuh, tombol ke layar penyelesainya", async () => {
    const penahan = [
      { jenis: "kontrabon_belum_dibayar", nomor: "CB-7", kalimat: "Kontrabon CB-7 (Pemasok Alfa) memuat potongan uang muka pemasok Rp 100.000 yang belum dibayar. Bayar atau batalkan kontrabonnya dulu." },
      { jenis: "kas_tertunda", nomor: "KAS-9", kalimat: "Jurnal kas uang muka pemasok KAS-9 (Rp 50.000, tagihan BILL-1) belum terbit atau sedang dibatalkan. Ulangi di Keuangan › Posting Gagal, atau tunggu pembatalannya selesai." },
      { jenis: "potongan_gagal", nomor: "CB-8", kalimat: "Jurnal potongan uang muka pemasok Rp 10.000 kontrabon CB-8 belum terbit. Ulangi di Keuangan › Posting Gagal." },
    ];
    routeGet({ [URL_PV]: { ...PV, penahan, bisa_siapkan: false, alasan: penahan.map((p) => p.kalimat).join(" ") } });
    mockCanOpen.mockImplementation((v) => v !== "contra-bons");   // layar yang tidak bisa dibuka → tanpa tombol
    const host = await alat();
    expect(q(host, "pum-prepare").disabled).toBe(true);
    expect(teks(q(host, "pum-prepare-why"))).toBe("Belum bisa disiapkan: 3 hal harus diselesaikan dulu — rinciannya di bawah.");
    expect(teks(q(host, "pum-holds"))).toContain("Pindah saldo belum bisa disiapkan sampai hal berikut selesai:");
    penahan.forEach((p, i) => expect(teks(q(host, `pum-hold-${i}`))).toBe(p.kalimat));
    expect(q(host, "pum-open-contra-bons")).toBeNull();
    await click(q(host, "pum-open-posting-failures"));
    expect(mockGo).toHaveBeenCalledWith("posting-failures");
    expect(tombolPenahan(penahan).map((t) => t.view)).toEqual(["contra-bons", "posting-failures"]);
  });

  test("peringatan pratinjau (M11): tampil berkalimat server, tidak menahan Siapkan", async () => {
    const peringatan = [{ jenis: "saldo_1400_di_bawah_pd", kalimat: "Sesudah dipindah, saldo 1-1400 PT ini (Rp 200.000) lebih kecil dari uang muka karyawan terbuka (Rp 500.000)." }];
    routeGet({ [URL_PV]: { ...PV, peringatan } });
    const host = await alat();
    expect(teks(q(host, "pum-warnings"))).toContain(peringatan[0].kalimat);
    expect(q(host, "pum-prepare").disabled).toBe(false);
  });

  test("PT sudah pindah: Siapkan mati (tanggal baku), pemeriksa akun = buku pembantu, tanpa rencana jurnal, usulan disetujui + jurnal", async () => {
    const selesai = { ...USULAN, status: "disetujui", total_dipindah: 2730000, journal_entry_id: "je_1", journal_number: "JE-77",
      susulan_journal_entry_id: "je_2", susulan_journal_number: "JE-78", disetujui_oleh: "Bayu", disetujui_pada: "2026-11-28T03:00:00Z" };
    const pvAktif = { ...PV, aktif: true, aktif_sejak: "2026-11-28T03:00:00Z", saldo_akun_pemasok: 2700000, saldo_1_1400: 1100000,
      baris_jurnal: [], bisa_siapkan: false, alasan: "Sukacita sudah memakai akun uang muka pemasok sendiri sejak 2026-11-28. Pindah saldo hanya sekali per PT.",
      usulan: null, usulan_terakhir: selesai };
    routeGet({ [URL_PV]: pvAktif, "/gl/journal/je_1": { id: "je_1", number: "JE-77", lines: [], entity_id: "ent_ksc", date: "2026-11-28" } });
    const host = await alat();
    expect(q(host, "pum-prepare").disabled).toBe(true);
    expect(teks(q(host, "pum-prepare-why"))).toBe("Sukacita sudah memakai akun uang muka pemasok sendiri sejak 28 Nov 2026 — pindah saldo hanya sekali per PT.");
    expect(teks(q(host, "pum-mode"))).toBe(`Sukacita memakai akun uang muka pemasok 1-1410 sejak 28 Nov 2026 · dipindah ${rp(2730000)} (jurnal JE-77)`);
    expect(teks(q(host, "pum-active-check"))).toBe(`Saldo akun 1-1410 sama dengan buku pembantu uang muka pemasok (${rp(2700000)}).`);
    // M16 — keadaan cocok = status (bukan bilah sukses permanen).
    expect(q(host, "pum-active-ok")).not.toBeNull();
    expect(host.querySelector(".notice-bar.success")).toBeNull();
    expect(q(host, "pum-sec-journal")).toBeNull();
    expect(q(host, "pum-account-after-1-1400")).toBeNull();
    expect(teks(q(host, "pum-proposal-status-pum_ent_ksc_001"))).toContain("Disetujui");
    expect(teks(q(host, "pum-proposal-amount-pum_ent_ksc_001"))).toBe(rp(2730000));
    expect(teks(q(host, "pum-proposal-susulan-pum_ent_ksc_001"))).toBe("JE-78");
    expect(q(host, "pum-approve-pum_ent_ksc_001")).toBeNull();
    await click(q(host, "pum-proposal-journal-pum_ent_ksc_001"));
    expect(mockGet).toHaveBeenCalledWith("/api/gl/journal/je_1");
    expect(q(document.body, "gl-journal-detail")).not.toBeNull();
    // Selisih nyata sesudah pindah diperingatkan.
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    routeGet({ [URL_PV]: { ...pvAktif, saldo_akun_pemasok: 2750000 } });
    const host2 = await alat();
    expect(teks(q(host2, "pum-active-check"))).toContain(`berselisih ${rp(50000)} dengan buku pembantu uang muka pemasok ${rp(2700000)}`);
    expect(q(host2, "pum-active-check").className).toContain("warning");
  });

  test("usulan menunggu, penyiap sendiri: Setujui mati dengan kalimat kontrol (membungkus); Tolak memakai alasan; riwayat usulan", async () => {
    const pesan = "Pindah saldo uang muka pemasok harus diputuskan orang lain: Anda yang mengajukannya.";
    const sendiri = { ...USULAN, kontrol: { dua_orang: true, sendiri: true, ditolak: true, pesan } };
    routeGet({ [URL_PV]: { ...DENGAN_USULAN, usulan: sendiri, usulan_terakhir: sendiri } });
    mockAskReason.mockResolvedValue("angka belum dicek");
    mockPost.mockResolvedValue({ data: { ...USULAN, status: "ditolak" } });
    const host = await alat();
    expect(q(host, "pum-prepare").disabled).toBe(true);
    expect(teks(q(host, "pum-prepare-why"))).toBe(DENGAN_USULAN.alasan);
    expect(q(host, "pum-approve-pum_ent_ksc_001").disabled).toBe(true);
    const why = q(host, "pum-approve-why-pum_ent_ksc_001");
    expect(teks(why)).toBe(pesan);
    expect(why.closest("td").classList.contains("text-right")).toBe(true);
    expect(why.className).toContain("whitespace-normal");
    expect(teks(q(host, "pum-history-0"))).toMatch(/^Disiapkan · Sinta · .* — Total dipindah Rp 2\.700\.000$/);
    await click(q(host, "pum-reject-pum_ent_ksc_001"));
    expect(mockAskReason.mock.calls[0][0]).toMatchObject({ reasonMinLength: 5, danger: true });
    expect(posts("/uang-muka-pemasok/pindah/pum_ent_ksc_001/tolak")[0][1]).toEqual({ alasan: "angka belum dicek" });
    expect(notifySuccess).toHaveBeenCalledWith(`Usulan ${USULAN.label} ditolak.`);
  });

  test("Setujui: pratinjau dimuat ULANG saat pop-up dibuka dan sidik yang dilihat dikirim; sukses menyebut jurnal", async () => {
    let n = 0;
    routeGet({ [URL_PV]: () => { n += 1; return n === 1 ? DENGAN_USULAN : { ...DENGAN_USULAN, total: 2700000 }; } });
    mockPost.mockResolvedValue({ data: { ...USULAN, status: "disetujui", journal_number: "JE-77" } });
    const host = await alat();
    await click(q(host, "pum-approve-pum_ent_ksc_001"));
    expect(gets(URL_PV)).toHaveLength(2);
    expect(teks(q(document.body, "pum-approve-total"))).toBe(rp(2700000));
    expect(q(document.body, "pum-approve-why")).toBeNull();
    expect(q(document.body, "pum-approve-submit").disabled).toBe(false);
    await submit(document.body, "pum-approve-submit");
    expect(posts("/uang-muka-pemasok/pindah/pum_ent_ksc_001/setujui")[0][1]).toEqual({ sidik: "sidik_a" });
    expect(notifySuccess).toHaveBeenCalledWith("Pindah saldo uang muka pemasok Sukacita disetujui — jurnal JE-77.");
    expect(q(document.body, "pum-approve-form")).toBeNull();
  });

  test("Setujui mati beralasan bila angka berubah sejak disiapkan atau penahan muncul saat dimuat ulang", async () => {
    let urutan = [DENGAN_USULAN, { ...DENGAN_USULAN, sidik: "sidik_b", total: 2750000 }];
    routeGet({ [URL_PV]: () => urutan.shift() || DENGAN_USULAN });
    const host = await alat();
    await click(q(host, "pum-approve-pum_ent_ksc_001"));
    expect(teks(q(document.body, "pum-approve-why"))).toBe(PESAN_ANGKA_BERUBAH);
    expect(q(document.body, "pum-approve-submit").disabled).toBe(true);
    expect(teks(q(document.body, "pum-approve-summary"))).toContain(`(saat disiapkan ${rp(2700000)})`);
    await submit(document.body, "pum-approve-submit");
    expect(mockPost).not.toHaveBeenCalled();
    for (const r of roots.splice(0)) await act(async () => { r.unmount(); });
    document.body.innerHTML = "";
    const tahan = { jenis: "kasus_tertunda", nomor: "FC-3", kalimat: "Penyelesaian kasus FC-3 (uang muka pemasok) belum tuntas — jurnalnya belum terbit. Ulangi di Keuangan › Posting Gagal." };
    urutan = [DENGAN_USULAN, { ...DENGAN_USULAN, penahan: [tahan] }];
    const host2 = await alat();
    await click(q(host2, "pum-approve-pum_ent_ksc_001"));
    expect(teks(q(document.body, "pum-approve-why"))).toBe(tahan.kalimat);
    expect(q(document.body, "pum-approve-submit").disabled).toBe(true);
  });

  test("409 saat menyetujui: kalimat server tampil di pop-up dan angka dimuat ulang (penahan baru ikut tampil)", async () => {
    const tahan = { jenis: "potongan_gagal", nomor: "CB-8", kalimat: "Jurnal potongan uang muka pemasok Rp 10.000 kontrabon CB-8 belum terbit. Ulangi di Keuangan › Posting Gagal." };
    const urutan = [DENGAN_USULAN, DENGAN_USULAN, { ...DENGAN_USULAN, penahan: [tahan] }];
    routeGet({ [URL_PV]: () => urutan.shift() || DENGAN_USULAN });
    const kalimat = `Pindah saldo uang muka pemasok Sukacita belum bisa disetujui: ${tahan.kalimat}`;
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: kalimat } } });
    const host = await alat();
    await click(q(host, "pum-approve-pum_ent_ksc_001"));
    await submit(document.body, "pum-approve-submit");
    expect(teks(q(document.body, "pum-approve-form"))).toContain(kalimat);
    expect(gets(URL_PV)).toHaveLength(3);
    expect(teks(q(document.body, "pum-approve-why"))).toBe(tahan.kalimat);
    expect(q(document.body, "pum-approve-submit").disabled).toBe(true);
  });

  test("usulan terhenti (jurnal susulan gagal): peringatan, galat susulan, Lanjutkan berkonfirmasi → POST setujui tanpa sidik", async () => {
    const terhenti = { ...USULAN, status: "memproses", susulan_gl_status: "failed", susulan_gl_error: "Periode tertutup", kontrol: undefined };
    routeGet({ [URL_PV]: { ...PV, aktif: true, aktif_sejak: "2026-11-28T03:00:00Z", saldo_akun_pemasok: 2600000, bisa_siapkan: false,
      alasan: "x", baris_jurnal: [], usulan: terhenti, usulan_terakhir: terhenti } });
    mockAskConfirm.mockResolvedValue(true);
    mockPost.mockResolvedValue({ data: { ...USULAN, status: "disetujui" } });
    const host = await alat();
    expect(teks(q(host, "pum-active-unfinished"))).toContain("belum selesai");
    expect(q(host, "pum-active-check")).toBeNull();
    expect(teks(q(host, "pum-proposal-susulan-error-pum_ent_ksc_001"))).toBe("Jurnal susulan gagal: Periode tertutup");
    await click(q(host, "pum-resume-pum_ent_ksc_001"));
    expect(posts("/uang-muka-pemasok/pindah/pum_ent_ksc_001/setujui")[0][1]).toEqual({ sidik: "" });
    expect(notifySuccess).toHaveBeenCalledWith("Pindah saldo uang muka pemasok Sukacita dilanjutkan.");
  });

  test("ganti PT cepat: jawaban pratinjau PT lama yang terlambat tidak ditampilkan dengan label PT baru", async () => {
    let lepasLama;
    const pvKanda = { ...PV, entity_id: "ent_kanda", baris: [{ ...BARIS_PEMASOK[1], supplier_id: "sup_k", nama: "Pemasok Kanda" }] };
    mockGet.mockImplementation((url) => {
      if (url.endsWith(URL_PV)) return new Promise((r) => { lepasLama = r; });
      if (url.endsWith("/uang-muka-pemasok/pindah/ent_kanda/pratinjau")) return Promise.resolve({ data: pvKanda });
      return Promise.resolve({ data: [] });
    });
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    roots.push(root);
    const view = (e) => <UangMukaPemasokView currentUser={{ role: "finance", permissions: izinPenuh }} selectedEntity={e} />;
    await act(async () => { root.render(view("ent_ksc")); });
    await act(async () => { root.render(view("ent_kanda")); });
    await flush();
    expect(q(host, "pum-suppliers-row-sup_k")).not.toBeNull();
    await act(async () => { lepasLama({ data: PV }); });
    await flush();
    expect(q(host, "pum-suppliers-row-sup_k")).not.toBeNull();
    expect(q(host, "pum-suppliers-row-sup_a")).toBeNull();
  });
});

// ── Pendaftaran layar ────────────────────────────────────────────────────────────────────────────────────────────────
describe("Pendaftaran: tab tersembunyi, antrean, butir tutup buku, label jurnal", () => {
  test("tab hub Kas & Bank tetap enam tampak; Pindah saldo uang muka pemasok di Pengaturan Keuangan", () => {
    const tabs = HUB_TABS["cash-bank"];
    expect(tabs.filter((t) => !t.hidden).map((t) => t.label)).toEqual(
      ["Rekening & Saldo", "Transaksi Kas", "Rekonsiliasi", "Kas Kecil", "Titipan Sales", "Pindah Dana"]);
    // G7-L4 — alat sekali pakai pindah ke Pengaturan › Keuangan & Pajak.
    expect(tabs.find((t) => t.view === "uang-muka-pemasok")).toBeUndefined();
    expect(HUB_TABS["settings-finance"].find((t) => t.view === "uang-muka-pemasok")).toMatchObject({ label: "Uang Muka Pemasok" });
  });

  test("antrean persetujuan membuka layarnya; butir tutup buku bersatuan; label sumber jurnal; alasan bawaan tanpa izin", () => {
    expect(queueLink({ key: "pindah_uang_muka_pemasok", view: "uang-muka-pemasok" }, () => true)).toEqual({ view: "uang-muka-pemasok" });
    expect(checkValueText({ key: "uang_muka_cocok", status: "warning", value: 1 })).toBe("1 masalah");
    expect(checkValueText({ key: "uang_muka_cocok", status: "warning", value: 3 })).toBe("3 masalah");
    expect(checkValueText({ key: "uang_muka_cocok", status: "ok", value: 0 })).toBe("");
    expect(sourceLabel("pindah_uang_muka_pemasok")).toBe("Pindah Saldo Uang Muka Pemasok");
    expect(alasanTidakBisaSiapkan(PV, { canManage: false })).toBe("Menyiapkan pindah saldo butuh akses Akuntansi tingkat kelola.");
    expect(alasanTidakBisaSiapkan(PV, { canManage: true })).toBe("");
  });
});
