// PRODUK-1 (T-11 s.d. T-17, U12) — rincian artikel menurut contoh yang disetujui: daftar varian yang bisa dicari dan berhalaman, rincian yang
// mengikuti, stok ditulis sekali menurut pemiliknya, dan warna baru yang dibuat sekaligus tanpa keluar dari jendelanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";
import CatalogWorkspace from "../CatalogWorkspace";
import { GenerateVariants } from "../GenerateVariants";
import { VariantEditor } from "../VariantEditor";
import CustomerPricelistView from "../../sales/CustomerPricelistView";
import { jumlahArtikel, kodeRingkas, pilihanKeadaan, saringBaris, sumbuTambahan, susunBaris } from "../varianBaris";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", BACKEND_URL: "", setActiveEntity: () => {}, setAuthToken: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
const mockAturBarang = jest.fn();
jest.mock("../etalase/etalaseApi", () => ({ ...jest.requireActual("../etalase/etalaseApi"), aturBarang: (...a) => mockAturBarang(...a) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} };
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
window.scrollTo = () => {};

const KODE = "CT-WV26000004-L-GST";
const PT = [{ id: "ent_ksc", short_name: "Sukacita" }, { id: "ent_cst", short_name: "Cipta Sandang" }];
const WARNA = [["39", 1], ["42C", 17], ["33C", 9], ["45C", 20], ["19C", 11], ["27C", 14], ["MAUVE", 35], ["43", 61], ["3/DUSTY PINK", 12], ["21C", 6], ["15", 2], ["3C", 2], ["22C", 1], ["6C", 1], ["HITAM", 3]];
const varian = (nama, i, x = {}) => ({ id: `v${i}`, sku: `${KODE}-${String(i + 1).padStart(3, "0")}-A`, nomor_warna: i + 1, name: `CERUTY ${nama} A`, color: nama, grade: "A", base_unit: "yard", price: 0,
  variant_attrs: { color: nama, grade: "A" }, variant_options: { color: nama, grade: "A" }, lifecycle: "produksi", status: "active", media: [], template_id: "t1", ...x });
const artikel = (x = {}) => ({ id: "t1", name: "CERUTY", sku_prefix: KODE, category: "Woven", fabric_type: "woven", stage: "finished", status: "active", base_unit: "yard", base_price: 0, gramasi: 160, lebar: 1.48,
  perkiraan: ["gramasi", "lebar"], axes: [{ key: "color", label: "Warna", options: WARNA.map(([w]) => ({ code: w, label: w, value: "", hex: "" })) }, { key: "grade", label: "Grade", options: [{ code: "A", label: "A", value: "A", hex: "" }] }],
  variants: WARNA.map(([w], i) => varian(w, i)), ...x });
const angka = (roll, sendiri = 0) => ({ stock_figures: { unit: "yard", global: { rolls: roll, qty: roll * 50 }, local: { rolls: sendiri, qty: sendiri * 50 }, own: { rolls: sendiri, qty: sendiri * 50 } } });
const ringkas = (a) => ({ variants: a.variants.map((v, i) => ({ id: v.id, ...angka(WARNA[i]?.[1] ?? 0) })), totals: caps?.update ? { hpp: null, hpp_qty_costed: 0 } : {} });   // server membuang harga pokok bagi yang tidak berhak

const MD = { role: "md", permissions: { product: ["view", "create", "update", "export", "retire"], audit: ["view"], pricelist: ["view", "manage"], order: ["override"], internal_request: ["create"], field_visibility: ["supplier", "grade", "origin"] } };
const SALES = { role: "sales", permissions: { product: ["view"], field_visibility: [] } };
let induk; let caps;
const jawab = (url) => {
  if (url === "/api/product-catalog/meta") return { permissions: caps, max_media: 30, variant_axes: null };
  if (url === "/api/product-templates") return { items: [], total: 0 };
  if (url === "/api/product-templates/t1") return induk;
  if (url === "/api/product-templates/t1/summary") return ringkas(induk);
  const stok = /\/stock\/figures\/(\w+)$/.exec(url);
  if (stok) { const roll = WARNA[Number(stok[1].slice(1))]?.[1] ?? 0; return { unit: "yard", by_entity: roll ? [{ entity_id: "ent_cst", entity_name: "Cipta Sandang", own: false, available_rolls: roll, available_qty: roll * 50 }] : [], global_status: [{ key: "reserved", rolls: 2, qty: 100 }, { key: "committed", rolls: null, qty: 0 }] }; }
  if (/\/media$/.test(url)) return { items: [], cover_media_id: "" };
  if (/\/master\/usage\//.test(url)) return { name: "x", refs: [{ collection: "inventory_rolls", label: "Roll stok", count: 61 }], policy: "kebijakan", can_delete: false };
  if (/enums$/.test(url)) return { enums: {} };
  if (/color-library$/.test(url)) return ["BASIL", "NILA", "SAGE", "KREM", "BATA", "LILAC"].map((n, i) => ({ id: `c${i}`, code: `KN${i}`, name: n, hex: "#112233" }));
  return [];
};
beforeEach(() => {
  induk = artikel(); caps = { create: true, update: true, delete: true, review: true, rnd_view: true };
  [mockGet, mockPost, mockPatch, mockAturBarang].forEach((m) => m.mockReset());
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab(url) }));
});
let roots = [];
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; delete window.matchMedia; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ").trim();
const tunggu = async (ms = 0) => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, ms / 4)); }); };
// Isian yang baru muncul sesudah jawaban server ditunggu sampai ada, paling lama 2 detik.
const klik = async (id) => { for (let i = 0; i < 40 && !q(id); i += 1) await tunggu(48); await act(async () => { q(id).click(); }); await tunggu(); };
const ketik = async (id, v) => { await act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); await tunggu(); };
const tampil = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); const r = createRoot(host); roots.push(r);
  await act(async () => { r.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={PT} canSwitch>{el}</EntityScopeProvider>); }); await tunggu();
};
const buka = async (user = MD, focus = { templateId: "t1", productId: "" }) => { localStorage.setItem("kn_user", JSON.stringify(user)); await tampil(<CatalogWorkspace currentUser={user} selectedEntity="ent_ksc" focus={focus} legacyView={null} />); await tunggu(240); };
const baris = () => [...document.body.querySelectorAll('[data-testid^="catalog-select-"]:not([data-testid$="-more"])')].map((x) => x.dataset.testid.slice(15));

