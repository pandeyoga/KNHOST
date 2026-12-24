// G6-D — layar Kunjungan: tab menurut cakupan, target minggu ini, mulai dari rencana (lokasi ikut terkirim), peringatan jarak,
// dokumen & tindak lanjut saat selesai, form rencana dari usulan, tindak lanjut, dan papan tim → rencana sales.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KartuHariIni from "../KartuHariIni";
import KunjunganView from "../KunjunganView";
import { geserHari, hariIni, seninDari } from "../kunjunganApi";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockPatch = jest.fn(); const mockDelete = jest.fn();
const mockOffline = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), delete: (...a) => mockDelete(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../utils/offlineQueue", () => ({ offlinePost: (...a) => mockOffline(...a) }));
jest.mock("../../../services/confirmService", () => ({ askConfirm: (...a) => mockTanya(...a), askChoice: jest.fn(), askReason: jest.fn(), askText: jest.fn() }));
jest.mock("../../../utils/feedback", () => ({ __esModule: true, default: () => {}, notifySuccess: () => {} }));
jest.mock("../../crm/picker/TokoPicker", () => ({ value, onPick, testId }) => (
  <button type="button" data-testid={testId} onClick={() => onPick({ id: "c9", name: "Toko Lain" })}>{value ? value.name : "pilih"}</button>));
jest.mock("../../crm/verification/VerificationCapture", () => ({ VerificationSendDialog: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};   // jsdom belum punya

const HI = hariIni(); const SENIN = seninDari(HI);
const ENUMS = { enums: {
  visit_outcome: { values: [{ value: "order", label: "Pesanan", asks_order: true }, { value: "no_order", label: "Tanpa pesanan" }, { value: "followup", label: "Perlu ditindaklanjuti", asks_follow_up: true }] },
  visit_purpose: { values: [{ value: "tagih", label: "Menagih" }] }, lead_source: { values: [] }, lead_stage: { values: [] },
} };
const rencana = (id, nama, p = {}) => ({ id, date: HI, urutan: 1, customer_id: `c-${id}`, customer_name: nama, city: "Bandung", purpose: "tagih", note: "", reason: "", status: "rencana", ...p });
const LANJUT = { rows: [{ id: "f1", date: geserHari(HI, -2), note: "bawa contoh navy", state: "terlambat", days_late: 2, customer_name: "Toko Ani", owner_name: "Sari" },
  { id: "f2", date: HI, note: "tanya hasil contoh", state: "hari_ini", days_late: 0, customer_name: "Toko Budi", owner_name: "Sari" }],
counts: { terlambat: 1, hari_ini: 1, nanti: 0 }, total: 2 };
let jawab; let roots = [];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const klik = async (el) => { await act(async () => { (typeof el === "string" ? q(el) : el).click(); }); await flush(); };
const ketik = async (id, teks) => {
  const el = q(id); const setel = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  await act(async () => { setel.call(el, teks); el.dispatchEvent(new Event("input", { bubbles: true })); }); await flush();
};
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await flush();
}
const SALES = { id: "s1", role: "sales", name: "Sari", permissions: { customer: ["view", "create", "update"] } };
const MANAJER = { id: "m1", role: "manager", name: "Maya", permissions: { customer: ["view", "create", "update"], hr: ["view"] } };

beforeEach(() => {
  jawab = {
    "/hr/visits/me": { ongoing: null, today: [], count_today: 0 },
    "/visit-plans/suggestions": { rows: [{ customer_id: "u1", customer_name: "Toko Usul", code: "C-1", city: "Solo", last_visit: "2099-01-02", alasan: [{ jenis: "piutang", teks: "Tagihan lewat tempo 5 hari" }] }], total: 1 },
    "/visit-plans/team": { week: SENIN, target: 5, rows: [{ sales_id: "s1", sales_name: "Sari", planned: 3, done: 2, with_order: 1, minutes: 40, far: 0, follow_up_late: 1, leads_silent: 0, target: 5, percent: 40 }], totals: { done: 2, with_order: 1, follow_up_late: 1, leads_silent: 0 } },
    "/visit-plans": { week: SENIN, days: [], sales_id: "s1", sales_name: "Sari", rows: [rencana("r1", "Toko Ani"), rencana("r2", "Toko Budi", { urutan: 2 })], visits: [], planned: 2, done: 3, target: 12, percent: 25 },
    "/follow-ups": LANJUT,
    "/sales-visits": { items: [], total: 0, page: 1, page_size: 20, has_more: false, summary: { total: 0, done: 0, with_order: 0, minutes: 0, far: 0 } },
    "/linkable": { documents: [], follow_ups: [] },
  };
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/enums")) return Promise.resolve({ data: ENUMS });
    const k = Object.keys(jawab).sort((a, b) => b.length - a.length).find((x) => url.includes(x));
    return jawab[k] instanceof Error ? Promise.reject(jawab[k]) : Promise.resolve({ data: k ? jawab[k] : [] });
  });
  mockPost.mockResolvedValue({ data: {} }); mockPatch.mockResolvedValue({ data: {} }); mockDelete.mockResolvedValue({ data: {} });
  mockOffline.mockResolvedValue({ queued: false, data: {} }); mockTanya.mockResolvedValue(true);
  Object.defineProperty(global.navigator, "geolocation", { configurable: true, value: { getCurrentPosition: (ok) => ok({ coords: { latitude: -6.9, longitude: 107.6, accuracy: 12 } }) } });
});
afterEach(async () => {
  await act(async () => { roots.forEach((r) => r.unmount()); });
  roots = []; document.body.innerHTML = ""; jest.clearAllMocks(); delete global.navigator.geolocation;
});

