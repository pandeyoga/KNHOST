// G2-F — layar Stok di Mitra Makloon: baris posisi (mitra, SPK, sisa qty/roll, umur, tenggat), kolom nilai hanya bila
// server mengirimnya (izin lihat HPP), kartu "Lewat tenggat" menyaring lewat server, tombol "Catat progres" hanya untuk
// izin `makloon_order.update` dan mengirim POST progres, "Rantai" membuka pop-up rantai SPK.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonWipView from "../MakloonWipView";
import { ViewPresetProvider } from "../../../../context/ViewPresetContext";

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
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const BARIS = {
  mko_id: "mko_1", mko_number: "KSC/MKO-00012", entity_id: "ent_ksc", spk_status: "in_process", seq: 2, step_count: 3,
  stage_label: "Celup", makloon_id: "mk_c", makloon_name: "Pencelup Jaya", input_name: "Greige Lurik", input_unit: "yard",
  output_unit: "yard", dikirim_qty: 5400, dikirim_roll: 12, sisa_qty: 5400, sisa_roll: 12, kembali_qty: 0, kembali_roll: 0,
  retur_qty: 0, susut_qty: 0, kirim_tanggal: "2026-11-20", umur_hari: 9, due_date: "2026-11-28", due_basis: "kontrak",
  sisa_hari: -1, status_tenggat: "lewat", promised_date: "2026-12-02", progress_pct: 60, progress_note: "mesin kedua",
  progress_by: "MD Uji", progress_count: 1, eta: "2026-12-09", eta_basis: "janji_mitra", estimasi_hasil: 5184,
  rantai: { induk: [{ mko_id: "mko_0", mko_number: "KSC/MKO-00010" }], anak: [] },
  nilai_di_mitra: 45421889.98, nilai_bahan_dikirim: 39999999.98, jasa_diterima: 5421890,
};
const jawab = (nilai) => ({
  items: [nilai ? BARIS : { ...BARIS, nilai_di_mitra: null, nilai_bahan_dikirim: null, jasa_diterima: null }],
  total: 1, ringkasan: { baris: 1, lewat: 1, mendekati: 0, aman: 0, tanpa: 0 }, nilai_terlihat: nilai,
  per_mitra: [{ makloon_id: "mk_c", makloon_name: "Pencelup Jaya", spk: 1, sisa: [{ unit: "yard", qty: 5400 }],
                sisa_roll: 12, lewat: 1, nilai_di_mitra: nilai ? 45421889.98 : null }],
  buku_besar: nilai ? [{ entity_id: "ent_ksc", akun: "1-1350", nilai_di_mitra: 45421889.98, jasa_murni_tertunda: 0,
                         saldo_akun: 45421889.98, selisih: 0 }] : null,
  hari_peringatan: { ent_ksc: 2 },
});
const RANTAI = { mko_id: "mko_1", tersambung: true, tersembunyi: 0, nodes: [
  { mko_id: "mko_0", mko_number: "KSC/MKO-00010", entity_id: "ent_ksc", tingkat: 0, status: "completed",
    material_name: "Benang 30s", final_output_name: "Greige Lurik", posisi: "Selesai", langkah: [], induk: [], anak: ["mko_1"] },
  { mko_id: "mko_1", mko_number: "KSC/MKO-00012", entity_id: "ent_ksc", tingkat: 1, status: "in_process",
    material_name: "Greige Lurik", final_output_name: "Jadi Lurik Merah", posisi: "Di Pencelup Jaya · langkah 2/3 · 9 hari",
    langkah: [], induk: ["mko_0"], anak: [] }] };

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
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.includes("/makloon-wip/rantai/") ? RANTAI : (url.includes("/makloon-wip") ? jawab(nilaiTerlihat) : []) }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("baris posisi: mitra, SPK, sisa qty & roll, umur, lencana tenggat, nilai", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  const row = q("wip-row-mko_1-2");
  expect(row).not.toBeNull();
  expect(row.textContent).toContain("Pencelup Jaya");
  expect(row.textContent).toContain("KSC/MKO-00012");
  expect(row.textContent).toContain("langkah 2/3");
  expect(q("wip-sisa-mko_1-2").textContent).toContain("12 roll");
  expect(q("wip-umur-mko_1-2").textContent).toBe("9 hari di mitra");
  expect(q("wip-tenggat-mko_1-2").textContent).toBe("Lewat tenggat");
  expect(row.textContent).toContain("Janji kirim");
  expect(q("wip-chain-mko_1-2").textContent).toContain("KSC/MKO-00010");
  expect(q("wip-nilai-mko_1-2")).not.toBeNull();
  // G2-fix (I3) — rincian porsi di mitra: bahan + jasa yang melekat
  expect(q("wip-nilai-rinci-mko_1-2").textContent).toMatch(/^bahan Rp\s40\.000\.000 \+ jasa Rp\s5\.421\.890$/);   // rupiah bulat
  expect(q("wip-buku-besar-ent_ksc")).not.toBeNull();
  expect(q("wip-progress-mko_1-2")).toBeNull();   // tanpa izin update
});

test("tanpa izin lihat HPP: kolom nilai & baris buku besar tidak dirender", async () => {
  nilaiTerlihat = false;
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  expect(q("wip-row-mko_1-2")).not.toBeNull();
  expect(q("wip-nilai-mko_1-2")).toBeNull();
  expect(q("wip-buku-besar")).toBeNull();
  expect(q("wip-table").textContent).not.toContain("Nilai di mitra");
});

test("kartu Lewat tenggat menyaring lewat server", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-stat-lewat").click(); });
  await flush();
  const panggil = mockGet.mock.calls.filter(([u]) => u === "/api/makloon-wip");
  expect(panggil[panggil.length - 1][1].params).toMatchObject({ tenggat: "lewat", entity_id: "ent_ksc" });
});

test("Catat progres (izin update) mengirim POST progres; Rantai membuka pop-up", async () => {
  await mount(<MakloonWipView currentUser={pengguna({ makloon_order: ["view", "update"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("wip-progress-mko_1-2").click(); });
  await flush();
  expect(q("mko-progress-modal")).not.toBeNull();
  const isi = (id, v) => {
    const el = q(id);
    const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
    setter.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  };
  await act(async () => { isi("mko-progress-pct", "75"); isi("mko-progress-note", "sisa Kamis"); });
  await act(async () => { q("mko-progress-save").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/makloon-wip/mko_1/steps/2/progress",
    expect.objectContaining({ progress_pct: 75, note: "sisa Kamis" }));
  await act(async () => { q("wip-menu-mko_1-2").click(); });
  await act(async () => { q("wip-rantai-mko_1-2").click(); });
  await flush();
  expect(q("mko-chain-popup")).not.toBeNull();
  expect(q("mko-chain-pos-mko_1").textContent).toContain("Di Pencelup Jaya");
  expect(q("mko-chain-node-mko_0")).not.toBeNull();
});

test("dibuka dari kartu mitra (preset mitra, tinjauan akhir G4 R-1) → muatan pertama sudah tersaring mitra itu", async () => {
  await mount(
    <ViewPresetProvider preset={{ view: "makloon-wip", nonce: 1, mitra: "mk_c", mitraNama: "Pencelup Jaya" }}>
      <MakloonWipView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />
    </ViewPresetProvider>);
  const panggil = mockGet.mock.calls.filter(([u]) => u === "/api/makloon-wip");
  expect(panggil.length).toBeGreaterThan(0);
  expect(panggil.every(([, cfg]) => cfg.params.makloon_id === "mk_c")).toBe(true);
  expect(q("wip-row-mko_1-2")).not.toBeNull();
});
