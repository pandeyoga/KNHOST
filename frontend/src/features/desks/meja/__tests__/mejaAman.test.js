// Tinjauan MEJA-PERAN (28 Des 2026), temuan 1–4, diuji lewat meja dan dialog yang sebenarnya:
//  1. tidak ada tekan kedua atas data lama: sejak simpanan berhasil sampai data barunya tiba, tombol kerjanya mati atau formnya dilepas (SEMUA form di panel);
//  2. hanya simpanan orangnya sendiri yang memindahkan pekerjaan, sekali; muat ulang karena sebab lain tidak memindahkan dan tidak menghapus isian;
//  3. semua jalan keluar bertanya "Buang isian?";
//  4. "dikerjakan orang lain" tidak pernah ditebak.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SalesAdminDesk from "../../../sales_admin/SalesAdminDesk";
import SampleAdminDesk from "../../../samples/SampleAdminDesk";
import RoleDesk from "../../RoleDesk";
import { MUAT_ULANG_EVENT } from "../../../../utils/refreshSignal";

const { kembali, layarSempit, pilih } = require("../../../../../jest/meja");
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

// ── 1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const SAMPLE = (over) => ({ ref_type: "sample_order", ref_id: "sos1", number: "SOS-1", title: "Butik", value: 10, age_days: 1, entity_id: "ent_ksc", status: "approved", sample_billing: "paid", grand_total: 10, paid_total: 10, order_lines: [], ...over });
const FORM = [
  ["Periksa & lepas", {}, Admin(), antrean("perlu_verifikasi", [verify(1), verify(2)]), "so1", async () => klik("verify-submit")],
  ["Rencana pemenuhan", {}, Admin(), antrean("perlu_dipenuhi", [fulfill(1), fulfill(2)]), "so1", async () => { await ketik("fulfill-reorder-p1", "5"); await klik("fulfill-submit"); }],
  ["Lepas ke gudang", {}, Admin(), antrean("siap_dikonfirmasi", [so(1, { action: "Lepas", action_kind: "release", order_lines: [{ product_name: "K", quantity: 1, unit: "yard" }] }), verify(2)]), "so1", async () => klik("release-confirm-submit")],
  ["Catat diingatkan", {}, Admin(), antrean("jatuh_tempo", [so(1, { customer_id: "c1", order_id: "so1", action: "Follow-up", action_kind: "open", reminded: false }), so(2, { action: "Follow-up", action_kind: "open" })]), "so1", async () => klik("catat-diingatkan-submit")],
  ["Permintaan internal", {}, Admin(), antrean("permintaan_internal", [so(1, { ref_type: "internal_request", ref_id: "ir1", number: "PIN-1", action: "Tindak", action_kind: "open" }), so(2, { ref_type: "internal_request", ref_id: "ir2" })]), "ir1", async () => klik("pin-reject-btn")],
  ["Setujui bayar sample", { meja: "/sample-orders/desk" }, <SampleAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />, antrean("bayar_sampel", [SAMPLE({ action: "Setujui", action_kind: "approve_payment" }), SAMPLE({ ref_id: "sos2", number: "SOS-2", action_kind: "approve_payment" })]), "sos1", async () => klik("sample-approve-submit")],
  ["Teruskan sample", { meja: "/sample-orders/desk" }, <SampleAdminDesk currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />, antrean("siap_gudang", [SAMPLE({ action: "Teruskan", action_kind: "confirm", order_lines: [{ product_name: "K", quantity: 1, unit: "yard" }] }), SAMPLE({ ref_id: "sos2", number: "SOS-2", action_kind: "confirm" })]), "sos1", async () => klik("release-confirm-submit")],
  ["Setujui PR", { meja: "/md/desk" }, <RoleDesk desk="md" currentUser={ADMIN} selectedEntity="ent_ksc" onOpenDocument={() => {}} />, antrean("pr", [so(1, { ref_type: "purchase_requisition", ref_id: "pr1", number: "PR-1", badge: "menunggu persetujuan", awaiting_approval: true, action: "Buka", action_kind: "open" }), so(2, { ref_type: "purchase_requisition", ref_id: "pr2", number: "PR-2" })]), "pr1", async () => klik("my-approvals-modal-submit")],
];
const LAIN = { "/verification": PERIKSA, "/fulfillment-plan": () => RENCANA(100), "/sales-users": [{ id: "s1", name: "Sari" }], "/internal-requests/ir1/sources": { candidates: [] },
  "/internal-requests/ir1": { id: "ir1", number: "PIN-1", status: "submitted", requested_by_id: "x", items: [], timeline: [] }, "/purchase-requisitions/": { items: [] } };