test("sales: tanpa tab Tim, target minggu ini terlihat, rencana berurutan", async () => {
  await mount(<KunjunganView currentUser={SALES} selectedEntity="ent_ksc" />);
  expect(q("my-visits-view")).not.toBeNull();
  expect(q("visit-tab").textContent).not.toContain("Tim");
  expect(q("visit-angka").textContent).toContain("Target 12 seminggu, tercapai 25%");
  const isi = q(`visit-hari-${HI}`).textContent;
  expect(isi.indexOf("Toko Ani")).toBeLessThan(isi.indexOf("Toko Budi"));
  await klik("visit-turun-r1");
  expect(mockPost).toHaveBeenCalledWith("/api/visit-plans/order", { date: HI, ids: ["r2", "r1"] });
});

test("mulai dari rencana: toko, tujuan, dan lokasi ikut terkirim", async () => {
  await mount(<KunjunganView currentUser={SALES} />);
  await klik("visit-mulai-r1");
  expect(q("kunjungan-mulai-lokasi").textContent).toContain("ketelitian 12 m");
  await klik("kunjungan-mulai-kirim");
  expect(mockOffline.mock.calls[0][0]).toBe("/api/hr/visits/check-in");
  expect(mockOffline.mock.calls[0][1]).toEqual({ customer_id: "c-r1", lead_id: "", customer_name: "Toko Ani", purpose: "tagih", notes: "", lat: -6.9, lon: 107.6, accuracy: 12 });
  expect(q("visits-msg").textContent).toContain("Toko Ani dimulai");
});

test("tanpa sinyal: kunjungan masuk antrean HP dan layar mengatakannya", async () => {
  mockOffline.mockResolvedValue({ queued: true });
  await mount(<KunjunganView hp currentUser={SALES} />);
  await klik("m-visit-mulai-r1");
  await klik("kunjungan-mulai-kirim");
  expect(q("m-visits-msg").textContent).toContain("terkirim sendiri saat sinyal kembali");
});

test("kunjungan berjalan: jauh = peringatan saja; hasil 'ditindaklanjuti' menuntut tanggal; dokumen & janji ikut terkirim", async () => {
  jawab["/hr/visits/me"] = { ongoing: { id: "v1", user_id: "s1", customer_id: "c1", customer_name: "Toko Ani", check_in: { ts: `${HI}T09:00:00+07:00`, lat: 1, lon: 1, distance_m: 1240, far: true, store_located: true }, photos: [] }, today: [] };
  jawab["/linkable"] = { documents: [{ type: "sample", id: "sm1", number: "SMP-1", label: "Pesanan sample", during: true }, { type: "receipt", id: "kw1", number: "KW-1", label: "Kwitansi", during: false }],
    follow_ups: [{ id: "f1", date: HI, note: "bawa contoh" }] };
  await mount(<KunjunganView hp currentUser={SALES} />);
  expect(q("m-visit-jauh").textContent).toContain("1,2 km dari toko");
  await klik("m-visit-outcome-followup");
  expect(q("m-visit-checkout").disabled).toBe(true);
  await klik("m-visit-lanjut-3");
  await ketik("m-visit-lanjut-isi", "kirim harga");
  await klik("m-visit-janji-f1");
  expect(q("m-visit-checkout").disabled).toBe(false);
  await klik("m-visit-checkout");
  expect(mockOffline.mock.calls[0][0]).toBe("/api/hr/visits/v1/check-out");
  expect(mockOffline.mock.calls[0][1]).toMatchObject({ outcome: "followup", follow_up_date: geserHari(HI, 3), follow_up_note: "kirim harga", done_follow_ups: ["f1"], links: [{ type: "sample", id: "sm1" }] });
});

test("tambah rencana dari usulan: alasan terlihat, tersimpan bersama rencananya; form terisi bertanya sebelum ditutup", async () => {
  mockTanya.mockResolvedValue(false);
  await mount(<KunjunganView currentUser={SALES} />);
  await klik("visit-tambah");
  expect(q("rencana-form").textContent).toContain("Tagihan lewat tempo 5 hari");
  expect(q("rencana-form-simpan").disabled).toBe(true);
  await klik("rencana-usulan-u1");
  await klik("rencana-lain-buka");
  await klik("rencana-lain-toko");
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); }); await flush();
  expect(mockTanya).toHaveBeenCalled();
  expect(q("rencana-form")).not.toBeNull();
  await klik("rencana-form-simpan");
  expect(mockPost).toHaveBeenCalledWith("/api/visit-plans", { date: HI, purpose: "", note: "",
    items: [{ customer_id: "u1", lead_id: "", reason: "Tagihan lewat tempo 5 hari" }, { customer_id: "c9", lead_id: "", reason: "" }] });
});