describe("baris varian", () => {
  test("stok semua PT dan PT sendiri terpisah; urutan, cari, dan saringan memakai baris yang sama", () => {
    const a = artikel(), b = susunBaris(a, ringkas(a));
    expect(jumlahArtikel(b)).toEqual({ varian: 15, roll: 195, jumlah: 9750, ada: 15 });
    const k = pilihanKeadaan(b, "Sukacita");
    expect(k.map((x) => [x.label, x.count])).toEqual([["Semua varian", 15], ["Ada stok", 15], ["Ada di Sukacita", 0], ["Hanya di PT lain", 15], ["Stok habis", 0], ["Tanpa foto", 15], ["Harga belum diisi", 15]]);
    expect(pilihanKeadaan(b).map((x) => x.key)).not.toContain("lain");
    const s = { cari: "", warna: "", keadaan: "", urut: "roll", naik: false };
    expect(saringBaris(b, s, k).slice(0, 3).map((x) => x.nama)).toEqual(["43", "MAUVE", "45C"]);
    expect(saringBaris(b, { ...s, cari: "6c" }, k).map((x) => x.nama)).toEqual(["6C"]);
    expect(saringBaris(b, { ...s, cari: "-008-" }, k).map((x) => x.nama)).toEqual(["43"]);
    expect(saringBaris(b, { ...s, urut: "warna", naik: true }, k).slice(0, 3).map((x) => x.nama)).toEqual(["3/DUSTY PINK", "3C", "6C"]);
    expect(saringBaris(b, { ...s, keadaan: "habis" }, k)).toEqual([]);
  });

  test("M1: saringan 'Ada di PT' dan 'Hanya di PT lain' memakai milik PT, bukan milik kota", () => {
    const a = artikel({ variants: [varian("43", 0), varian("39", 1)] });
    const b = susunBaris(a, { variants: [{ id: "v0", stock_figures: { unit: "yard", local: { rolls: 0, qty: 0 }, own: { rolls: 3, qty: 150 }, global: { rolls: 3, qty: 150 } } }, { id: "v1", ...angka(2) }] });
    expect(pilihanKeadaan(b, "Sukacita").filter((k) => ["sendiri", "lain"].includes(k.key)).map((k) => k.count)).toEqual([1, 1]);
  });

  test("kode ringkas: nomor warna, mutu hanya bila lebih dari satu; artikel lama memakai sisa kodenya", () => {
    const a = artikel();
    expect(kodeRingkas(a, a.variants[7])).toBe("008"); expect(kodeRingkas(a, a.variants[7], true)).toBe("008-A");
    expect(kodeRingkas({ sku_prefix: "KNWVN0020" }, { sku: "KNWVN0020-I-OLVX-XA" })).toBe("I-OLVX-XA");
    expect(kodeRingkas({ sku_prefix: "CT-WV26000004-•-•••" }, { sku: "CT-WV26000004-•-•••-004-••", nomor_warna: 4 }, true)).toBe("004");
  });

  test("yang tidak boleh melihat mutu mendapat satu baris per warna, stoknya dijumlah", () => {
    const tanpa = (v, i) => { const { grade, ...x } = v; return { ...x, id: `m${i}`, name: "CERUTY 43", variant_attrs: { color: "43" } }; };
    const a = artikel({ variants: [varian("43", 0), varian("43", 1), varian("39", 2)].map((v, i) => (i < 2 ? tanpa(v, i) : v)) });
    const b = susunBaris(a, { variants: [{ id: "m0", ...angka(4) }, { id: "m1", ...angka(3, 1) }, { id: "v2", ...angka(1) }] });
    expect(b.map((x) => [x.nama, x.anggota.length, x.roll, x.rollSendiri])).toEqual([["43", 2, 7, 1], ["39", 1, 1, 0]]);
    expect(jumlahArtikel(b).varian).toBe(2);   // kepala artikel menyebut jumlah yang sama dengan daftarnya
  });

  test("VP-3 tinggal menyalakan: dua pemasok = dua baris berdekatan dengan sebutannya, satu pemasok = tanpa sebutan", () => {
    const dua = [varian("43", 0, { versi_pemasok: 1, kelompok_jual: "t1:001", supplier: "Gistex" }), varian("39", 1, { versi_pemasok: 1, kelompok_jual: "t1:002", supplier: "Gistex" }),
      varian("43", 2, { versi_pemasok: 2, kelompok_jual: "t1:001", supplier: "Suritex", nomor_warna: 1 })];
    const b = susunBaris(artikel({ variants: dua }), null);
    expect(saringBaris(b, { cari: "", warna: "", keadaan: "", urut: "warna", naik: true }, []).map((x) => [x.nama, x.pemasok])).toEqual([["39", "Gistex"], ["43", "Gistex"], ["43", "Suritex"]]);
    const sales = susunBaris(artikel({ variants: dua.map(({ supplier, grade, ...v }) => ({ ...v, name: "x", variant_attrs: { color: v.color } })) }), null);
    expect(sales.map((x) => x.pemasok)).toEqual(["Versi 1", "Versi 1", "Versi 2"]);
    expect(susunBaris(artikel(), null).every((x) => !x.pemasok)).toBe(true);
  });

  test("atribut lain menjadi kolom hanya bila isinya memang berbeda", () => {
    const a = artikel({ axes: [{ key: "color", label: "Warna", options: [] }, { key: "origin", label: "Asal", options: [] }, { key: "lot", label: "Lot", options: [] }],
      variants: [varian("43", 0, { variant_attrs: { color: "43", origin: "Impor", lot: "Tidak ada" } }), varian("39", 1, { variant_attrs: { color: "39", origin: "Lokal", lot: "Tidak ada" } })] });
    expect(sumbuTambahan(a, susunBaris(a, null)).map((s) => s.nama)).toEqual(["Asal"]);
  });
});

