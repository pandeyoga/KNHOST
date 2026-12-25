// G4-D — layar pemantauan makloon: baris per artikel + saringan artikel, riwayat catatan progres + lampiran, catat progres
// dengan lampiran opsional (diunggah sesudah catatan tersimpan; galat unggah tidak menghilangkan catatan), rantai artikel
// dengan posisi tiap mata rantai (angka gudang/nilai hanya bila server mengirimnya).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonWipView from "../MakloonWipView";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/LineFilter", () => () => null);
jest.mock("../../../../components/EntityBadge", () => () => null);
jest.mock("../../../../components/MediaLightbox", () => () => null);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const BARIS = {
  mko_id: "mko_1", mko_number: "KSC/MKO-00012", entity_id: "ent_ksc", spk_status: "in_process", seq: 1, step_count: 2,
  stage_label: "Tenun", makloon_id: "mk_a", makloon_name: "Penenun Jaya", input_name: "Benang 30s", input_unit: "kg",
  input_product_id: "p_y", output_product_id: "p_g", artikel_id: "p_j", artikel_nama: "Jadi Lurik Merah",
  output_unit: "yard", dikirim_qty: 300, dikirim_roll: 3, sisa_qty: 300, sisa_roll: 3, kembali_qty: 0, kembali_roll: 0,
  retur_qty: 0, susut_qty: 0, kirim_tanggal: "2026-11-20", umur_hari: 5, due_date: "2026-11-28", sisa_hari: -1,
  status_tenggat: "lewat", progress_pct: 60, progress_note: "mesin kedua", progress_by: "MD Uji", progress_count: 2,
  eta: "2026-12-09", eta_basis: "janji_mitra", estimasi_hasil: 1500, rantai: { induk: [], anak: [] },
  nilai_di_mitra: 300000, nilai_bahan_dikirim: 300000, jasa_diterima: 0,
};
const jawab = (nilai) => ({
  items: [nilai ? BARIS : { ...BARIS, nilai_di_mitra: null, nilai_bahan_dikirim: null, jasa_diterima: null }],
  total: 1, ringkasan: { baris: 1, lewat: 1, mendekati: 0, aman: 0, tanpa: 0 }, nilai_terlihat: nilai,
  per_mitra: [{ makloon_id: "mk_a", makloon_name: "Penenun Jaya", spk: 1, sisa: [{ unit: "kg", qty: 300 }], sisa_roll: 3,
                lewat: 1, nilai_di_mitra: nilai ? 300000 : null }],
  per_artikel: [{ artikel_id: "p_j", artikel_nama: "Jadi Lurik Merah", spk: 1, sisa: [{ unit: "kg", qty: 300 }],
                  sisa_roll: 3, lewat: 1, nilai_di_mitra: nilai ? 300000 : null }],
  buku_besar: null, hari_peringatan: { ent_ksc: 2 },
});
const RIWAYAT = { mko_id: "mko_1", mko_number: "KSC/MKO-00012", catatan: [
  { id: "mkp_2", seq: 1, stage_label: "Tenun", makloon_name: "Penenun Jaya", at: "2026-11-26T03:00:00+00:00", by: "MD Uji",
    pct: 60, qty_done: 1200, output_unit: "yard", promised_date: "2026-12-02", note: "mesin kedua menyusul",
    lampiran: [{ id: "att_1", filename: "mesin.png", content_type: "image/png", size: 100 }] },
  { id: "mkp_1", seq: 1, stage_label: "Tenun", makloon_name: "Penenun Jaya", at: "2026-11-25T03:00:00+00:00", by: "Admin Gudang",
    pct: 30, qty_done: null, output_unit: "yard", promised_date: "", note: "", lampiran: [] }] };
const node = (o) => ({ template_id: "t", nama: "X", tahap: "yarn", tahap_label: "Benang", produk: [{ id: "p", sku: "SKU", name: "X" }],
  titik: false, induk: [], anak: [], gudang: null, di_mitra: { qty: [], roll: 0, spk: 0, lewat: 0, nilai_di_mitra: null },
  menuju: { qty: [], spk: 0 }, ...o });
