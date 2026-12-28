// Sisa kecil MEJA-PERAN (28 Des 2026): A tombol diam sesudah pindah sendiri, B simpanan yang tidak dijawab, D penolakan tetap terbaca,
// E gudang yang dipilih, F penulis nomor telepon.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SalesAdminDesk from "../../../sales_admin/SalesAdminDesk";
import SampleAdminDesk from "../../../samples/SampleAdminDesk";
import RoleDesk from "../../RoleDesk";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";
import PeriksaPesananRingkas from "../../../sales_admin/PeriksaPesananRingkas";
import { tinggalkan } from "../../../../utils/penjagaIsian";
import { MUAT_ULANG_EVENT } from "../../../../utils/refreshSignal";

const { layarSempit, pilih } = require("../../../../../jest/meja");
const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setActiveEntity: () => {}, setAuthToken: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockTanya(...a), askReason: () => Promise.resolve("alasan panjang"), askText: jest.fn(), askChoice: jest.fn(), default: {} }));
jest.mock("../../../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));
jest.mock("../../../sales_admin/SoTrackerCard", () => () => null);
jest.mock("../../../sales_admin/KeepPendingPanel", () => () => null);
jest.mock("../../../sales_admin/CustomerGradeRulesCard", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const tunggu = async (n = 5) => { for (let i = 0; i < n; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };   // eslint-disable-line no-await-in-loop
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(2); };
const ketik = async (id, nilai) => { await act(async () => {
  const el = q(id);
  el.dispatchEvent(new Event("beforeinput", { bubbles: true }));
  Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(el, nilai);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}); await act(async () => { q(id)?.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); }); };
const muatUlang = async () => { await act(async () => { window.dispatchEvent(new Event(MUAT_ULANG_EVENT)); }); await tunggu(); };
/** Tombol di kaki panel yang mengerjakan sesuatu dan bisa ditekan sekarang, termasuk yang dimatikan kerangkanya. */
const hidup = () => [...document.body.querySelectorAll('[data-testid$="-kerja"] footer button')].filter((x) => !/-(lewati|detail-open-full)$/.test(x.dataset.testid) && !x.disabled && !x.closest("fieldset[disabled]"));

let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await tunggu();
  return root;
}
const lepas = async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; };   // eslint-disable-line no-await-in-loop
afterEach(async () => { await lepas(); sessionStorage.clear(); localStorage.clear(); mockGet.mockReset(); mockPost.mockReset(); mockTanya.mockReset(); layarSempit(false); });

const K = [{ id: "barang", nama: "Menahan barang" }, { id: "uang", nama: "Menahan uang" }, { id: "lain", nama: "Lainnya" }];
const so = (n, over) => ({ ref_type: "sales_order", ref_id: `so${n}`, number: `SO-${n}`, title: `Toko ${n}`, value: 1000, age_days: 50 - n, entity_id: "ent_ksc", ...over });
const verify = (n) => so(n, { action: "Periksa & lepas", action_kind: "verify" });
const fulfill = (n) => so(n, { action: "Atur pemenuhan", action_kind: "fulfill", unit: "yard" });
const antrean = (id, rows, over = {}) => ({ id, label: `Antrean ${id}`, kelompok: "barang", count: rows.length, shown: rows.length, total_value: 1, oldest_age_days: 9, rows, ...over });
const PERIKSA = { verifiable: true, ready: true, checks: [], order_preview: { customer_name: "Toko", items: [], totals: {} } };
const RENCANA = (kurang) => ({ entity_id: "ent_ksc", entity_name: "KSC", decisions: [], lines: [{ product_id: "p1", product_name: "Katun", unit: "yard", backorder_qty: kurang, own_available: 0, own_rolls: [], own_by_warehouse: [],
  other_entities: [], incoming_total: 0, planned_qty: 0, proposal: [], stock_elsewhere: [] }] });
const ADMIN = { permissions: { order: ["view", "confirm", "verify", "update"], internal_request: ["view", "convert", "reject"], sales_force: ["assign"], customer: ["view"], sample_order: ["*", "view", "approve_payment", "confirm", "cancel"],
  purchase_requisition: ["view", "approve", "reject"], design_request: ["view"] } };

/** Server tiruan: antreannya bisa diganti di tengah uji, dan muat ulang mejanya bisa ditahan. */
function server({ meja = "/sales-admin/desk", queues, lain = {} }) {
  const s = { queues, tahan: null, meja: 0, lepas: null };
  mockGet.mockImplementation((u) => {
    if (u.includes(meja)) {
      s.meja += 1;
      const isi = { data: { queues: s.queues, kelompok: K, pemegang: {}, not_my_desk: [] } };
      return s.tahan ? new Promise((r) => { s.lepas = () => r({ data: { ...isi.data, queues: s.queues } }); }) : Promise.resolve(isi);
    }
    const k = Object.keys(lain).sort((a, b) => b.length - a.length).find((x) => u.includes(x));
    return Promise.resolve({ data: k ? (typeof lain[k] === "function" ? lain[k]() : lain[k]) : {} });
  });
  return s;
}
const datang = async (s) => { s.tahan = null; await act(async () => { s.lepas(); }); await tunggu(); };
const Admin = (p = {}) => <SalesAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} {...p} />;

