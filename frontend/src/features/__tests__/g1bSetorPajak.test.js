// G1-B (TAX-S, 14-RB-04) — layar Keuangan › Pajak › PPN & PPh › tab "Setor pajak" (tanpa peramban):
//  · kartu kewajiban per jenis dari buku besar (Kewajiban · Sudah disetor · Sisa); akun hutang belum diatur → peringatan
//    "posting … akan ditolak"; klik "Lihat setoran" menyaring daftar per jenis;
//  · "Buat setor pajak" mati + alasan tertulis saat Semua PT / tanpa izin; form terisi sisa kewajiban, selisih nominal
//    ditulis ("Boleh, tetap bisa diposting"); kirim draf berkunci;
//  · Posting minta konfirmasi bernominal + PT, kirim berkunci ke /post; Batalkan minta alasan, kirim ke /void;
//  · rincian = pop-up (nomor dokumen = tombol), NTPN bisa diubah;
//  · TaxCenterView: pemegang izin setor pajak saja melihat tab Setor pajak saja dan rekap /tax/summary tidak dibaca.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TaxRemittancePanel, { alasanTidakBisaBuat, galatFormSetor, statusSetor, teksSelisih, TEKS_SEMUA_PT, TEKS_TANPA_IZIN } from "../finance/tax/TaxRemittancePanel";
import TaxCenterView from "../finance/TaxCenterView";
import { AppNavProvider } from "../../context/AppNavContext";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
const mockConfirm = jest.fn();
const mockReason = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
jest.mock("../../services/confirmService", () => ({
  askConfirm: (...a) => mockConfirm(...a), askReason: (...a) => mockReason(...a), REASON_MIN_LENGTH: 5 }));
jest.mock("../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
    <option value="" />
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("../../components/KNDatePicker", () => (p) => (
  <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />));
jest.mock("../../components/AttachmentThumb", () => ({ AttachmentThumb: () => <span /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};   // jsdom: ErrorNotice menggulir ke pesan

const ENT = [{ id: "ent_ksc", legal_name: "PT Kain Sejahtera Cemerlang", short_name: "KSC" }];
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el?.textContent || "").replace(/\u00a0/g, " ");
const SEMUA = { tax_remittance: ["view", "create", "post", "void"] };
async function settle() { for (let i = 0; i < 10; i += 1) await act(async () => {}); }
async function mount(el, { entity = "ent_ksc" } = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <EntityScopeProvider selectedEntity={entity} entities={ENT} canSwitch>
        <AppNavProvider role="finance">{el}</AppNavProvider>
      </EntityScopeProvider>);
  });
  await settle();
  return { host, root };
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await settle();
}
async function ketik(el, nilai) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, nilai); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await settle();
}

const KEW = { entity_id: "ent_ksc", masa: "2026-10", masa_label: "Oktober 2026", items: [
  { jenis: "ppn", nama: "PPN", akun_key: "pajak.hutang_ppn", akun_label: "Hutang PPN (setor PPN)", akun_siap: true,
    akun_kode: "2-1200", akun_bersama: false, kewajiban: 1100000, disetor: 100000, disetor_akun: 100000, sisa: 1000000 },
  { jenis: "pph23", nama: "PPh 23", akun_key: "pajak.hutang_pph23", akun_label: "Hutang PPh 23 (setor PPh 23)",
    akun_siap: false, akun_kode: "", akun_bersama: false, kewajiban: null, disetor: 0, disetor_akun: 0, sisa: null },
] };
const JENIS = { entity_id: "ent_ksc", items: [
  { kode: "ppn", nama: "PPN", akun_key: "pajak.hutang_ppn", akun_label: "Hutang PPN", akun_siap: true, akun_kode: "2-1200" },
  { kode: "pph23", nama: "PPh 23", akun_key: "pajak.hutang_pph23", akun_label: "Hutang PPh 23", akun_siap: false, akun_kode: "" },
] };
const DRAF = { id: "trm_1", number: "KSC/STP-00001", entity_id: "ent_ksc", jenis: "ppn", jenis_nama: "PPN", masa: "2026-10",
  nominal: 1000000, tanggal_setor: "2026-11-10", account_id: "rek_1", account_name: "BCA KSC", cash_type: "kas_besar",
  ntpn: "", catatan: "", status: "draf", gl_status: "", attachments: [] };