describe("rincian artikel", () => {
  test("12 baris per halaman, stok terbanyak di atas; mengetik langsung menampilkan rinciannya; tanpa hasil rincian terakhir tetap terbaca", async () => {
    await buka();
    expect(baris()).toHaveLength(12); expect(baris()[0]).toBe("v7");
    expect(teks("catalog-variant-pager-info")).toContain("1–12 dari 15 varian");
    expect(teks("catalog-selected-name")).toBe("Warna 43");
    expect(teks("hero-fact-stock")).toContain("195 roll"); expect(teks("hero-fact-gsm")).toContain("160 gsm"); expect(teks("hero-fact-gsm")).toContain("perkiraan"); expect(teks("hero-fact-width")).toContain("1,48 m");
    await klik("catalog-variant-pager-next"); expect(baris()).toHaveLength(3);
    await ketik("catalog-variant-search", "6c");
    expect(baris()).toEqual(["v13"]); expect(teks("catalog-selected-name")).toBe("Warna 6C"); expect(teks("catalog-selected-sku")).toBe(`${KODE}-014-A`);
    await ketik("catalog-variant-search", "tidak ada ini");
    expect(baris()).toEqual([]); expect(teks("catalog-varian")).toContain("Tidak ada varian yang cocok"); expect(q("catalog-selected-name")).not.toBeNull();
    await klik("catalog-varian-state-reset"); expect(baris()).toHaveLength(12);
    await klik("catalog-varian-urut-warna"); expect(teks(`catalog-select-${baris()[0]}`)).toContain("3/DUSTY PINK");
  });

  test("dibuka dari layar lain: halaman daftarnya ikut ke varian itu, dan `ubah` membuka formulirnya", async () => {
    await buka(MD, { templateId: "t1", productId: "v13", ubah: true });
    expect(teks("catalog-selected-name")).toBe("Warna 6C"); expect(baris()).toContain("v13");
    expect(q("catalog-select-v13").className).toContain("row-focus");
    expect(q("variant-price")).toBeNull(); expect(q("variant-price-tetap")).not.toBeNull(); expect(teks("variant-title")).toBe("Ubah SKU");   // A13: harga SKU yang ada diganti di Harga per PT
  });

  test("stok menurut pemiliknya, tanpa '0 roll' merah; barang PT lain bisa diminta dari sini", async () => {
    await buka(); await tunggu(260);
    expect(teks("catalog-stok-ent_cst")).toContain("Milik Cipta Sandang61 roll"); expect(teks("catalog-stok-sendiri")).toContain("Milik Sukacita0 roll");
    expect(teks("catalog-stok-dipesan")).toContain("2 roll"); expect(q("catalog-stok").innerHTML).not.toContain("danger");
    expect(teks("catalog-minta-barang")).toContain("Barangnya bisa diminta ke Cipta Sandang");
    await klik("catalog-minta-barang-buka"); expect(q("pin-create-modal")).not.toBeNull();
    expect(teks("master-usage-product")).toBe("61 roll stok");
  });

  test("M1: barang milik PT sendiri di gudang luar kotanya tetap 'milik PT'; angka kotanya disebut terpisah, tanpa ajakan meminta", async () => {
    const penjual = { ...SALES, permissions: { ...SALES.permissions, internal_request: ["create"] } };
    caps = {}; induk = artikel({ variants: [varian("43", 0), varian("39", 1)] });
    const asli = mockGet.getMockImplementation();
    mockGet.mockImplementation((url) => (url === "/api/product-templates/t1/summary" ? Promise.resolve({ data: { totals: {}, scope: { site_ids: ["s1"], site_names: ["Bandung"] }, variants: [
      { id: "v0", stock_figures: { unit: "yard", local: { rolls: 0, qty: 0 }, own: { rolls: 3, qty: 150 }, global: { rolls: 3, qty: 150 } } },
      { id: "v1", stock_figures: { unit: "yard", local: { rolls: 0, qty: 0 }, own: { rolls: 0, qty: 0 }, global: { rolls: 2, qty: 90 } } }] } })
      : /figures\/v0$/.test(url) ? Promise.resolve({ data: { unit: "yard", global_status: [], by_entity: [{ entity_id: "ent_ksc", entity_name: "Sukacita", own: true, available_rolls: 3, available_qty: 150 }] } }) : asli(url)));
    await buka(penjual); await tunggu(260);
    expect(teks("catalog-selected-name")).toBe("Warna 43");
    expect(teks("catalog-stok-sendiri")).toMatch(/Milik Sukacita3 roll/); expect(teks("catalog-stok-sendiri")).toContain("0 roll di Bandung");
    expect(q("catalog-minta-barang")).toBeNull();
    await klik("catalog-select-v1"); await tunggu(260);
    expect(teks("catalog-minta-barang")).toContain("Sukacita belum punya warna ini");
  });

  test("yang tidak berhak: tanpa tombol ubah, tanpa nama PT pemilik, tanpa ajakan meminta, tanpa kolom pemasok yang kosong", async () => {
    caps = {}; await buka(SALES); await tunggu(260);
    ["catalog-edit-variant", "catalog-edit-family", "catalog-generate", "catalog-more-button", "catalog-minta-barang", "catalog-isi-harga", "catalog-tab-history", "catalog-tab-rnd"].forEach((id) => expect([id, q(id)]).toEqual([id, null]));
    expect(teks("catalog-stok")).not.toContain("Cipta Sandang"); expect(teks("catalog-stok-semua")).toContain("61 roll");
    await klik("catalog-tab-info");
    expect(teks("catalog-info-tab")).not.toMatch(/Pemasok|HPP/); expect(document.body.querySelector('[aria-label="Asal"]')).toBeNull(); expect(q("family-description-edit")).toBeNull();
  });

  test("'Isi harga' membuka Harga per PT (A13); harga yang ada ditulis dengan satuannya", async () => {
    induk = artikel({ variants: [varian("43", 0, { price: 40000 }), varian("39", 1)] });
    await buka(); await klik("catalog-select-v0");
    expect(teks("catalog-selected-price")).toMatch(/^Harga jual\s?Rp.40\.000 per yard\s?Ganti$/);
    await klik("catalog-select-v1"); await klik("catalog-isi-harga");
    expect(q("pl-setprice-modal")).not.toBeNull(); expect(q("variant-price")).toBeNull();
  });

  test("Informasi produk: kode pemasok dibaca dari kode artikelnya, hanya bagi yang boleh melihat pemasok", async () => {
    induk = artikel({ supplier: "Gistex", origin: "lokal" }); await buka(); await klik("catalog-tab-info");
    expect(teks("catalog-info-tab")).toContain("PemasokGistex"); expect(teks("catalog-info-tab")).toContain("Kode pemasokGST"); expect(teks("catalog-info-tab")).toContain("Asal barangLokal");
  });

  test("satu varian: tanpa daftar; tanpa varian: ajakan menambah", async () => {
    induk = artikel({ variants: [varian("43", 0)] }); await buka();
    expect(q("catalog-varian")).toBeNull(); expect(teks("catalog-selected-name")).toBe("Warna 43");
    for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = "";
    induk = artikel({ variants: [] }); await buka();
    expect(teks("catalog-detail-empty")).toContain("belum punya varian");
    await klik("catalog-detail-empty-action"); expect(q("generate")).not.toBeNull();
  });

  test("HP: layar lain yang menunjuk satu varian langsung membuka rinciannya; kembali tetap ke daftar", async () => {
    window.matchMedia = (s) => ({ matches: Number(/max-width: (\d+)/.exec(s)?.[1]) >= 640, addEventListener: () => {}, removeEventListener: () => {} });
    await buka(MD, { templateId: "t1", productId: "v6" });
    expect(teks("catalog-selected-name")).toBe("Warna MAUVE"); expect(q("catalog-varian")).toBeNull();
    await klik("catalog-varian-panel-kembali"); expect(baris()).toContain("v6");
  });

  test("ukuran perkiraan: 'Sudah diukur' melepas tandanya lewat simpanan artikel, hanya bagi yang boleh mengubah", async () => {
    mockPatch.mockResolvedValue({ data: artikel({ perkiraan: ["lebar"] }) });
    await buka(); await klik("catalog-tab-info");
    await klik("family-diukur-gramasi");
    expect(mockPatch.mock.calls).toEqual([["/api/product-templates/t1", { sudah_diukur: ["gramasi"] }]]);
    for (const x of roots) await act(async () => x.unmount()); roots = []; document.body.innerHTML = ""; caps = {};   // eslint-disable-line no-await-in-loop
    await buka(SALES); await klik("catalog-tab-info"); expect(teks("family-gramasi")).toContain("perkiraan"); expect(q("family-diukur-gramasi")).toBeNull();
  });

  test("catatan saat didaftarkan terbaca di Ubah induk", async () => {
    induk = artikel({ catatan_kerja: "Barang baru opname, berkas A.xlsx" }); await buka(); await klik("catalog-edit-family");
    expect(teks("family-catatan")).toContain("berkas A.xlsx"); expect(q("family-description").value).toBe("");
  });

  test("'Kebijakan produk baru' hanya bagi yang boleh membuka pengaturannya", async () => {
    await buka(); await klik("catalog-more-button");
    expect(q("catalog-add-single")).not.toBeNull(); expect(q("catalog-rnd-policy")).toBeNull();   // di luar navigasi peran: canOpen selalu tidak
  });

  test("varian kembar: hitungan foto di daftar sama dengan foto di rinciannya, dari semua anggotanya", async () => {
    const foto = (id) => ({ id, url: `/x/${id}.jpg`, filename: `${id}.jpg`, kind: "photo", status: "approved" });
    const polos = (v, x) => { const { grade, ...y } = v; return { ...y, name: "CERUTY 43", variant_attrs: { color: "43" }, ...x }; };
    caps = {}; induk = artikel({ variants: [polos(varian("43", 0), { media: [foto("a")] }), polos(varian("43", 1), { media: [foto("b"), foto("c")] }), varian("39", 2)] });
    const asli = mockGet.getMockImplementation();
    mockGet.mockImplementation((url) => (/v0\/media$/.test(url) ? Promise.resolve({ data: { items: [foto("a")], cover_media_id: "" } }) : /v1\/media$/.test(url) ? Promise.resolve({ data: { items: [foto("b"), foto("c")], cover_media_id: "b" } }) : asli(url)));
    await buka(SALES); await ketik("catalog-variant-search", "43"); await tunggu(260);
    expect(document.body.querySelector('[data-testid="catalog-varian"]').textContent).toMatch(/3 ?$|3/); expect(teks("media-heading")).toContain("(3 dari 30)");
    expect(document.body.querySelectorAll('[data-testid^="media-item-"]')).toHaveLength(3);
  });

  test("HP: daftar dulu, lalu rinciannya menggantikan, dan kembali ke daftar dengan pencarian yang sama", async () => {
    window.matchMedia = (s) => ({ matches: Number(/max-width: (\d+)/.exec(s)?.[1]) >= 640, addEventListener: () => {}, removeEventListener: () => {} });
    await buka();
    expect(q("catalog-variant-detail")).toBeNull(); expect(document.body.querySelector(".row-focus")).toBeNull();
    await ketik("catalog-variant-search", "mauve"); await klik("catalog-select-v6");
    expect(teks("catalog-selected-name")).toBe("Warna MAUVE"); expect(q("catalog-varian")).toBeNull();
    await klik("catalog-varian-panel-kembali");
    expect(baris()).toEqual(["v6"]); expect(q("catalog-variant-search").value).toBe("mauve");
  });
});