const RANTAI_ART = (nilai) => ({ product_id: "p_j", lengkap: true, nilai_terlihat: nilai, gudang_terlihat: true, nodes: [
  node({ template_id: "ty", nama: "Benang 30s", tahap: "yarn", tahap_label: "Benang",
    gudang: { qty: [{ unit: "kg", qty: 40 }], roll: 2 },
    di_mitra: { qty: [{ unit: "kg", qty: 300 }], roll: 3, spk: 1, lewat: 1, nilai_di_mitra: nilai ? 300000 : null } }),
  node({ template_id: "tg", nama: "Greige Lurik", tahap: "grey", tahap_label: "Greige",
    gudang: { qty: [{ unit: "yard", qty: 500 }], roll: 2 }, menuju: { qty: [{ unit: "yard", qty: 1500 }], spk: 1 } }),
  node({ template_id: "tj", nama: "Jadi Lurik Merah", tahap: "finished", tahap_label: "Jadi", titik: true,
    gudang: { qty: [], roll: 0 } })] });

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const pengguna = (perms) => ({ id: "u1", role: "md", permissions: perms });

let nilaiTerlihat = true;
beforeEach(() => {
  nilaiTerlihat = true;
  mockGet.mockImplementation((url) => {
    if (url.includes("/makloon-wip/rantai-artikel/")) return Promise.resolve({ data: RANTAI_ART(nilaiTerlihat) });
    if (url.endsWith("/progress")) return Promise.resolve({ data: RIWAYAT });
    if (url.includes("/makloon-wip")) return Promise.resolve({ data: jawab(nilaiTerlihat) });
    return Promise.resolve({ data: [] });
  });
  mockPost.mockImplementation((url) => Promise.resolve({
    data: url.endsWith("/progress") ? { steps: [{ seq: 1, progress_notes: [{ id: "mkp_baru" }] }] } : {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

const isi = (id, v) => {
  const el = q(id);
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  setter.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
};
const berkas = (nama, tipe = "image/png") => new File([new Uint8Array([137, 80, 78, 71])], nama, { type: tipe });
async function pilihBerkas(id, daftar) {
  const el = q(id);
  Object.defineProperty(el, "files", { value: daftar, configurable: true });
  await act(async () => { el.dispatchEvent(new Event("change", { bubbles: true })); });
}

test("baris menampilkan artikel, tabel per artikel, dan saringan artikel dikirim ke server", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  expect(q("wip-artikel-mko_1-1").textContent).toContain("Jadi Lurik Merah");
  const pa = q("wip-artikel-row-p_j");
  expect(pa.textContent).toContain("Jadi Lurik Merah");
  expect(pa.textContent).toContain("300 kg");
  expect(pa.textContent).toContain("Rp");   // nilai terlihat
  expect(q("wip-artikel-filter")).not.toBeNull();
});

test("tanpa nilai: tabel per artikel tidak merender kolom nilai", async () => {
  nilaiTerlihat = false;
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  expect(q("wip-artikel-row-p_j").textContent).not.toContain("Rp");
  expect(q("wip-per-artikel").textContent).not.toContain("Nilai");
});

test("Riwayat membuka catatan (siapa, isi) + lampiran; tambah lampiran hanya untuk izin update", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-menu-mko_1-1").click(); });
  await act(async () => { q("wip-riwayat-mko_1-1").click(); });
  await flush();
  expect(q("mko-progress-note-mkp_2").textContent).toContain("MD Uji");
  expect(q("mko-progress-note-mkp_2").textContent).toContain("60% selesai");
  expect(q("mko-progress-note-text-mkp_2").textContent).toBe("mesin kedua menyusul");
  expect(q("mko-progress-att-att_1").textContent).toContain("mesin.png");
  expect(q("mko-progress-add-att-mkp_1")).toBeNull();   // tanpa izin update
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-wip/mko_1/progress");
});

test("izin update: tambah lampiran dari Riwayat mengunggah ke catatan yang dipilih", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view", "update"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-menu-mko_1-1").click(); });
  await act(async () => { q("wip-riwayat-mko_1-1").click(); });
  await flush();
  expect(q("mko-progress-add-att-mkp_1")).not.toBeNull();
  const f = berkas("bukti.png");
  await pilihBerkas("mko-progress-file-mkp_1", [f]);
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/makloon-wip/mko_1/steps/1/progress/mkp_1/lampiran", expect.any(FormData));
});