test.each(FORM)("1 · %s: sesudah berhasil tidak ada tekan kedua sampai data barunya tiba; satu kiriman", async (_nama, opsi, layar, qx, ref, kirim) => {
  const s = server({ ...opsi, queues: [qx], lain: LAIN });
  mockPost.mockResolvedValue({ data: { order: {}, decision: { summary: "ok" }, tasks_created: 1 } });
  await mount(layar);
  const p = document.body.querySelector('[data-testid$="-meja"]').dataset.testid.replace(/-meja$/, "");
  await pilih(p, ref); await tunggu();
  s.tahan = true;
  await kirim();
  expect(mockPost).toHaveBeenCalledTimes(1);
  expect(hidup()).toHaveLength(0);                          // tombol mati atau form hilang sesudah berhasil
  await tunggu();
  expect(hidup()).toHaveLength(0);
  s.queues = [{ ...qx, count: 1, rows: qx.rows.slice(1) }];
  await datang(s);
  expect(teks(q(`${p}-kerja-nomor`))).toBe(qx.rows[1].number);
  expect(teks(q(`${p}-kabar`))).toContain("Ini berikutnya.");
  expect(mockPost).toHaveBeenCalledTimes(1);
});

test("1 · muat ulangnya gagal: form lama tidak hidup lagi, galatnya terbaca, dan muat berikutnya melanjutkan", async () => {
  const s = server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2)])], lain: LAIN });
  mockPost.mockResolvedValue({ data: { order: {} } });
  await mount(Admin()); await tunggu();
  const asal = mockGet.getMockImplementation();
  mockGet.mockImplementation((u) => (u.includes("/sales-admin/desk") ? Promise.reject(new Error("putus")) : asal(u)));
  await klik("verify-submit"); await tunggu();
  expect(q("desk-error")).not.toBeNull(); expect(hidup()).toHaveLength(0);
  mockGet.mockImplementation(asal); s.queues = [antrean("perlu_verifikasi", [verify(2)])];
  await muatUlang();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-2"); expect(hidup()).toHaveLength(0);   // baru pindah sendiri: diam sebentar
  await act(async () => { await new Promise((r) => { setTimeout(r, 1100); }); });
  expect(hidup()).toHaveLength(1);
});

test("1 · baru dipenuhi sebagian, baris terakhir: dibuka ulang dengan kekurangan baru dan isian kosong", async () => {
  let kurang = 100;
  const s = server({ queues: [antrean("perlu_dipenuhi", [fulfill(1)])], lain: { "/fulfillment-plan": () => RENCANA(kurang) } });
  mockPost.mockImplementation(async (u, isi) => { kurang -= isi.lines[0].reorder_qty; return { data: { order_number: "SO-1", decision: { summary: "Sebagian" } } }; });
  await mount(Admin()); await tunggu();
  await ketik("fulfill-reorder-p1", "30"); await klik("fulfill-submit"); await tunggu();
  expect(mockPost.mock.calls[0][1].dilihat).toEqual({ p1: { kurang: 100, direncanakan: 0, keputusan: 0 } });
  expect(mockPost.mock.calls[0][2]?.headers?.["Idempotency-Key"]).toBeTruthy();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-1");
  expect(q("fulfill-reorder-p1").value).not.toBe("30");
  expect(teks(q("fulfill-dialog"))).toContain("70"); expect(q("fulfill-submit").disabled).toBe(true);
  expect(s.meja).toBeGreaterThan(1);
});

