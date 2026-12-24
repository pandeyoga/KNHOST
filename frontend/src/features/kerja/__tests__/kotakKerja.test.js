// G8-B — Kotak Kerja: satu daftar untuk tugas, dokumen yang menunggu, dan meja peran; tab menurut izin; jendela tugas (terima/tolak,
// ambil, daftar periksa, periksa hasil, tugas otomatis); buat tugas. Menggantikan `todoView.test.js` (layar Tugas Saya dilebur ke sini).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KotakKerjaView from "../KotakKerjaView";
import { askReason } from "../../../services/confirmService";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
const mockGo = jest.fn();
const mockBukaDok = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../context/AppNavContext", () => ({
  ...jest.requireActual("../../../context/AppNavContext"),
  useAppNav: () => ({ go: mockGo, canOpen: () => true, openDocument: mockBukaDok, openDocPreview: () => {}, previewsEnabled: true }),
}));
jest.mock("../../documents/preview/DocLink", () => ({ number }) => <span>{number}</span>);
jest.mock("../../../services/confirmService", () => ({ askReason: jest.fn(), askConfirm: jest.fn() }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const T = (o = {}) => ({ id: "tdo_1", title: "Telepon Toko A", note: "Tanya stok", due_date: "2026-11-20", priority: "tinggi",
  assignee_id: "u1", assignee_name: "Ani", created_by_id: "u2", created_by_name: "Manajer", status: "terbuka", lewat_tenggat: true, jawaban: "",
  daftar_periksa: [], periksa_total: 0, periksa_selesai: 0, source: "manual", entity_id: "ent_ksc", ...o });
const page = (items) => ({ items, total: items.length, page: 1, page_size: 20, has_more: false });
const baris = (o) => ({ ref_type: "todo_task", ref_id: "tdo_1", number: "", title: "Telepon Toko A", subtitle: "Tenggat 2026-11-20 · dari Manajer",
  value: 0, age_days: 3, age_kind: "overdue", badge: "Lewat tenggat", action: "Kerjakan", action_kind: "open", entity_id: "ent_ksc", ...o });
const antre = (id, label, rows, o = {}) => ({ id, label, count: rows.length, rows, value_kind: "count", action_label: "Buka", ...o });
const GILIRAN = { tab: "giliran", catatan: [], queues: [
  antre("tugas_saya", "Tugas saya", [baris()]),
  antre("giliran_saya", "Giliran saya", [baris({ ref_type: "sales_order", ref_id: "ord_1", number: "SO-1", title: "Giliran Anda — Cek harga: SO-1",
    subtitle: "Toko B · tahap: cek harga", age_days: 9, age_kind: "wait", badge: "", action: "Buka" })]),
  antre("meja:finance-desk", "Meja Keuangan", [baris({ ref_type: "meja", ref_id: "finance-desk:tagih", number: "Meja Keuangan", title: "Tagihan",
    subtitle: "4 menunggu", age_days: 1, age_kind: "wait", badge: "", action: "Buka meja", link: "finance-desk" })])] };
const MINTA = { tab: "minta", catatan: [], queues: [antre("tugas_minta", "Tugas yang saya berikan", [baris({ ref_id: "tdo_9", title: "Hitung rak 3" })])] };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = () => document.body.textContent;
async function flush(n = 12) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
const klik = async (id) => { expect(q(id)).not.toBeNull(); await act(async () => { q(id).click(); }); await flush(); };
let roots = [];
async function mount(perms, { id = "u1", ...props } = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<KotakKerjaView currentUser={{ id, role: "sales", permissions: perms }} selectedEntity="ent_ksc" {...props} />); });
  await flush();
}
const SAYA = { task: ["view", "create"] };
let tugas; let giliran;
beforeEach(() => {
  window.sessionStorage.clear();
  askReason.mockImplementation(() => Promise.resolve("perlu foto"));   // CRA resetMocks: pasang di sini
  tugas = T(); giliran = GILIRAN;
  mockGet.mockImplementation((url, cfg) => {
    if (url === "/api/kerja/kotak") return Promise.resolve({ data: cfg.params.tab === "minta" ? MINTA : giliran });
    if (url === "/api/todo/tasks") return Promise.resolve({ data: page([tugas]) });
    if (url === "/api/todo/tasks/tdo_1") return Promise.resolve({ data: tugas });
    if (url === "/api/todo/templates") return Promise.resolve({ data: page([{ id: "tdt_1", title: "Setor kas sore", active: true,
      jadwal: { jenis: "mingguan", hari_minggu: 0 }, target: { jenis: "akun", user_ids: ["u1"] }, tenggat_hari: 0,
      penerima_dilewati: [{ user_id: "u7", name: "Sari", alasan: "tanpa izin Lihat tugas" }] }]) });
    if (url === "/api/todo/people") return Promise.resolve({ data: { items: [{ id: "u9", name: "Budi" }] } });
    if (url.startsWith("/api/kerja/obrolan/")) return Promise.resolve({ data: { items: [], masih_ada: false } });
    return Promise.resolve({ data: [] });
  });
  mockPost.mockImplementation((url) => Promise.resolve({ data: { ...tugas, status: url.endsWith("/selesai") ? "selesai" : tugas.status } }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("Giliran saya: satu tabel untuk tugas, dokumen, dan meja; yang lewat tenggat paling atas", async () => {
  await mount(SAYA);
  const urut = [...document.querySelectorAll('[data-testid^="kotak-row-"]')].map((x) => x.dataset.testid);
  expect(urut).toEqual(["kotak-row-tdo_1", "kotak-row-ord_1", "kotak-row-finance-desk:tagih"]);
  expect(q("kotak-tabs-giliran").textContent).toContain("3");
  expect(q("kotak-toolbar-count").textContent).toBe("3 pekerjaan");
  for (const k of ["tim", "berulang", "pantau"]) expect(q(`kotak-tabs-${k}`)).toBeNull();   // tanpa izin = tanpa tab
  expect(q("kotak-row-ord_1").textContent).toContain("Cek hargaSO-1 · Toko B");              // pekerjaannya, lalu dokumen & pihaknya
  expect(q("kotak-aksi-ord_1").textContent).toBe("Buka");
});

test("baris meja membuka mejanya; baris dokumen membuka rinciannya lebih dulu", async () => {
  await mount(SAYA);
  await klik("kotak-aksi-finance-desk:tagih");
  expect(mockGo).toHaveBeenCalledWith("finance-desk");
  await klik("kotak-aksi-ord_1");
  expect(q("kotak-detail")).not.toBeNull();
});

test("daftar kosong mengatakan tidak ada yang menunggu, tombol Buat tugas tetap ada", async () => {
  giliran = { ...GILIRAN, queues: [antre("tugas_saya", "Tugas saya", [])] };
  await mount(SAYA);
  expect(q("kotak-kosong-giliran").textContent).toContain("Tidak ada yang menunggu Anda");
  expect(q("todo-buat")).not.toBeNull();
});

test("bagian yang gagal dimuat diberitahukan, daftar lainnya tetap tampil", async () => {
  giliran = { ...GILIRAN, catatan: ["Antrean meja kerja Anda belum termuat."] };
  await mount(SAYA);
  expect(q("kotak-catatan").textContent).toContain("belum termuat");
  expect(q("kotak-row-tdo_1")).not.toBeNull();
});

test("Saya minta dimuat saat tabnya dibuka; Tim saya & Selesai dari daftar tugas server", async () => {
  await mount({ task: ["view", "create", "view_team"] });
  expect(mockGet.mock.calls.filter(([u, c]) => u === "/api/kerja/kotak" && c.params.tab === "minta")).toHaveLength(0);
  await klik("kotak-tabs-minta");
  expect(q("kotak-row-tdo_9").textContent).toContain("Hitung rak 3");
  expect(q("kotak-row-tdo_1")).toBeNull();
  const akhir = () => { const p = mockGet.mock.calls.filter(([u]) => u === "/api/todo/tasks"); return p[p.length - 1][1].params; };
  await klik("kotak-tabs-tim");
  expect(akhir()).toMatchObject({ tampil: "tim", status: "terbuka,menunggu_periksa", entity_id: "ent_ksc" });
  await klik("kotak-tabs-selesai");
  expect(akhir()).toMatchObject({ tampil: "selesai" });
});

test("Berulang (task.template_manage): templat, penerima yang dilewati, dan nonaktifkan", async () => {
  await mount({ task: ["view", "create", "template_manage"] });
  await klik("kotak-tabs-berulang");
  expect(q("todo-templat-tdt_1").textContent).toContain("Tiap Senin");
  expect(q("todo-templat-lewati-tdt_1").textContent).toBe("Dilewati 1 akun: Sari (tanpa izin Lihat tugas)");
  await klik("todo-templat-alih-tdt_1");
  expect(mockPatch).toHaveBeenCalledWith("/api/todo/templates/tdt_1", { active: false });
});

test("pelaksana menandai selesai dari jendela tugas; ia bukan pemberi, jadi tidak bisa membatalkan", async () => {
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  expect(q("todo-act-lain")).toBeNull();
  await klik("todo-act-selesai");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/selesai", {});
});

test("tugas yang belum dijawab: Terima, atau Tolak dengan alasan", async () => {
  tugas = T({ jawaban: "menunggu" });
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  await klik("todo-act-terima");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/terima", {});
  await klik("todo-act-tolak");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/tolak", { alasan: "perlu foto" });
});

test("tugas tim yang belum diambil: Saya kerjakan", async () => {
  tugas = T({ assignee_id: "", assignee_name: "", tim_nama: "Gudang Rancamalang", tim_izin: "wms.pick", boleh_ambil: true, source: "otomatis", selesai_otomatis: true });
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  expect(teks()).toContain("Gudang Rancamalang");
  await klik("todo-act-ambil");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/ambil", {});
});

test("tugas otomatis tidak ditandai selesai dengan tangan: tombolnya membuka pekerjaannya", async () => {
  tugas = T({ source: "otomatis", aturan_label: "Ambil barang", selesai_otomatis: true, doc_ref: { type: "sales_order", id: "ord_1", number: "SO-1" },
    kerjakan: { type: "wms_task", id: "wms_1" } });
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  expect(q("todo-act-selesai")).toBeNull();
  expect(q("todo-detail-otomatis").textContent).toContain("selesai sendiri");
  await klik("todo-act-kerjakan");
  expect(mockBukaDok).toHaveBeenCalledWith(expect.objectContaining({ focus_type: "wms_task", focus_id: "wms_1" }));
});

test("daftar periksa dicentang satu per satu", async () => {
  tugas = T({ daftar_periksa: [{ id: "b1", teks: "Hitung", selesai: true }, { id: "b2", teks: "Foto", selesai: false }], periksa_total: 2, periksa_selesai: 1 });
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  expect(q("todo-periksa").textContent).toContain("1 dari 2");
  await klik("todo-periksa-b2");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/periksa/b2", { selesai: true });
});

test("pemberi memeriksa hasil: setujui / kembalikan memakai alasan", async () => {
  tugas = T({ status: "menunggu_periksa", perlu_periksa: true, lewat_tenggat: false });
  await mount({ task: ["view", "create", "assign"] }, { id: "u2" });
  await klik("kotak-row-tdo_1");
  expect(q("todo-act-selesai")).toBeNull();
  expect(q("todo-act-setujui")).not.toBeNull();
  await klik("todo-act-kembalikan");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/kembalikan", { alasan: "perlu foto" });
  expect(q("todo-act-lain")).not.toBeNull();   // teruskan · ubah · batalkan
});

test("Buat tugas: memilih orang hanya bagi pemegang task.assign; judul wajib; daftar periksa satu butir per baris", async () => {
  await mount(SAYA);
  await klik("todo-buat");
  expect(q("todo-form-assignee")).toBeNull();
  expect(q("todo-form-dokumen")).toBeNull();   // tanpa document.view tidak ada pencarian dokumen
  await klik("todo-form-save");
  expect(mockPost).not.toHaveBeenCalled();
  expect(teks()).toContain("Judul tugas wajib diisi.");
  const isi = async (id, v) => act(async () => {
    const el = document.querySelector(`input[data-testid="${id}"], textarea[data-testid="${id}"]`);
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await isi("todo-form-title", " Cek rak ");
  await isi("todo-form-periksa-butir", "Hitung\n\n Foto ");
  await klik("todo-form-save");
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks", expect.objectContaining({ title: "Cek rak", daftar_periksa: [{ teks: "Hitung" }, { teks: "Foto" }] }));
});

test("tautan tugas dari notifikasi membuka jendelanya", async () => {
  await mount(SAYA, { focusDoc: { focus_type: "todo_task", focus_id: "tdo_1", nonce: 1 }, onClearFocus: () => {} });
  expect(q("todo-detail")).not.toBeNull();
});

test("meja peran yang lama dihitung menyusul: daftarnya tampil dulu, lalu dilengkapi", async () => {
  let lepas;
  const lengkap = new Promise((r) => { lepas = r; });
  const biasa = mockGet.getMockImplementation();
  const diminta = [];
  mockGet.mockImplementation((url, cfg) => {
    if (url !== "/api/kerja/kotak") return biasa(url, cfg);
    diminta.push(cfg.params);
    return cfg.params.tunggu_meja ? lengkap : Promise.resolve({ data: { ...GILIRAN, queues: GILIRAN.queues.slice(0, 2), meja_menyusul: true } });
  });
  await mount(SAYA);
  expect(q("kotak-row-tdo_1")).not.toBeNull();
  expect(q("kotak-meja-menyusul").textContent).toContain("sedang dimuat");
  await act(async () => { lepas({ data: GILIRAN }); }); await flush();
  expect(q("kotak-meja-menyusul")).toBeNull();
  expect(q("kotak-row-finance-desk:tagih")).not.toBeNull();
  expect(diminta.map((p) => !!p.tunggu_meja)).toEqual([false, true]);
});

test("penerima yang sudah tidak aktif ditandai; pilihan meneruskan hanya yang boleh mengerjakan tugas itu", async () => {
  tugas = T({ assignee_id: "u7", assignee_name: "Hendra", penerima_nonaktif: true });
  await mount({ task: ["view", "create", "assign", "view_team"] }, { id: "u2" });
  await klik("kotak-tabs-tim");
  expect(q("todo-row-tdo_1").textContent).toContain("Hendra, sudah tidak aktif");
  await klik("todo-row-tdo_1");
  expect(q("todo-detail-nonaktif").textContent).toContain("Serahkan tugas ini ke orang lain");
  await klik("todo-act-lain");
  await klik("todo-act-serah");
  expect(mockGet).toHaveBeenCalledWith("/api/todo/people", { params: { tugas_id: "tdo_1" } });
  expect(q("todo-alih")).not.toBeNull();
});

test("tugas yang ditutup sistem tidak disebut diselesaikan penerimanya", async () => {
  tugas = T({ status: "selesai", source: "otomatis", done_by: "Ditutup sistem", done_at: "2026-12-24T03:00:00+00:00", lewat_tenggat: false });
  await mount(SAYA);
  await klik("kotak-row-tdo_1");
  expect(q("todo-detail-ditutup").textContent).toMatch(/^Ditutup sistem /);
});
