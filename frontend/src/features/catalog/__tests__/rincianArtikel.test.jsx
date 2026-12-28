// PRODUK-1 (T-11 s.d. T-17, U12) — rincian artikel menurut contoh yang disetujui: daftar varian yang bisa dicari dan berhalaman, rincian yang
// mengikuti, stok ditulis sekali menurut pemiliknya, dan warna baru yang dibuat sekaligus tanpa keluar dari jendelanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";
import CatalogWorkspace from "../CatalogWorkspace";
import { GenerateVariants } from "../GenerateVariants";
import CustomerPricelistView from "../../sales/CustomerPricelistView";
import { jumlahArtikel, kodeRingkas, pilihanKeadaan, saringBaris, sumbuTambahan, susunBaris } from "../varianBaris";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", BACKEND_URL: "", setActiveEntity: () => {}, setAuthToken: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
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
const angka = (roll, sendiri = 0) => ({ stock_figures: { unit: "yard", global: { rolls: roll, qty: roll * 50 }, local: { rolls: sendiri, qty: sendiri * 50 } } });
const ringkas = (a) => ({ variants: a.variants.map((v, i) => ({ id: v.id, ...angka(WARNA[i]?.[1] ?? 0) })), totals: caps?.update ? { hpp: null, hpp_qty_costed: 0 } : {} });   // server membuang harga pokok bagi yang tidak berhak

const MD = { role: "md", permissions: { product: ["view", "create", "update", "export", "retire"], audit: ["view"], order: ["override"], internal_request: ["create"], field_visibility: ["supplier", "grade", "origin"] } };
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
  [mockGet, mockPost, mockPatch].forEach((m) => m.mockReset());
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab(url) }));
});
let roots = [];
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; delete window.matchMedia; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ").trim();
const tunggu = async (ms = 0) => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, ms / 4)); }); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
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
    expect(q("variant-price")).not.toBeNull(); expect(teks("variant-title")).toBe("Ubah SKU");
  });

  test("stok menurut pemiliknya, tanpa '0 roll' merah; barang PT lain bisa diminta dari sini", async () => {
    await buka(); await tunggu(260);
    expect(teks("catalog-stok-ent_cst")).toContain("Milik Cipta Sandang61 roll"); expect(teks("catalog-stok-sendiri")).toContain("Milik Sukacita0 roll");
    expect(teks("catalog-stok-dipesan")).toContain("2 roll"); expect(q("catalog-stok").innerHTML).not.toContain("danger");
    expect(teks("catalog-minta-barang")).toContain("Barangnya bisa diminta ke Cipta Sandang");
    await klik("catalog-minta-barang-buka"); expect(q("pin-create-modal")).not.toBeNull();
    expect(teks("master-usage-product")).toBe("61 roll stok");
  });

  test("yang tidak berhak: tanpa tombol ubah, tanpa nama PT pemilik, tanpa ajakan meminta, tanpa kolom pemasok yang kosong", async () => {
    caps = {}; await buka(SALES); await tunggu(260);
    ["catalog-edit-variant", "catalog-edit-family", "catalog-generate", "catalog-more-button", "catalog-minta-barang", "catalog-isi-harga", "catalog-tab-history", "catalog-tab-rnd"].forEach((id) => expect([id, q(id)]).toEqual([id, null]));
    expect(teks("catalog-stok")).not.toContain("Cipta Sandang"); expect(teks("catalog-stok-semua")).toContain("61 roll");
    await klik("catalog-tab-info");
    expect(teks("catalog-info-tab")).not.toMatch(/Pemasok|HPP/); expect(document.body.querySelector('[aria-label="Asal"]')).toBeNull(); expect(q("family-description-edit")).toBeNull();
  });

  test("'Isi harga' membuka formulir varian; harga yang ada ditulis dengan satuannya", async () => {
    induk = artikel({ variants: [varian("43", 0, { price: 40000 }), varian("39", 1)] });
    await buka(); await klik("catalog-select-v0");
    expect(teks("catalog-selected-price")).toMatch(/^Harga jual\s?Rp.40\.000 per yard$/);
    await klik("catalog-select-v1"); await klik("catalog-isi-harga");
    expect(q("variant-price")).not.toBeNull();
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

  test("tanpa izin mengubah artikel: tidak ditawari menambah warna", async () => {
    await tampil(<GenerateVariants template={artikel()} onClose={() => {}} onDone={() => {}} />);
    expect(q("generate-tambah-warna")).toBeNull();
  });
});

test("T-17: Harga per Pelanggan terbuka berisi pelanggan yang sudah punya harga; menekan namanya membuka harganya", async () => {
  mockGet.mockImplementation((url) => Promise.resolve({ data: url === "/api/customer-prices/pelanggan"
    ? { items: [{ customer_id: "c1", name: "Toko Melati", city: "Bandung", berlaku: 3, menunggu: 1, khusus: 0, terjadwal: 0, terakhir: "2026-12-01T03:00:00+00:00" }], total: 1, page: 1, page_size: 25, has_more: false }
    : url === "/api/customer-prices" ? { items: [], total: 0, with_customer_price: 3 } : [] }));
  await tampil(<CustomerPricelistView entities={PT.map((e) => ({ ...e, status: "active" }))} selectedEntity="ent_ksc" currentUser={{ role: "admin", permissions: { pricelist: ["view", "manage"] } }} />);
  await tunggu(420);
  expect(teks("cpl-pelanggan-c1")).toContain("Toko Melati"); expect(teks("cpl-pelanggan-c1")).toContain("3 barang"); expect(document.body.textContent).not.toContain("Pilih pelanggan dulu");
  await klik("cpl-pelanggan-c1"); await tunggu(420);
  const panggil = mockGet.mock.calls.filter(([u]) => u === "/api/customer-prices"); expect(panggil.length).toBeGreaterThan(0); expect(panggil[0][1].params.customer_id).toBe("c1");
  await klik("cpl-kembali"); expect(q("cpl-pelanggan")).not.toBeNull();
});