test("dialog tidak ikut jarak antar bagian (dulu lapisan penuh bergeser 12 px)", async () => {
  await mount(<KunjunganView currentUser={SALES} />);
  const wadah = (id) => q(`${id}-overlay`).parentElement.className;
  await klik("visit-tambah");
  expect(wadah("rencana-form")).not.toContain("space-y");
  await klik("visit-tab-lanjut");
  await klik("visit-lanjut-row-f1");
  expect(wadah("tindak-lanjut")).not.toContain("space-y");
});

test("klik rencana = ubah; hapus dari rencana", async () => {
  await mount(<KunjunganView currentUser={SALES} />);
  await klik("visit-rencana-buka-r1");
  expect(q("rencana-ubah-simpan").disabled).toBe(true);
  await klik("rencana-ubah-hapus");
  expect(mockDelete).toHaveBeenCalledWith("/api/visit-plans/r1");
});

test("tindak lanjut: kepala tabel tetap ada saat kosong; klik baris → selesaikan atau undur", async () => {
  await mount(<KunjunganView currentUser={SALES} />);
  await klik("visit-tab-lanjut");
  expect(q("visit-lanjut").textContent).toContain("Terlambat 2 hari");
  await klik("visit-lanjut-row-f1");
  await ketik("tindak-lanjut-catatan", "sudah dibawa");
  await klik("tindak-lanjut-simpan");
  expect(mockPost).toHaveBeenCalledWith("/api/follow-ups/f1/done", { note: "sudah dibawa" });
  await klik("visit-lanjut-row-f2");
  await klik("tindak-lanjut-undur");
  expect(q("tindak-lanjut-simpan").disabled).toBe(true);
  await klik("tindak-lanjut-tanggal-7");
  await klik("tindak-lanjut-simpan");
  expect(mockPost).toHaveBeenCalledWith("/api/follow-ups/f2/reschedule", { date: geserHari(HI, 7), note: "" });
});

test("riwayat & tindak lanjut kosong: kepala tabel dan keterangan tetap tampil", async () => {
  jawab["/follow-ups"] = { rows: [], counts: {}, total: 0 };
  await mount(<KunjunganView currentUser={SALES} />);
  await klik("visit-tab-lanjut");
  expect(q("visit-lanjut").textContent).toContain("Yang harus dilakukan");
  expect(q("visit-lanjut").textContent).toContain("Tidak ada tindak lanjut");
  await klik("visit-tab-riwayat");
  ["Tanggal", "Toko", "Jarak", "Hasil", "Belum ada kunjungan"].forEach((t) => expect(q("visit-riwayat").textContent).toContain(t));
});

test("manajer mulai dari tab Tim; klik sales membuka rencananya tanpa tombol mulai", async () => {
  await mount(<KunjunganView currentUser={MANAJER} selectedEntity="ent_ksc" />);
  expect(q("visits-view")).not.toBeNull();
  expect(q("visit-tim").textContent).toContain("2 dari 5");
  await klik("visit-tim-row-s1");
  expect(mockGet).toHaveBeenCalledWith("/api/visit-plans", { params: { week: SENIN, sales_id: "s1" } });
  expect(q(`visit-hari-${HI}`).textContent).toContain("Toko Ani");
  expect(q("visit-mulai-r1")).toBeNull();
  expect(q("visit-tambah")).not.toBeNull();
});

test("akun belum terhubung ke data karyawan: rencana tetap tampil dengan penjelasan", async () => {
  jawab["/hr/visits/me"] = Object.assign(new Error("x"), { response: { status: 404, data: { detail: "x" } } });
  await mount(<KunjunganView currentUser={SALES} />);
  expect(q("visits-error").textContent).toContain("belum terhubung ke data karyawan");
  expect(q(`visit-hari-${HI}`)).not.toBeNull();
  expect(q("visit-mulai")).toBeNull();
});

test("beranda HP: sisa kunjungan dan tindak lanjut hari ini; tanpa isi = tidak tampil", async () => {
  const buka = jest.fn();
  await mount(<KartuHariIni onBuka={buka} />);
  expect(q("m-home-kunjungan").textContent).toContain("2 toko lagi: Toko Ani, Toko Budi");
  expect(q("m-home-kunjungan").textContent).toContain("2 tindak lanjut");
  await klik("m-home-kunjungan");
  expect(buka).toHaveBeenCalled();
  await act(async () => { roots.forEach((r) => r.unmount()); }); roots = [];
  jawab["/visit-plans"] = { rows: [] }; jawab["/follow-ups"] = { rows: [], counts: {} };
  await mount(<KartuHariIni />);
  expect(q("m-home-kunjungan")).toBeNull();
});