// ── 2 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("2 · kabar selesai yang lama tidak terpakai dua kali: kembali ke pekerjaan yang tadi baru sebagian, lalu daftar dimuat ulang", async () => {
  const s = server({ queues: [antrean("perlu_dipenuhi", [fulfill(1), fulfill(2), fulfill(3)]), antrean("perlu_verifikasi", [verify(8)])], lain: LAIN });
  mockPost.mockResolvedValue({ data: { decision: { summary: "Sebagian" } } });
  await mount(Admin());
  await pilih("desk", "so1"); await ketik("fulfill-reorder-p1", "5"); await klik("fulfill-submit"); await tunggu();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-2");           // satu perpindahan, akibat tombolnya sendiri
  await pilih("desk", "so1"); await tunggu(); await ketik("fulfill-reorder-p1", "25");
  s.queues = [antrean("perlu_dipenuhi", [fulfill(1), fulfill(2), fulfill(3)]), antrean("perlu_verifikasi", [verify(8), verify(9)])];
  await muatUlang(); await muatUlang();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-1"); expect(q("fulfill-reorder-p1").value).toContain("25");
  expect(mockTanya).not.toHaveBeenCalled();
});

test("2 · barisnya hilang karena sebab lain: tetap di sini, isian tetap ada, tombolnya mati, orangnya sendiri yang menekan Lanjut", async () => {
  const s = server({ queues: [antrean("perlu_verifikasi", [verify(1), verify(2), verify(3)])], lain: LAIN });
  await mount(Admin()); await pilih("desk", "so2"); await tunggu();
  await ketik("verify-note", "sudah telepon");
  s.queues = [antrean("perlu_verifikasi", [verify(1), verify(3)])];
  await muatUlang();
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-2"); expect(q("verify-note").value).toBe("sudah telepon");
  expect(teks(q("desk-kabar"))).toBe("Pekerjaan ini sudah tidak ada di antrean.");
  expect(hidup().map(teks)).toEqual(["Lanjut"]);
  mockTanya.mockResolvedValue(true);
  await klik("desk-lanjut-berikutnya"); await tunggu();
  expect(mockTanya).toHaveBeenCalledTimes(1); expect(teks(q("desk-kerja-nomor"))).toBe("SO-3"); expect(q("desk-kabar")).toBeNull();
});

test("2 · baris terakhir antreannya hilang karena sebab lain: antreannya tidak ditinggalkan sendiri", async () => {
  const s = server({ queues: [antrean("perlu_verifikasi", [verify(1)]), antrean("jatuh_tempo", [so(7, { action: "Follow-up", action_kind: "open" })])], lain: LAIN });
  await mount(Admin()); await pilih("desk", "so1"); await tunggu();
  s.queues = [antrean("perlu_verifikasi", []), s.queues[1]];
  await muatUlang();
  expect(q("desk-isi").dataset.antrean).toBe("perlu_verifikasi"); expect(teks(q("desk-kerja-nomor"))).toBe("SO-1");
  await klik("desk-lanjut-berikutnya");
  expect(q("desk-isi").dataset.antrean).toBe("jatuh_tempo");
});

// ── 3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const DUA = () => [antrean("perlu_verifikasi", [verify(1), verify(2)]), antrean("jatuh_tempo", [so(7, { action: "Follow-up", action_kind: "open" })])];
const KELUAR = [
  ["antrean lain", () => klik("desk-queue-jatuh_tempo"), () => q("desk-isi").dataset.antrean === "jatuh_tempo"],
  ["tab Pantau", () => klik("desk-tabs-pantau"), () => !!q("desk-pantau")],
  ["pekerjaan lain", () => klik("desk-row-so2"), () => teks(q("desk-kerja-nomor")) === "SO-2"],
];
test.each(KELUAR)("3 · %s: isian yang belum disimpan ditanya; Lanjut mengisi = tetap di sini; Buang = pindah", async (_n, pergi, sampai) => {
  server({ queues: DUA(), lain: LAIN });
  await mount(Admin()); await tunggu();
  await ketik("verify-note", "alamat dicek");
  mockTanya.mockResolvedValueOnce(false);
  await pergi(); await tunggu();
  expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
  expect(sampai()).toBe(false); expect(q("verify-note").value).toBe("alamat dicek");
  mockTanya.mockResolvedValueOnce(true);
  await pergi(); await tunggu();
  expect(sampai()).toBe(true); expect(mockTanya).toHaveBeenCalledTimes(2);
});