const POSTED = { ...DRAF, id: "trm_2", number: "KSC/STP-00002", status: "diposting", gl_status: "posted",
  journal_entry_number: "KSC/JE-00009", cash_txn_number: "KSC/CASH-00011", contra_account_code: "2-1200",
  potret_kewajiban: { kewajiban: 1100000, disetor_akun: 0, sisa: 1100000, selisih: -100000 } };
const REK = [{ id: "rek_1", name: "BCA KSC", entity_id: "ent_ksc", cash_type: "kas_besar", account_type: "bank", is_active: true }];

function rute(list = [DRAF, POSTED]) {
  mockGet.mockImplementation((url, cfg) => {
    if (url.endsWith("/tax/remittances/outstanding")) return Promise.resolve({ data: KEW });
    if (url.endsWith("/tax/remittances/jenis")) return Promise.resolve({ data: JENIS });
    if (url.endsWith("/tax/remittances")) {
      const j = cfg?.params?.jenis;
      const items = list.filter((d) => !j || d.jenis === j);
      return Promise.resolve({ data: { items, total: items.length, page: 1, page_size: 20 } });
    }
    if (url.endsWith("/bank-accounts")) return Promise.resolve({ data: REK });
    if (url.includes("/tax/remittances/")) return Promise.resolve({ data: list.find((d) => url.endsWith(d.id)) || DRAF });
    if (url.endsWith("/tax/periods")) return Promise.resolve({ data: [] });
    return Promise.resolve({ data: {} });
  });
}

beforeEach(() => {
  rute();
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/post")
    ? { ...DRAF, status: "diposting", journal_entry_number: "KSC/JE-00010" } : { ...DRAF, number: "KSC/STP-00003" } }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: DRAF }));
  mockConfirm.mockImplementation(() => Promise.resolve(true));
  mockReason.mockImplementation(() => Promise.resolve("salah ketik nominal"));
  setAccessContext({ role: "x", permissions: SEMUA, view_resources: {}, hidden_views: [] });
});
afterEach(() => { setAccessContext(null); document.body.innerHTML = ""; });

describe("pembantu murni", () => {
  test("alasan tombol buat mati", () => {
    expect(alasanTidakBisaBuat({ canWrite: false, canCreate: true })).toBe(TEKS_SEMUA_PT);
    expect(alasanTidakBisaBuat({ canWrite: true, canCreate: false })).toBe(TEKS_TANPA_IZIN);
    expect(alasanTidakBisaBuat({ canWrite: true, canCreate: true, jenisCount: 0 })).toMatch(/Belum ada jenis/);
    expect(alasanTidakBisaBuat({ canWrite: true, canCreate: true, jenisCount: 3 })).toBe("");
  });
  test("galat form dan selisih", () => {
    expect(galatFormSetor({ jenis: "", masa: "2026-10" })).toMatch(/Pilih jenis/);
    expect(galatFormSetor({ jenis: "ppn", masa: "2026-10", nominal: "0", tanggal_setor: "2026-11-10" })).toMatch(/lebih dari 0/);
    expect(galatFormSetor({ jenis: "ppn", masa: "2026-10", nominal: "1.000.000", tanggal_setor: "2026-11-10" })).toBe("");
    // 1.250.000 − 1.000.000 = 250.000 lebih; 900.000 − 1.000.000 = 100.000 kurang; sama → "".
    expect(teks({ textContent: teksSelisih(1250000, 1000000) })).toBe("Lebih Rp 250.000 dari sisa kewajiban.");
    expect(teks({ textContent: teksSelisih(900000, 1000000) })).toBe("Kurang Rp 100.000 dari sisa kewajiban.");
    expect(teksSelisih(1000000, 1000000)).toBe("");
    expect(teksSelisih(5, null)).toBe("");
  });
  test("status baris berikon + teks", () => {
    expect(statusSetor({ status: "diposting" }).label).toBe("Diposting");
    expect(statusSetor({ status: "memposting", gl_status: "failed" }).label).toBe("Jurnal gagal");
    expect(statusSetor({ status: "batal" }).label).toBe("Dibatalkan");
    expect(statusSetor({ status: "draf" }).label).toBe("Draf");
  });
});