test("catat progres + lampiran: catatan dikirim dulu, lalu berkas ke catatan yang baru lahir", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view", "update"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-progress-mko_1-1").click(); });
  await flush();
  await act(async () => { isi("mko-progress-pct", "75"); });
  await pilihBerkas("mko-progress-files", [berkas("a.png"), berkas("b.pdf", "application/pdf")]);
  expect(q("mko-progress-file-list").textContent).toContain("a.png");
  await act(async () => { q("mko-progress-save").click(); });
  await flush();
  const urls = mockPost.mock.calls.map(([u]) => u);
  expect(urls).toEqual(["/api/makloon-wip/mko_1/steps/1/progress",
    "/api/makloon-wip/mko_1/steps/1/progress/mkp_baru/lampiran", "/api/makloon-wip/mko_1/steps/1/progress/mkp_baru/lampiran"]);
});

test("galat unggah lampiran tidak menghilangkan catatan: pesan jelas, tombol berubah jadi Tutup", async () => {
  mockPost.mockImplementation((url) => (url.endsWith("/lampiran")
    ? Promise.reject({ response: { data: { detail: "Ukuran file melebihi batas 10 MB." } } })
    : Promise.resolve({ data: { steps: [{ seq: 1, progress_notes: [{ id: "mkp_baru" }] }] } })));
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view", "update"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-progress-mko_1-1").click(); });
  await flush();
  await act(async () => { isi("mko-progress-pct", "75"); });
  await pilihBerkas("mko-progress-files", [berkas("besar.png")]);
  await act(async () => { q("mko-progress-save").click(); });
  await flush();
  const modal = q("mko-progress-modal");
  expect(modal.textContent).toContain("Catatan progres tersimpan");
  expect(modal.textContent).toContain("besar.png");
  expect(modal.textContent).toContain("Ukuran file melebihi batas 10 MB.");
  expect(q("mko-progress-save").textContent.trim()).toBe("Tutup");
  // tidak mengirim catatan kedua
  expect(mockPost.mock.calls.filter(([u]) => u.endsWith("/progress")).length).toBe(1);
});

test("Rantai artikel: mata rantai berurut dengan gudang · di mitra · menuju; nilai hanya bila terlihat", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-menu-mko_1-1").click(); });
  await act(async () => { q("wip-rantai-artikel-mko_1-1").click(); });
  await flush();
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-wip/rantai-artikel/p_j", { params: { entity_id: "ent_ksc" } });
  const urutan = Array.from(document.body.querySelectorAll('[data-testid^="mko-article-node-"]')).map((e) => e.getAttribute("data-testid"));
  expect(urutan).toEqual(["mko-article-node-ty", "mko-article-node-tg", "mko-article-node-tj"]);
  expect(q("mko-article-gudang-tg").textContent).toContain("500 yard");
  expect(q("mko-article-mitra-ty").textContent).toContain("300 kg");
  expect(q("mko-article-mitra-ty").textContent).toContain("1 lewat tenggat");
  expect(q("mko-article-menuju-tg").textContent).toContain("1.500 yard");
  expect(q("mko-article-nilai-ty")).not.toBeNull();
  expect(q("mko-article-chain-incomplete")).toBeNull();
});

test("Rantai artikel tanpa nilai: baris nilai tidak dirender; rantai belum lengkap diberi petunjuk", async () => {
  nilaiTerlihat = false;
  mockGet.mockImplementation((url) => {
    if (url.includes("/makloon-wip/rantai-artikel/")) return Promise.resolve({ data: { ...RANTAI_ART(false), lengkap: false } });
    return Promise.resolve({ data: url.includes("/makloon-wip") ? jawab(false) : [] });
  });
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-menu-mko_1-1").click(); });
  await act(async () => { q("wip-rantai-artikel-mko_1-1").click(); });
  await flush();
  expect(q("mko-article-nilai-ty")).toBeNull();
  expect(q("mko-article-chain-incomplete")).not.toBeNull();
});