test("3 · Buka layar penuh bertanya dulu", async () => {
  server({ queues: DUA(), lain: LAIN });
  const buka = jest.fn();
  await mount(Admin({ onOpenDocument: buka })); await tunggu();
  await ketik("verify-note", "alamat dicek");
  mockTanya.mockResolvedValueOnce(false); await klik("desk-detail-open-full"); await tunggu();
  expect(buka).not.toHaveBeenCalled();
  mockTanya.mockResolvedValueOnce(true); await klik("desk-detail-open-full"); await tunggu();
  expect(buka).toHaveBeenCalledTimes(1);
});

test("3 · HP: Kembali bertanya dulu", async () => {
  layarSempit();
  server({ queues: DUA(), lain: LAIN });
  await mount(Admin()); await pilih("desk", "so1"); await tunggu();
  await ketik("verify-note", "alamat dicek");
  mockTanya.mockResolvedValueOnce(false); await klik("desk-kerja-kembali"); await tunggu();
  expect(q("desk-meja").dataset.langkah).toBe("2"); expect(q("verify-note").value).toBe("alamat dicek");
  mockTanya.mockResolvedValueOnce(true); await kembali("desk"); await tunggu();
  expect(q("desk-meja").dataset.langkah).not.toBe("2");
});

// ── 4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
test("4 · jawaban simpanan hilang di jaringan: galatnya terbaca dan tidak ada orang lain yang disebut", async () => {
  const s = server({ queues: DUA(), lain: LAIN });
  await mount(Admin()); await tunggu(); await ketik("verify-note", "sudah telepon");
  mockPost.mockImplementation(async () => { s.queues = [antrean("perlu_verifikasi", [verify(2)]), DUA()[1]]; throw Object.assign(new Error("Network Error"), { code: "ERR_NETWORK" }); });
  await klik("verify-submit"); await tunggu();
  expect(document.body.textContent).not.toMatch(/orang lain/);
  expect(teks(q("desk-kerja-nomor"))).toBe("SO-1"); expect(q("verify-note").value).toBe("sudah telepon");
  expect(teks(q("desk-kabar"))).toBe("Pekerjaan ini sudah tidak ada di antrean.");
  expect(document.body.querySelector('[data-testid="desk-kerja"] [role="alert"]')).not.toBeNull();
});

test("4 · ganti PT: antrean PT itu dibuka diam-diam, tanpa kabar apa pun", async () => {
  const s = server({ queues: DUA(), lain: LAIN });
  const root = await mount(Admin()); await tunggu();
  s.queues = [antrean("perlu_verifikasi", [so(5, { number: "KANDA-5", entity_id: "ent_kanda", action_kind: "verify" })])];
  await act(async () => { root.render(Admin({ selectedEntity: "ent_kanda" })); }); await tunggu();
  expect(teks(q("desk-kerja-nomor"))).toBe("KANDA-5"); expect(q("desk-kabar")).toBeNull();
  await lepas();                                              // juga bila layarnya dipasang ulang (aplikasi komputer)
  s.queues = DUA();
  await mount(Admin()); await tunggu();
  expect(q("desk-kabar")).toBeNull(); expect(document.body.textContent).not.toMatch(/orang lain|tidak ada di antrean/);
});

test("4 · diselesaikan sendiri di layar penuh lalu kembali: ditulis apa adanya", async () => {
  const s = server({ queues: DUA(), lain: LAIN });
  await mount(Admin()); await tunggu(); await klik("desk-detail-open-full");
  await lepas();
  s.queues = [antrean("perlu_verifikasi", [verify(2)]), DUA()[1]];
  await mount(Admin()); await tunggu();
  expect(teks(q("desk-kabar"))).toBe("SO-1 sudah tidak ada di antrean. Ini berikutnya."); expect(teks(q("desk-kerja-nomor"))).toBe("SO-2");
});