describe("panel Setor pajak", () => {
  test("kartu kewajiban, akun belum diatur, saring per jenis", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    expect(teks(q(host, "setor-card-ppn-kewajiban"))).toBe("Rp 1.100.000");
    expect(teks(q(host, "setor-card-ppn-disetor"))).toBe("Rp 100.000");
    expect(teks(q(host, "setor-card-ppn-sisa"))).toBe("Rp 1.000.000");
    expect(teks(q(host, "setor-card-pph23-belum"))).toMatch(/belum diatur untuk PT ini — posting setor PPh 23 akan ditolak/);
    expect(host.querySelectorAll('[data-testid^="setor-row-trm_"]').length).toBe(2);
    await click(q(host, "setor-card-ppn-saring"));
    const panggil = mockGet.mock.calls.filter(([u]) => u.endsWith("/tax/remittances")).pop();
    expect(panggil[1].params).toMatchObject({ masa: "2026-10", jenis: "ppn" });
  });

  test("putaran 1 — akun terpetakan tetapi akan ditolak (akun kontrol / pemetaan ulang): kartu menyebut sebabnya", async () => {
    const pesan = 'Akun 2-1200 juga akun bawaan "PPN keluaran", yang di KSC dipetakan ke 2-1900.';
    const kew = { ...KEW, items: KEW.items.map((it) => (it.jenis === "ppn" ? { ...it, akun_masalah: pesan } : it)) };
    const asli = mockGet.getMockImplementation();
    mockGet.mockImplementation((url, cfg) => (url.endsWith("/tax/remittances/outstanding")
      ? Promise.resolve({ data: kew }) : asli(url, cfg)));
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    expect(teks(q(host, "setor-card-ppn-masalah"))).toBe(pesan);
    expect(q(host, "setor-card-pph23-masalah")).toBeNull();
  });

  test("batal gagal: pesan tampil dan daftar dimuat ulang", async () => {
    mockPost.mockImplementation(() => Promise.reject({ response: { status: 409, data: { detail: "Kas setor pajak ini sudah dicocokkan dengan mutasi bank — lepaskan dulu di Rekonsiliasi Bank." } } }));
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    const sebelum = mockGet.mock.calls.filter(([u]) => u.endsWith("/tax/remittances")).length;
    await click(q(host, "setor-menu-trm_2"));
    await click(q(document.body, "setor-void-trm_2"));
    expect(teks(q(host, "setor-aksi-error"))).toMatch(/lepaskan dulu/);
    expect(mockGet.mock.calls.filter(([u]) => u.endsWith("/tax/remittances")).length).toBeGreaterThan(sebelum);
  });

  test("Semua PT: tombol buat mati + alasan tertulis, kartu diganti petunjuk", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />, { entity: "all" });
    expect(q(host, "setor-create").disabled).toBe(true);
    expect(teks(q(host, "setor-create-why"))).toBe(TEKS_SEMUA_PT);
    expect(q(host, "setor-all-pt")).not.toBeNull();
  });

  test("tanpa izin buat: tombol mati, tanpa tombol Posting/Batalkan", async () => {
    setAccessContext({ role: "x", permissions: { tax_remittance: ["view"] }, view_resources: {}, hidden_views: [] });
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    expect(teks(q(host, "setor-create-why"))).toBe(TEKS_TANPA_IZIN);
    expect(q(host, "setor-post-trm_1")).toBeNull();
    expect(q(host, "setor-void-trm_1")).toBeNull();
  });

  test("buat draf: nominal terisi sisa, selisih ditulis, kirim berkunci", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    await click(q(host, "setor-create"));
    expect(q(host, "setor-form")).not.toBeNull();
    expect(teks(q(host, "setor-form-sisa"))).toMatch(/Sisa kewajiban \(buku besar\): Rp 1\.000\.000/);
    await ketik(q(host, "setor-form-nominal"), "1.250.000");
    expect(teks(q(host, "setor-form-selisih"))).toMatch(/Lebih Rp 250\.000 dari sisa kewajiban\. Boleh, tetap bisa diposting\./);
    const kirim = host.querySelector('[data-testid="setor-form-submit"]') || [...host.querySelectorAll("button")].find((b) => teks(b) === "Simpan draf");
    await click(kirim);
    const [url, body, cfg] = mockPost.mock.calls[0];
    expect(url).toBe("/api/tax/remittances");
    expect(body).toMatchObject({ jenis: "ppn", masa: "2026-10", nominal: 1250000, account_id: "rek_1" });
    expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
    expect(teks(q(host, "setor-msg"))).toMatch(/Draf KSC\/STP-00003 tersimpan/);
  });

  test("posting: konfirmasi bernominal + PT, kirim berkunci ke /post", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    await click(q(host, "setor-post-trm_1"));
    const arg = mockConfirm.mock.calls[0][0];
    expect(arg.title).toBe("Posting setor PPN KSC/STP-00001?");
    const host2 = document.createElement("div");
    const root2 = createRoot(host2);
    await act(async () => { root2.render(arg.message); });
    expect(teks(host2)).toMatch(/Setor PPN masa .* dari rekening BCA KSC/);
    expect(teks(host2)).toMatch(/Nominal Rp 1\.000\.000 · PT Kain Sejahtera Cemerlang/);
    const [url, , cfg] = mockPost.mock.calls[0];
    expect(url).toBe("/api/tax/remittances/trm_1/post");
    expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
    expect(teks(q(host, "setor-msg"))).toMatch(/diposting: jurnal KSC\/JE-00010/);
  });

  test("posting dibatalkan di dialog: tidak ada kiriman", async () => {
    mockConfirm.mockImplementation(() => Promise.resolve(false));
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    await click(q(host, "setor-post-trm_1"));
    expect(mockPost).not.toHaveBeenCalled();
  });

  test("batalkan: alasan wajib, kirim ke /void", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    await click(q(host, "setor-menu-trm_2"));
    await click(q(document.body, "setor-void-trm_2"));
    expect(mockReason.mock.calls[0][0].title).toBe("Batalkan setor pajak KSC/STP-00002?");
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/tax/remittances/trm_2/void");
    expect(body).toEqual({ reason: "salah ketik nominal" });
  });

  test("rincian pop-up dari nomor: jurnal, potret saat posting, NTPN bisa disimpan", async () => {
    const { host } = await mount(<TaxRemittancePanel period="2026-10" />);
    await click(q(host, "setor-open-trm_2"));
    expect(q(document.body, "setor-detail")).not.toBeNull();
    expect(teks(q(document.body, "setor-detail-jurnal"))).toMatch(/KSC\/JE-00009/);
    expect(teks(q(document.body, "setor-detail-potret"))).toMatch(/Sisa kewajiban Rp 1\.100\.000 · selisih -Rp 100\.000|selisih -Rp\s?100\.000/);
    await ketik(q(document.body, "setor-detail-ntpn"), "0123456789ABCDEF");
    await click(q(document.body, "setor-detail-ntpn-save"));
    expect(mockPatch.mock.calls[0][0]).toBe("/api/tax/remittances/trm_2");
    expect(mockPatch.mock.calls[0][1]).toEqual({ ntpn: "0123456789ABCDEF" });
  });
});