test("daftar produk menyebut stok semua PT per satuan, dari satu permintaan yang sama", async () => {
  const asli = mockGet.getMockImplementation();
  const baris1 = { ...artikel(), variants: undefined, variant_count: 29, price_min: 0, price_max: 0, stok: { roll: 213, jumlah: { yard: 11840 } } };
  mockGet.mockImplementation((url, o) => (url === "/api/product-templates" ? Promise.resolve({ data: { total: 3, items: [baris1, { ...baris1, id: "t2", stok: { roll: 4, jumlah: { yard: 150.5, kg: 7 } } }, { ...baris1, id: "t3", stok: { roll: 0, jumlah: {} } }] } }) : asli(url, o)));
  await buka(MD, null); await tunggu(320);
  expect(teks("catalog-stok-t1")).toBe("213 roll11.840 yard"); expect(teks("catalog-stok-t2")).toBe("4 roll150,5 yard, 7 kg"); expect(teks("catalog-stok-t3")).toBe("0 roll");
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/product-templates").pop()[1].params).toMatchObject({ stok: true, paginate: true });
});

describe("Tambah varian: warna baru sekaligus", () => {
  const ENAM = [0, 1, 2, 3, 4, 5];
  const siap = async (onDone = () => {}) => {
    await tampil(<GenerateVariants template={artikel()} bolehWarna onClose={() => {}} onDone={onDone} />);
    expect(q("generate-submit").disabled).toBe(true); expect(teks("generate-submit")).toBe("Semua kombinasi sudah ada");
    await klik("generate-tambah-warna"); await tunggu();
    for (const i of ENAM) await klik(`axis-color-pick-c${i}`);
    expect(teks("generate-count")).toBe("6 kombinasi baru"); expect(teks("generate-preview-sku-0")).toBe(`${KODE}-016-A`);
  };
  const simpanInduk = () => mockPatch.mockImplementation((_u, d) => Promise.resolve({ data: { ...artikel(), axes: d.axes } }));

  test("enam warna dari pustaka: disimpan ke artikel lalu dibuat, masing-masing sekali walau tombolnya ditekan dua kali", async () => {
    simpanInduk(); mockPost.mockResolvedValue({ data: { created: 6, skipped: 0, variants: [] } });
    const selesai = jest.fn(); await siap(selesai);
    await act(async () => { q("generate-submit").click(); q("generate-submit").click(); }); await tunggu();
    expect(mockPatch).toHaveBeenCalledTimes(1); expect(mockPost).toHaveBeenCalledTimes(1); expect(selesai).toHaveBeenCalledTimes(1);
    const [alamat, isi] = mockPatch.mock.calls[0];
    expect(alamat).toBe("/api/product-templates/t1"); expect(isi.axes[0].options).toHaveLength(21); expect(isi.dilihat.axes[0].options).toHaveLength(15);
    expect(mockPost.mock.calls[0][1].axes[0].options.map((o) => o.label)).toEqual(["BASIL", "NILA", "SAGE", "KREM", "BATA", "LILAC"]);
  });

  test("pembuatannya gagal sesudah warnanya tersimpan: menekan lagi hanya melanjutkan pembuatannya", async () => {
    simpanInduk(); mockPost.mockRejectedValueOnce({ response: { data: { detail: "Induk sedang diproses." } } }).mockResolvedValue({ data: { created: 6, skipped: 0, variants: [] } });
    const selesai = jest.fn(); await siap(selesai);
    await klik("generate-submit"); expect(teks("generate-error")).toBe("Induk sedang diproses."); expect(selesai).not.toHaveBeenCalled();
    await klik("generate-submit");
    expect(mockPatch).toHaveBeenCalledTimes(1); expect(mockPost).toHaveBeenCalledTimes(2); expect(selesai).toHaveBeenCalledTimes(1);
  });

  test("artikelnya baru saja diubah orang lain: warnanya digabung dan tekanan berikutnya berhasil", async () => {
    const baru = artikel(); baru.axes = [{ ...baru.axes[0], options: [...baru.axes[0].options, { code: "TEAL", label: "TEAL", value: "TEAL", hex: "" }] }, baru.axes[1]]; baru.updated_at = "2026-12-28T10:00:00";
    const asli = mockGet.getMockImplementation();
    mockGet.mockImplementation((url) => (url === "/api/product-templates/t1" ? Promise.resolve({ data: baru }) : asli(url)));
    mockPatch.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "ISIAN_USANG", message: "Atribut sudah diubah Rina sejak layar ini dibuka.", isian: [{ field: "axes" }], terkini: {} } } } });
    mockPatch.mockImplementation((_u, d) => Promise.resolve({ data: { ...baru, axes: d.axes } })); mockPost.mockResolvedValue({ data: { created: 6, skipped: 0, variants: [] } });
    const selesai = jest.fn(); await siap(selesai);
    await klik("generate-submit");
    expect(teks("generate-error")).toMatch(/digabung/); expect(teks("generate-count")).toBe("6 kombinasi baru"); expect(mockPost).not.toHaveBeenCalled();
    await klik("generate-submit");
    const isi = mockPatch.mock.calls[1][1];
    expect(isi.dilihat.axes[0].options.map((o) => o.code)).toContain("TEAL"); expect(isi.axes[0].options.map((o) => o.code)).toEqual(expect.arrayContaining(["TEAL", "KN0", "KN5"]));
    expect(mockPost.mock.calls[0][1].axes[0].options.map((o) => o.label)).toEqual(["BASIL", "NILA", "SAGE", "KREM", "BATA", "LILAC"]); expect(selesai).toHaveBeenCalledTimes(1);
  });

  test("menambah satu warna = satu warna, juga bila artikelnya belum lengkap semua grade", async () => {
    const a = artikel(); a.axes = [a.axes[0], { ...a.axes[1], options: [{ code: "A", label: "A", value: "A", hex: "" }, { code: "B", label: "B", value: "B", hex: "" }] }];
    await tampil(<GenerateVariants template={a} bolehWarna onClose={() => {}} onDone={() => {}} />);
    await klik("generate-option-grade-B"); await klik("generate-tambah-warna"); await tunggu(); await klik("axis-color-pick-c0");
    expect(teks("generate-count")).toBe("1 kombinasi baru");
    await klik("generate-option-color-39"); await klik("axis-color-pick-c1");   // yang dicentang lagi sesudahnya tetap ikut
    expect(teks("generate-count")).toMatch(/^2 kombinasi baru/); expect(teks("generate-existing-count")).toContain("1 sudah ada");
  });

  test("menambah satu warna walau kombinasi lama belum lengkap: centang lama dilepas", async () => {
    const a = artikel(); a.variants = a.variants.slice(0, 3);   // dua belas warna di artikel belum punya variannya
    await tampil(<GenerateVariants template={a} bolehWarna onClose={() => {}} onDone={() => {}} />);
    await klik("generate-tambah-warna"); await tunggu(); await klik("axis-color-pick-c0");
    expect(teks("generate-count")).toBe("1 kombinasi baru");
  });

  test("tanpa izin mengubah artikel: tidak ditawari menambah warna", async () => {
    await tampil(<GenerateVariants template={artikel()} onClose={() => {}} onDone={() => {}} />);
    expect(q("generate-tambah-warna")).toBeNull();
  });
});