const LAIN = { "/verification": PERIKSA, "/fulfillment-plan": () => RENCANA(100), "/purchase-requisitions/": { items: [] } };
const jeda = (ms) => act(async () => { await new Promise((r) => { setTimeout(r, ms); }); });
const tekanDiam = (p = "desk") => act(async () => { q(`${p}-jeda`).dispatchEvent(new MouseEvent("pointerdown", { bubbles: true })); });

// ── A ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
describe.each([["komputer", false], ["HP", true]])("A · %s", (_n, sempit) => {
  beforeEach(() => layarSempit(sempit));
  test("sesudah pindah sendiri tombol kerja diam 1 detik, dan selama masih ditekan-tekan tetap diam", async () => {
    const s = server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2), verify(3)])], lain: LAIN });
    mockPost.mockResolvedValue({ data: { order: {} } });
    await mount(Admin()); await pilih("desk", "so1"); await tunggu();
    expect(q("desk-jeda")).toBeNull(); expect(hidup()).toHaveLength(1);
    s.queues = [antrean("perlu_verifikasi", [verify(2), verify(3)])];
    await klik("verify-submit"); await tunggu();
    expect(teks(q("desk-kerja-nomor"))).toBe("SO-2");
    expect(q("desk-jeda")).not.toBeNull(); expect(hidup()).toHaveLength(0);
    await jeda(700); await tekanDiam(); await jeda(700);
    expect(hidup()).toHaveLength(0);                          // tetikus yang terus ditekan tidak pernah sampai ke pekerjaan kedua
    await jeda(500);
    expect(q("desk-jeda")).toBeNull(); expect(hidup()).toHaveLength(1);
    expect(mockPost).toHaveBeenCalledTimes(1);
  });
  test("memilih baris sendiri: tombolnya langsung hidup", async () => {
    server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2)])], lain: LAIN });
    await mount(Admin()); await pilih("desk", "so2"); await tunggu();
    expect(q("desk-jeda")).toBeNull(); expect(hidup()).toHaveLength(1);
  });
});

test("A · antrean habis lalu lanjut ke antrean lain, dan pekerjaan yang dibuka ulang karena baru sebagian: sama-sama diam dulu", async () => {
  const s = server({ queues: [antrean("perlu_verifikasi", [verify(1)]), antrean("perlu_dipenuhi", [fulfill(5)])], lain: LAIN });
  mockPost.mockResolvedValue({ data: { order: {}, decision: { summary: "Sebagian" } } });
  await mount(Admin()); await pilih("desk", "so1"); await tunggu();
  s.queues = [antrean("perlu_verifikasi", []), s.queues[1]];
  await klik("verify-submit"); await tunggu();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-5"); expect(q("desk-jeda")).not.toBeNull();
  await jeda(1100); expect(q("desk-jeda")).toBeNull();
  await ketik("fulfill-reorder-p1", "5"); await klik("fulfill-submit"); await tunggu();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-5"); expect(q("desk-jeda")).not.toBeNull(); expect(hidup()).toHaveLength(0);
});

// ── B ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("B · server tidak pernah menjawab: sesudah batas waktunya ditulis apa yang harus dilakukan, lalu semua jalan keluar dilepas", async () => {
  server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2)])], lain: LAIN });
  let jawab; mockPost.mockImplementation(() => new Promise((r) => { jawab = r; }));
  await mount(Admin()); await pilih("desk", "so1"); await tunggu();
  await ketik("verify-note", "sudah telepon");
  jest.useFakeTimers();
  try {
    await act(async () => { q("verify-submit").click(); });
    const pergi = jest.fn();
    await act(async () => { jest.advanceTimersByTime(29000); });
    expect(tinggalkan(pergi)).toBe(false); expect(pergi).not.toHaveBeenCalled(); expect(mockTanya).not.toHaveBeenCalled();
    expect(document.body.textContent).not.toContain("belum datang");
    await act(async () => { jest.advanceTimersByTime(1500); });
    const pesan = teks(q("verify-dialog-belum-dijawab"));
    expect(pesan).toContain("Jawaban server belum datang"); expect(pesan).toContain("mungkin sudah tersimpan"); expect(pesan).toMatch(/periksa/i);
    mockTanya.mockResolvedValue(true);
    await act(async () => { tinggalkan(pergi); });
    expect(pergi).toHaveBeenCalledTimes(1);
    expect(mockTanya.mock.calls[0][0].message).toContain("belum pasti tersimpan");   // bukan "belum disimpan": itu tidak diketahui
  } finally { jest.useRealTimers(); }
  await act(async () => { jawab({ data: { order: {} } }); }); await tunggu();
  expect(document.body.textContent).not.toContain("belum datang");                    // jawaban yang telat tetap diterima
});