describe("TaxCenterView", () => {
  test("izin setor pajak saja: hanya tab Setor pajak, rekap tidak dibaca", async () => {
    const user = { role: "x", permissions: { tax_remittance: ["view"] } };
    setAccessContext({ role: "x", permissions: user.permissions, view_resources: {}, hidden_views: [] });
    const { host } = await mount(<TaxCenterView currentUser={user} selectedEntity="ent_ksc" />);
    expect(q(host, "tax-tab-setor")).not.toBeNull();
    expect(q(host, "tax-tab-ppn")).toBeNull();
    expect(q(host, "setor-panel")).not.toBeNull();
    expect(mockGet.mock.calls.some(([u]) => u.endsWith("/tax/summary"))).toBe(false);
  });

  test("izin rekap + setor: tiga tab", async () => {
    const user = { role: "x", permissions: { accounting: ["view"], tax_remittance: ["view"] } };
    mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/tax/summary")
      ? { period: "2026-10", periods: ["2026-10"], entity: {}, config: {}, ppn: {}, pph: {} } : [] }));
    const { host } = await mount(<TaxCenterView currentUser={user} selectedEntity="ent_ksc" />);
    expect(["ppn", "pph", "setor"].map((k) => !!q(host, `tax-tab-${k}`))).toEqual([true, true, true]);
  });
});