test("SKU sudah lahir tetapi sorotannya gagal: harga yang dibetulkan sesudahnya ikut tersimpan, tanpa SKU kedua", async () => {
  const asli = mockGet.getMockImplementation();
  mockGet.mockImplementation((url) => (/etalase/.test(url) ? Promise.resolve({ data: { bagian: [{ id: "e1", jenis: "bagian", nama: "Fokus", barang: [] }] } }) : asli(url)));
  let gagal = true; const lahir = { ...varian("NILA", 20), id: "baru1", price: 40000, description: "" };
  mockPost.mockImplementation((url) => (url === "/api/products" ? Promise.resolve({ data: lahir }) : Promise.resolve({ data: {} })));
  mockAturBarang.mockImplementation(() => (gagal ? Promise.reject({ response: { data: { detail: "Sorotan gagal." } } }) : Promise.resolve({})));   // eslint-disable-line prefer-promise-reject-errors
  mockPatch.mockImplementation((_u, d) => Promise.resolve({ data: { ...lahir, ...d.data } }));
  const simpan = jest.fn();
  await tampil(<VariantEditor template={artikel()} product={null} bolehSorot onClose={() => {}} onSaved={simpan} />);
  // FormModal memindahkan fokus ke isian pertama sesaat sesudah terbuka; daftar pilihan yang dibuka sebelum itu tertutup lagi.
  for (let i = 0; i < 40 && !document.activeElement?.closest('[role="dialog"]'); i += 1) await tunggu(48);
  await klik("variant-sorotan-pilih"); await klik("variant-sorotan-pilih-opsi-e1");
  await ketik("variant-price", "40000"); await klik("variant-save");
  expect(teks("variant-error")).toContain("Sorotan gagal."); expect(simpan).not.toHaveBeenCalled();
  gagal = false; await ketik("variant-price", "45750"); await klik("variant-save");
  expect(mockPost.mock.calls.filter(([u]) => u === "/api/products")).toHaveLength(1);
  expect(mockPatch.mock.calls.map(([u, d]) => [u, Number(d.data.price), d.dilihat.price])).toEqual([["/api/products/baru1", 45750, 40000]]); expect(simpan).toHaveBeenCalledWith("baru1");
});