// ── D ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("D · PR yang kalah cepat: pesan penolakannya tetap terlihat walau formnya berganti tombol Buat PO, hilang saat pindah pekerjaan", async () => {
  const pr = (n, over) => so(n, { ref_type: "purchase_requisition", ref_id: `pr${n}`, number: `PR-${n}`, action: "Buka", action_kind: "open", ...over });
  const s = server({ meja: "/md/desk", queues: [antrean("pr", [pr(1, { badge: "menunggu persetujuan", awaiting_approval: true }), pr(2)])], lain: LAIN });
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: "PR-1 sudah disetujui Dewi pukul 10.12." } } });
  await mount(<RoleDesk desk="md" currentUser={{ permissions: { ...ADMIN.permissions, purchase_order: ["create"] } }} selectedEntity="ent_ksc" onOpenDocument={() => {}} />);
  await pilih("md-desk", "pr1"); await tunggu();
  s.queues = [antrean("pr", [pr(1, { badge: "disetujui · belum direalisasi" }), pr(2)])];
  s.tahan = true;
  await klik("my-approvals-modal-submit"); expect(teks(q("my-approvals-modal-error"))).toContain("sudah disetujui Dewi"); expect(q("md-desk-penolakan")).toBeNull();
  await datang(s);                                             // antrean terbaru tiba: formnya berganti
  expect(q("my-approvals-modal")).toBeNull(); expect(teks(q("md-desk-detail-action"))).toContain("Buat PO");
  expect(teks(q("md-desk-penolakan"))).toBe("PR-1 sudah disetujui Dewi pukul 10.12.");
  await pilih("md-desk", "pr2");
  expect(q("md-desk-penolakan")).toBeNull();
});

// ── E ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("E · gudang yang dipilih memuat barang beberapa PT: PT-nya tertulis; ganti gudang tidak mengabarkan pekerjaan gudang lama 'sudah tidak ada'", async () => {
  const gudang = <RoleDesk desk="warehouse_admin" currentUser={{ permissions: { wms: ["view"] } }} selectedEntity="ent_ksc" onOpenDocument={() => {}} />;
  const baris = (n, over) => ({ ...so(n), ref_type: "wms_task", ref_id: `t${n}`, action: "Buka WMS", action_kind: "open", ...over });
  const s = server({ meja: "/warehouse-admin/desk", queues: [antrean("outbound", [baris(1), baris(2, { entity_id: "ent_kanda" })])], lain: { "/pick-list": { tugas: {}, rolls: [], pending_cuts: [] } } });
  const root = await mount(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }]}>{gudang}</EntityScopeProvider>);
  expect(teks(q("wh-desk-title-t2"))).toContain("Kanda"); expect(teks(q("wh-desk-title-t1"))).toContain("KSC");
  await pilih("wh-desk", "t2");
  await act(async () => root.unmount()); roots = [];
  localStorage.setItem("kn_loc_scope", "wh:lain"); s.queues = [antrean("outbound", [baris(8), baris(9)])];
  await mount(gudang);
  expect(teks(q("wh-desk-kerja-nomor"))).toBe("SO-8"); expect(q("wh-desk-kabar")).toBeNull();
});

// ── F ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("F · telepon penerima ditulis dengan penulis nomor yang sama di aplikasi", async () => {
  await mount(<PeriksaPesananRingkas data={{ checks: [], blocking_gaps: [], order_preview: { items: [], totals: {}, shipping_address: { phone: "6281252164119" }, kiriman: [{ kiriman_ke: 1, telepon: "6281252164119" }] } }} note="" setNote={() => {}} hold="" setHold={() => {}} bisa />);
  expect(teks(q("verify-preview-phone"))).toContain("+62 812-5216-4119");
});

test("antrean yang barisnya dikirim sebagian menyebut berapa dari berapa; yang lengkap tidak", async () => {   // PP-05 (PG-354)
  server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2)], { count: 260 })], lain: LAIN });
  await mount(Admin()); await tunggu();
  expect(teks(q("desk-sisa-perlu_verifikasi"))).toContain("Menampilkan 2 pekerjaan tertua dari 260");
  await lepas();
  server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2)])], lain: LAIN });
  await mount(Admin()); await tunggu();
  expect(q("desk-sisa-perlu_verifikasi")).toBeNull();
});
