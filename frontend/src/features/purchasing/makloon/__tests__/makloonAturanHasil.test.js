// G5-D — layar Aturan Hasil Makloon (tingkat, susut, berlaku, hasil nyata; + Aturan & Versi baru hanya untuk izin
// `makloon.configure`; batal versi mendatang beralasan) dan Perkiraan Hasil Jadi (tiga sumber terpisah, HPP "Rp ••••"
// bila disamarkan server).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonYieldRulesView from "../MakloonYieldRulesView";
import MakloonEstimateView from "../MakloonEstimateView";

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
const mockAskReason = jest.fn();
jest.mock("../../../../services/confirmService", () => ({ askReason: (...a) => mockAskReason(...a) }));
// Pemilih produk diganti tombol uji yang langsung memilih artikel jadi.
jest.mock("../../../../components/ProductSelect", () => (props) => (
  <button type="button" data-testid={props.triggerTestId} onClick={() => props.onSelect({ id: "prd_v", name: "Jadi Lurik" })}>
    pilih</button>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ATURAN = {
  items: [
    { id: "myr_1", entity_id: "ent_ksc", stage_code: "celup", stage_label: "Celup (Dyeing)", artikel_id: "tpl_v",
      artikel_nama: "Jadi Lurik", makloon_id: "mk_c", makloon_name: "Pencelup Jaya", susut_pct: 4.5, sisa_pct: null,
      yield_factor: null, aktif: true, berlaku_dari: "2026-11-30", tingkat: "mitra_artikel", status_berlaku: "berlaku",
      created_by: "Admin", pembanding: { langkah: 2, susut_nyata_pct: 5.67, satuan: "yard", per_satuan: [] } },
    { id: "myr_2", entity_id: "ent_ksc", stage_code: "celup", stage_label: "Celup (Dyeing)", artikel_id: "", artikel_nama: "",
      makloon_id: "", makloon_name: "", susut_pct: 5, aktif: true, berlaku_dari: "2026-12-10", tingkat: "tahap",
      status_berlaku: "mendatang", pembanding: null },
  ],
  total: 2, page: 1, page_size: 200, hari_ini: "2026-11-30",
};
const PERKIRAAN = {
  ready: true, produk: { product_id: "prd_v", name: "Jadi Lurik", satuan: "yard" }, rute: { name: "Benang sampai jadi" },
  langkah: [{ seq: 1, tahap: "Celup", mitra: "Pencelup Jaya", bahan: "PFD", hasil: "Jadi", satuan_bahan: "yard",
              satuan_hasil: "yard", susut_pct: 4, sumber_susut: "kontrak KSC/SCT-1", faktor: 0.96, pembanding: null }],
  label_sumber: { stok: "Stok tersedia", di_mitra: "Di mitra / SPK berjalan", po: "PO bahan belum datang" },
  sumber: {
    stok: [{ product_id: "prd_g", name: "Greige Lurik", tahap: "Greige", qty: 500, satuan: "yard", faktor: 0.9408,
             estimasi_jadi: 470.4, hpp_per_unit: "••••", nilai_bahan: "••••" }],
    di_mitra: [{ product_id: "prd_v", name: "Jadi Lurik", tahap: "Jadi", qty: 192, satuan: "yard", faktor: 1,
                 estimasi_jadi: 192, doc_id: "mko_1", number: "KSC/MKO-00012", posisi: "Di Pencelup Jaya · langkah 1/1",
                 hpp_per_unit: "••••" }],
    po: [],
  },
  total: { stok: 470.4, di_mitra: 192, po: 0, semua: 662.4 }, hpp: { semua: { hpp_rata: "••••" } },
};

const KEBUTUHAN = {
  ready: true, produk: { product_id: "prd_v", name: "Jadi Lurik", satuan: "yard" }, asal: { jenis: "rute", nama: "Benang sampai jadi" },
  bahan: { product_id: "prd_g", name: "Greige Lurik", satuan: "yard", butuh: 1062.92, ada: 500, kurang: 562.92 },
  rantai: [{ jenis: "barang", product_id: "prd_v", name: "Jadi Lurik", tahap: "Jadi", butuh: 1000, ada: 0, satuan: "yard" },
    { jenis: "proses", tahap: "Celup", mitra: "Pencelup Jaya", susut_pct: 4, sumber_susut: "kontrak KSC/SCT-1" },
    { jenis: "barang", product_id: "prd_g", name: "Greige Lurik", tahap: "Greige", butuh: 1062.92, ada: 500, satuan: "yard" }],
};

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
const pengguna = (perms) => ({ id: "u1", role: "manager", permissions: perms });

beforeEach(() => {
  mockGet.mockImplementation((url) => Promise.resolve({
    data: url.includes("/makloon-hasil/aturan") ? ATURAN : url.includes("/makloon-perkiraan/kebutuhan") ? KEBUTUHAN : (url.includes("/makloon-perkiraan") ? PERKIRAAN : []) }));
  mockPost.mockImplementation(() => Promise.resolve({ data: {} }));
  mockAskReason.mockImplementation(() => Promise.resolve("salah ketik angka"));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("Aturan Hasil: tingkat, susut, status berlaku, hasil nyata; tanpa izin ubah tidak ada tombol", async () => {
  await mount(<MakloonYieldRulesView currentUser={pengguna({ makloon_order: ["view"] })} selectedEntity="ent_ksc" />);
  expect(q("yield-rule-tingkat-myr_1").textContent).toContain("Mitra × artikel, Jadi Lurik, Pencelup Jaya");
  expect(q("yield-rule-row-myr_1").textContent).toContain("4,5%");
  expect(q("yield-rule-status-myr_1").textContent).toBe("Berlaku");
  expect(q("yield-rule-status-myr_2").textContent).toBe("Mendatang");
  expect(q("yield-rule-nyata-myr_1").textContent).toContain("5,67%");
  expect(q("yield-rule-nyata-myr_2").textContent).toContain("belum ada penerimaan");
  expect(q("yield-rules-add")).toBeNull();
  expect(q("yield-rule-versi-myr_1")).toBeNull();
});

test("Aturan Hasil: izin makloon.configure → + Aturan, Versi baru, Batalkan versi mendatang (alasan)", async () => {
  await mount(<MakloonYieldRulesView currentUser={pengguna({ makloon: ["configure"], makloon_order: ["view"] })}
    selectedEntity="ent_ksc" />);
  expect(q("yield-rules-add")).not.toBeNull();
  await act(async () => { q("yield-rule-versi-myr_1").click(); });
  await flush();
  expect(q("yield-rule-modal")).not.toBeNull();
  await act(async () => { q("yield-rule-save").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/makloon-hasil/aturan", expect.objectContaining({
    stage_code: "celup", artikel_id: "tpl_v", makloon_id: "mk_c", susut_pct: 4.5, aktif: true, berlaku_dari: "2026-11-30" }));
  await act(async () => { q("yield-rule-batal-myr_2").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/makloon-hasil/aturan/myr_2/batal", { alasan: "salah ketik angka" });
});

test("Aturan Hasil: Semua PT → tombol + Aturan mati", async () => {
  await mount(<MakloonYieldRulesView currentUser={pengguna({ makloon: ["configure"] })} selectedEntity="all" />);
  expect(q("yield-rules-add").disabled).toBe(true);
});

// GUDANG-2 (T-37): rinciannya dibuka dari alat hitung; isinya sama dengan layar lama.
test("Perkiraan Hasil Jadi: tiga sumber terpisah, ringkasan, HPP tersamar tampil Rp ••••", async () => {
  await mount(<MakloonEstimateView currentUser={pengguna({ makloon_estimate: ["view"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("estimate-product").click(); });
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
  await act(async () => { q("hitung-rinci").click(); });
  await flush();
  expect(mockGet).toHaveBeenCalledWith("/api/makloon-perkiraan", { params: { product_id: "prd_v" } });
  expect(q("estimate-stok-jadi-0").textContent).toBe("470,4 yard");
  expect(q("estimate-di_mitra-jadi-0").textContent).toBe("192 yard");
  expect(q("estimate-po-empty")).not.toBeNull();
  expect(q("estimate-total-semua").textContent).toContain("662,4 yard");
  expect(q("estimate-stok-hpp-0").textContent).toBe("Rp ••••");
  expect(q("estimate-total-hpp").textContent).toContain("Rp ••••");
  expect(q("estimate-step-1").textContent).toContain("kontrak KSC/SCT-1");
});