test("T-17: Harga per Pelanggan terbuka berisi pelanggan yang sudah punya harga; menekan namanya membuka harganya", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/customer-prices/pelanggan"
    ? { items: [{ customer_id: "c1", name: "Toko Melati", city: "Bandung", berlaku: 3, menunggu: 1, khusus: 0, terjadwal: 0, terakhir: "2026-12-01T03:00:00+00:00" },
      { customer_id: "c2", name: "Toko Kenanga", city: "Solo", berlaku: 0, menunggu: 0, khusus: 2, terjadwal: 0, terakhir: "2026-11-01T03:00:00+00:00" }], total: 2, page: 1, page_size: 25, has_more: false }
    : url === "/api/customer-prices" ? { items: [], total: 0, with_customer_price: 3 } : [] }));
  await tampil(<CustomerPricelistView entities={PT.map((e) => ({ ...e, status: "active" }))} selectedEntity="ent_ksc" currentUser={{ role: "admin", permissions: { pricelist: ["view", "manage"] } }} />);
  await tunggu(420);
  expect(teks("cpl-pelanggan-c1")).toContain("Toko Melati"); expect(teks("cpl-pelanggan-c1")).toContain("3 barang"); expect(document.body.textContent).not.toContain("Pilih pelanggan dulu");
  await klik("cpl-pelanggan-c1"); await tunggu(420);
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/customer-prices").pop()[1].params).toMatchObject({ customer_id: "c1", only_with_price: true });
  const panggil = mockGet.mock.calls.filter(([u]) => u === "/api/customer-prices"); expect(panggil.length).toBeGreaterThan(0); expect(panggil[0][1].params.customer_id).toBe("c1");
  await klik("cpl-kembali"); expect(q("cpl-pelanggan")).not.toBeNull();
  // Yang punya harga khusus: harga khususnya dulu, dan saringannya terlihat serta bisa dilepas.
  await tunggu(420); await klik("cpl-pelanggan-c2"); await tunggu(420);
  expect(mockGet.mock.calls.filter(([u]) => u === "/api/customer-prices").pop()[1].params).toMatchObject({ customer_id: "c2", only_with_special: true });
  expect(teks("cpl-only-with-price")).toContain("Punya harga khusus");
  await klik("cpl-kembali"); await klik("cpl-pilih-lain"); expect(teks("cpl-pilih-lain")).toBe("Atur harga pelanggan lain"); expect(q("cpl-customer-select-search")).not.toBeNull();
});
