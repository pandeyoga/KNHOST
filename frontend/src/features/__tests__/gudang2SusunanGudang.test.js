// GUDANG-2 (T-40, pemilik 28 Des 2026): Lokasi Rak. Gudang dipilih di bilah atas saja; tiga keadaan kosong terbedakan; satu kedatangan ditaruh sekali jalan;
// pindai rak lalu pindai roll berturut-turut; dua orang yang mengubah susunan tidak saling menimpa.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import LocationPutawayView from "../wms/LocationPutawayView";
import { alamatTingkat, namaTingkat } from "../wms/location/locUtils";
import { geser, pasangDenah, putar, susunDenah, warnaIsi } from "../wms/location/denah";
import { buatRak, keadaanBin, kodeBin, namaBerikut, semuaBin, susun, teksSisa } from "../wms/location/susunan";
import { bagiRata, bagiRoll } from "../wms/location/taruhRoll";

const mockGet = jest.fn(), mockPost = jest.fn(), mockPut = jest.fn();
jest.unmock("../../components/JendelaPortal");
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api", connectNotificationSocket: () => () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), defaults: { headers: { common: {} } } },
}));
let mockLangsung = null;   // kabar "stok berubah": layar memuat ulang diam-diam
jest.mock("../../hooks/useLiveList", () => ({ ...jest.requireActual("../../hooks/useLiveList"), useLive: (_t, fn) => { mockLangsung = fn; } }));
let mockUnduh = null;
jest.mock("../../components/PaginationBar", () => (p) => { mockUnduh = p.exportSpec; return null; });
const mockTanya = jest.fn(() => Promise.resolve(false));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askConfirm: (...a) => mockTanya(...a) }));
jest.mock("../wms/PutawayOrdersPanel", () => () => null);
jest.mock("../wms/PendingCutsPanel", () => () => null);
const mockCetak = jest.fn(() => Promise.resolve(true));
jest.mock("../../utils/rollLabels", () => ({ printRackLabels: (...a) => mockCetak(...a) }));
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const all = (sel) => [...document.body.querySelectorAll(sel)];
const tick = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await tick(); };
const ketik = async (id, v) => {
  await act(async () => { const e = q(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
  await tick(400);
};
const enter = async (id) => { await act(async () => { q(id).dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); }); await tick(20); };
const ORANG = { permissions: { warehouse: ["update"], wms: ["approve"], inventory: ["view"] } };
const zona = (batas = 3) => [{ id: "z1", name: "Zona W", racks: [{ id: "r1", name: "Rak W01", levels: [
  { id: "l1", name: "Tingkat 1", bins: [{ id: "b1", code: "W01-L1-01", capacity_rolls: batas }, { id: "b2", code: "W01-L1-02", capacity_rolls: null }] }] }] }];
const roll = (i, isi = {}) => ({ id: `r${i}`, roll_no: `RL-${i}`, product_name: "Ceruty", sku: "CRT", lot: "L1", length_remaining: 40, unit: "yard", status: "available", bin_id: null, owner_entity_id: "ent_ksc", ...isi });
let data; let root; let host;
const lokasi = () => ({ warehouse: { name: "Gudang Woven" }, zones: data.zones, rev: data.rev, bins: data.zones.flatMap((z) => z.racks.flatMap((r) => r.levels.flatMap((l) => l.bins.map((b) => ({ bin_id: b.id, code: b.code, path: `${z.name}, ${r.name}, ${l.name}`, capacity_rolls: b.capacity_rolls, roll_count: data.isi[b.id] || 0, occupied_by_unit: {} }))))),
  bin_count: 2, bins_without_capacity: 1, binned_rolls: Object.values(data.isi).reduce((a, b) => a + b, 0), total_rolls: data.total, tanda: data.tanda || [], unassigned: { rolls: data.rolls.filter((r) => !r.bin_id).length, by_unit: {} }, orphan: { rolls: data.yatim || 0 } });
beforeEach(() => {
  data = { zones: zona(), rev: 4, isi: { b1: 2 }, total: 5, rolls: [roll(1), roll(2), roll(3)], datang: [{ kunci: "grn_1", nomor: "KSC/GRN-00012", jenis: "Penerimaan", po: "KSC/PO-00009", roll: 2, tanggal: "2026-12-28T02:00:00Z" }] };
  mockGet.mockReset(); mockPost.mockReset(); mockPut.mockReset(); mockCetak.mockClear(); mockTanya.mockReset(); mockTanya.mockResolvedValue(false); mockUnduh = null;
  mockPost.mockResolvedValue({ data: {} }); mockPut.mockResolvedValue({ data: {} });
  mockGet.mockImplementation(async (url, { params = {} } = {}) => {
    if (url === "/api/warehouses/isi-rak") return { data: { items: [
      { id: "wh1", nama: "Gudang Woven", kota: "Bandung", rak_terisi: 1, rak_total: 2, roll_total: 5, roll_belum_dirak: 3, roll_tak_terdaftar: 0 },
      { id: "wh2", nama: "Gudang Baru", kota: "Jakarta", rak_terisi: 0, rak_total: 0, roll_total: 0, roll_belum_dirak: 0, roll_tak_terdaftar: 0 }] } };
    if (url.endsWith("/locations")) return { data: lokasi() };
    if (url.endsWith("/orphans")) return { data: { rolls: [roll(9, { bin_id: "b_lama" })] } };
    if (url === "/api/inventory/putaway/arrivals") return { data: { items: data.datang } };
    if (url === "/api/inventory/putaway/suggest") return { data: { suggestions: [{ bin_id: "b2", bin_code: "W01-L1-02", reason: "Masih kosong" }], valid_count: 1 } };
    if (url === "/api/inventory/putaway/evaluate") return { data: { path: "Zona W", blocks: [], capacity: {} } };
    if (url === "/api/inventory/rolls") {
      const t = String(params.q || "").replace(/"/g, "").toLowerCase();
      const cocok = data.rolls.filter((r) => (params.bin_id === undefined || (r.bin_id || "") === params.bin_id) && (!params.asal || r.asal === params.asal) && (!t || r.roll_no.toLowerCase().includes(t)));
      return { data: { items: cocok, total: cocok.length, page: 1, page_size: params.page_size || 25 } };
    }
    return { data: { items: [], groups: [], total: 0 } };
  });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; });
const buka = async ({ gudangIds = ["wh1"], orang = ORANG, pilih = jest.fn() } = {}) => {
  await act(async () => { root.render(<EntityScopeProvider selectedEntity="all" entities={[{ id: "ent_ksc", short_name: "KSC" }]} menuGudang gudangIds={gudangIds} pilihGudang={pilih}><LocationPutawayView currentUser={orang} selectedEntity="all" /></EntityScopeProvider>); });
  await tick(); await tick();
  return pilih;
};

describe("gudang hanya dipilih di bilah atas", () => {
  test("beberapa gudang: daftar gudang dengan isi raknya; menekannya mengganti pilihan di bilah atas", async () => {
    const pilih = await buka({ gudangIds: null });
    expect(q("lp-warehouse")).toBeNull();
    expect(q("lp-tab")).toBeNull();
    expect(q("lp-gudang-wh1").textContent).toMatch(/Gudang Woven.*3 roll.*1 dari 2.*5 roll/);
    expect(q("lp-gudang-wh2").textContent).toMatch(/Rak belum dibuat/);
    await klik("lp-gudang-wh1");
    expect(pilih).toHaveBeenCalledWith("wh:wh1");
  });
  test("satu gudang di bilah atas: langsung terbuka, tanpa pemilih gudang kedua", async () => {
    await buka();
    expect(q("lp-susunan")).not.toBeNull();
    expect(q("lp-warehouse")).toBeNull();
    expect(q("lp-pilih-gudang")).toBeNull();
  });
});

describe("tiga keadaan kosong yang berbeda", () => {
  test("gudang tanpa roll sama sekali tidak disebut semua sudah ditempatkan", async () => {
    data = { ...data, isi: {}, total: 0, rolls: [], datang: [] };
    await buka(); await klik("lp-pilih-belum");
    expect(q("lp-susunan").textContent).toMatch(/Gudang ini belum berisi roll/);
    expect(document.body.textContent).not.toMatch(/sudah punya rak|sudah ditempatkan/);
  });
  test("semua roll sudah di rak", async () => {
    data = { ...data, total: 2, rolls: [], datang: [] };
    await buka(); await klik("lp-pilih-belum");
    expect(q("lp-susunan").textContent).toMatch(/Semua roll di gudang ini sudah punya rak\..*2 roll sudah tercatat letaknya/);
  });
  test("rak belum dibuat: ada tombol membuatnya, dan rollnya tetap terlihat", async () => {
    data = { ...data, zones: [], isi: {}, total: 3 };
    await buka();
    expect(q("lp-susunan-kosong").textContent).toMatch(/Rak di gudang ini belum dibuat.*3 roll di gudang ini belum bisa dicatat letaknya.*Buat rak/);
    expect(q("lp-isi-r1")).not.toBeNull();
    await act(async () => { q("lp-susunan-kosong").querySelector("button").click(); });
    expect(q("lp-tambah")).not.toBeNull();
  });
  test("petugas yang tidak boleh mengubah susunan diarahkan, tanpa tombol", async () => {
    data = { ...data, zones: [], isi: {}, total: 0, rolls: [] };
    await buka({ orang: { permissions: { warehouse: ["update"] } } });
    expect(q("lp-susunan-kosong").textContent).toMatch(/Minta Admin Gudang/);
    expect(q("lp-susunan-kosong").querySelector("button")).toBeNull();
  });
});

describe("menaruh beberapa roll sekali jalan", () => {
  test("satu kedatangan dipilih, semua rollnya ditaruh ke satu rak; tiap kiriman menyebut rak yang dilihat", async () => {
    data.rolls[0].asal = "grn_1"; data.rolls[1].asal = "grn_1";
    await buka(); await klik("lp-pilih-belum");
    expect(q("lp-datang-grn_1").textContent).toMatch(/KSC\/GRN-00012.*PO-00009.*2 roll/);
    await klik("lp-datang-grn_1"); await tick(50);   // menekan kedatangannya = memilih semua rollnya
    expect(q("lp-isi-r3")).toBeNull();
    expect(q("lp-isi-pindah").textContent).toBe("Taruh 2 roll di rak");
    await klik("lp-isi-pindah"); await tick(20);
    await klik("lp-suggestion-W01-L1-02"); await tick(20);
    await klik("lp-assign"); await tick(20);
    expect(mockPost.mock.calls.map(([u, d]) => [u, d])).toEqual([
      ["/api/inventory/putaway", { roll_id: "r1", bin_id: "b2", seen_bin_id: "" }], ["/api/inventory/putaway", { roll_id: "r2", bin_id: "b2", seen_bin_id: "" }]]);
    expect(q("lp-put")).toBeNull();
  });
  test("sebagian gagal: yang belum ditaruh tetap di jendela dengan sebabnya, yang sudah tidak dikirim dua kali", async () => {
    mockPost.mockImplementation(async (_u, d) => { if (d.roll_id === "r2") throw Object.assign(new Error("x"), { response: { status: 409, data: { detail: "RL-2 sedang dalam perpindahan TRF-1." } } }); return { data: {} }; });
    await buka(); await klik("lp-pilih-belum");
    await klik("lp-isi-semua"); await klik("lp-isi-pindah"); await tick(20);
    await klik("lp-suggestion-W01-L1-02"); await tick(20); await klik("lp-assign"); await tick(20);
    expect(q("lp-put").textContent).toMatch(/2 roll sudah ditaruh, 1 belum\. RL-2 sedang dalam perpindahan TRF-1/);
    mockPost.mockClear(); mockPost.mockResolvedValue({ data: {} });
    await klik("lp-assign"); await tick(20);
    expect(mockPost.mock.calls.map(([, d]) => d.roll_id)).toEqual(["r2"]);
  });
  test("pindai kode rak lalu pindai roll berturut-turut, ditaruh sekali simpan", async () => {
    await buka();
    await ketik("lp-cari", "w01-l1-01"); await enter("lp-cari");
    expect(q("lp-bin").textContent).toMatch(/Kotak W01-L1-01/);
    await klik("lp-taruh-bin"); await tick(20);
    for (const no of ["RL-3", "RL-1"]) { await ketik("lp-taruh-cari", no); await enter("lp-taruh-cari"); }
    expect(q("lp-taruh-terpilih").textContent).toMatch(/2 roll dipilih: RL-3, RL-1/);
    await klik("lp-taruh-simpan"); await tick(20);
    expect(mockPost.mock.calls.map(([, d]) => [d.roll_id, d.bin_id])).toEqual([["r3", "b1"], ["r1", "b1"]]);
  });
  test("roll yang sedang dipindah gudang tidak bisa dicentang", async () => {
    data.rolls[0].active_movement = { id: "trn_1", number: "TRF-0007" };
    await buka(); await klik("lp-pilih-belum");
    expect(q("lp-isi-pilih-r1").disabled).toBe(true);
    expect(q("lp-isi-r1").textContent).toMatch(/Sedang dalam perpindahan TRF-0007/);
  });
});

test("roll dengan alamat yang sudah tidak ada muncul di atas denah dan bisa dibetulkan dari sana", async () => {
  data.yatim = 1;
  await buka();
  expect(q("lp-pilih-yatim").textContent).toMatch(/Alamat tak terdaftar.*1 roll/);
  await klik("lp-pilih-yatim"); await tick(20);
  expect(q("lp-orphan-r9").textContent).toMatch(/b_lama/);
});

test("label dicetak untuk satu kotak, satu rak, dan satu baris", async () => {
  await buka();
  await klik("lp-zona-z1"); await klik("lp-cetak-zona");
  await klik("lp-rak-r1"); await klik("lp-cetak-lemari");
  await klik("lp-kotak-b2"); await klik("lp-cetak-bin");
  expect(mockCetak.mock.calls.map(([b]) => b.map((x) => x.kode))).toEqual([["W01-L1-01", "W01-L1-02"], ["W01-L1-01", "W01-L1-02"], ["W01-L1-02"]]);
});

describe("mengubah susunan", () => {
  const berubah = () => Object.assign(new Error("x"), { response: { status: 409, data: { detail: { code: "SUSUNAN_BERUBAH", message: "Baru diubah." } } } });
  test("orang lain baru menambah baris: rak baru dipasang di susunan terbaru, barisnya tidak hilang", async () => {
    await buka();
    mockPut.mockImplementationOnce(async () => {
      data = { ...data, rev: 5, zones: [...data.zones, { id: "z9", name: "Zona Baru Rekan", racks: [] }] };
      throw berubah();
    });
    await klik("lp-tambah-lemari"); await tick(20);
    await klik("lp-tambah-submit"); await tick(50);
    expect(mockPut).toHaveBeenCalledTimes(2);
    const [, kirim] = mockPut.mock.calls[1];
    expect(kirim.rev).toBe(5);
    expect(kirim.zones.map((z) => z.id)).toEqual(["z1", "z9"]);
    expect(kirim.zones[0].racks.map((r) => r.name)).toEqual(["Rak W01", "Rak W02"]);
    expect(q("lp-tambah")).toBeNull();
  });
  const orangLain = (zones, isi = {}) => { data = { ...data, rev: data.rev + 1, zones, ...isi }; };
  test("rak yang sama sudah diubah orang lain: tidak ditimpa, juga bila Simpan ditekan lagi", async () => {
    await buka(); await klik("lp-rak-r1"); await klik("lp-ubah-lemari"); await tick(20);
    mockPut.mockImplementation(async (_u, d) => { if (d.rev !== data.rev) throw berubah(); return { data: {} }; });
    orangLain(zona(9));
    await ketik("lp-lemari-nama", "Rak W01 baru");
    for (let n = 0; n < 3; n += 1) {
      await klik("lp-lemari-simpan"); await tick(50);
      expect(q("lp-lemari").textContent).toMatch(/diubah orang lain sejak jendela ini dibuka/);
    }
    expect(mockPut.mock.calls.every(([, d]) => d.rev === 4)).toBe(true);   // tidak pernah dikirim ulang dengan nomor yang baru
    // jendelanya dibuka ulang: berangkat dari susunan terbaru, dan batas isi orang lain ikut utuh
    await act(async () => { q("lp-lemari").querySelector('[aria-label^="Tutup"]').click(); }); await tick(20);
    if (q("lp-lemari")) { mockTanya.mockResolvedValueOnce(true); await act(async () => { q("lp-lemari").querySelector('[aria-label^="Tutup"]').click(); }); await tick(20); }
    await klik("lp-ubah-lemari"); await ketik("lp-lemari-nama", "Rak W01 baru"); await klik("lp-lemari-simpan"); await tick(50);
    const [, akhir] = mockPut.mock.calls[mockPut.mock.calls.length - 1];
    expect(akhir.rev).toBe(5); expect(akhir.zones[0].racks[0]).toMatchObject({ name: "Rak W01 baru" }); expect(akhir.zones[0].racks[0].levels[0].bins[0].capacity_rolls).toBe(9);
  });
  test("layar memuat ulang diam-diam selagi jendelanya terbuka: Simpan pertama pun tidak menimpa", async () => {
    await buka(); await klik("lp-rak-r1"); await klik("lp-ubah-lemari"); await tick(20);
    orangLain(zona(9)); await act(async () => { await mockLangsung(); }); await tick(20);
    await ketik("lp-lemari-nama", "Rak W01 baru"); await klik("lp-lemari-simpan"); await klik("lp-lemari-simpan"); await tick(50);
    expect(mockPut).not.toHaveBeenCalled();
    expect(q("lp-lemari").textContent).toMatch(/diubah orang lain sejak jendela ini dibuka/);
  });
  test("baris: rak baru orang lain di baris itu bukan alasan menolak ganti nama, tetapi menahan penghapusan", async () => {
    data.isi = {}; data.rolls = []; data.total = 0;
    await buka(); await klik("lp-zona-z1"); await klik("lp-ubah-zona"); await tick(20);
    const z = zona(); z[0].racks.push({ id: "r2", name: "Rak W02", levels: [] });
    orangLain(z); await act(async () => { await mockLangsung(); }); await tick(20);
    mockTanya.mockResolvedValueOnce(true); await klik("lp-zona-hapus"); await tick(30);
    expect(mockPut).not.toHaveBeenCalled(); expect(q("lp-zona").textContent).toMatch(/diubah orang lain/);
    await ketik("lp-zona-nama", "Baris W"); await klik("lp-zona-simpan"); await tick(30);
    expect(mockPut.mock.calls[0][1].zones[0]).toMatchObject({ name: "Baris W" }); expect(mockPut.mock.calls[0][1].zones[0].racks).toHaveLength(2);
  });
  test("raknya dihapus orang lain selagi diubah: jendelanya tidak hilang tanpa kata", async () => {
    await buka(); await klik("lp-rak-r1"); await klik("lp-ubah-lemari"); await tick(20);
    const z = zona(); z[0].racks = []; orangLain(z); await act(async () => { await mockLangsung(); }); await tick(120);
    expect(q("lp-lemari")).toBeNull(); expect(document.body.textContent).toMatch(/baru saja dihapus orang lain, jadi isiannya tidak tersimpan/);
  });
});

test("batas isi diisi sekaligus untuk satu rak; kotak yang sudah punya batas tidak tertimpa kecuali diminta", async () => {
  await buka(); await klik("lp-rak-r1");
  await klik("lp-isi-batas-rak"); await tick(20);
  expect(q("lp-batas-ringkas").textContent).toMatch(/Berlaku untuk 1 kotak/);
  await ketik("lp-batas-nilai", "30"); await klik("lp-batas-submit"); await tick(30);
  expect(mockPut.mock.calls[0][1].zones[0].racks[0].levels[0].bins.map((b) => b.capacity_rolls)).toEqual([3, 30]);
  await klik("lp-isi-batas-rak"); await tick(20);
  await klik("lp-batas-timpa"); await ketik("lp-batas-nilai", "25"); await klik("lp-batas-submit"); await tick(30);
  expect(mockPut.mock.calls[1][1].zones[0].racks[0].levels[0].bins.map((b) => b.capacity_rolls)).toEqual([25, 25]);
});

describe("hitungan susunan", () => {
  test("keadaan dan sisa kotak; tanpa batas tidak ada angka yang dikarang; batas yang terlampaui disebut lebih", () => {
    expect([[0, 3], [2, 3], [3, 3], [5, 3], [7, null]].map(([r, b]) => [keadaanBin({ roll: r, batas: b }), teksSisa({ roll: r, batas: b })])).toEqual(
      [["kosong", "sisa 3"], ["terisi", "sisa 1"], ["penuh", "penuh"], ["lebih", "lebih 2"], ["terisi", ""]]);
    const [z] = susun(zona(), { b1: { roll_count: 5 }, b2: { roll_count: 1 } });
    expect(z.jumlah).toMatchObject({ roll: 6, bin: 2, terisi: 2, penuh: 1, sisa: 0, tanpaBatas: 1 });
    expect(semuaBin([z])).toHaveLength(2);
  });
  test("rak baru: alamatnya baris dan nomor (A-01) tanpa tingkat; tingkat dan kotak hanya bila diminta", () => {
    const l = buatRak({ kode: "A-09", banyak: 3, batas: 30 });
    expect(l.map((r) => r.name)).toEqual(["Rak A-09", "Rak A-10", "Rak A-11"]);
    expect(kodeBin(l)).toEqual(["A-09", "A-10", "A-11"]);
    expect(l[0].levels.flatMap((x) => x.bins)[0]).toMatchObject({ code: "A-09", capacity_rolls: 30 });
    expect(buatRak({ kode: "W11", contoh: "Rack W10" })[0].name).toBe("Rack W11");
    expect(kodeBin(buatRak({ kode: "B-01", tingkat: 2, kotak: 2 }))).toEqual(["B-01-L1-01", "B-01-L1-02", "B-01-L2-01", "B-01-L2-02"]);
    expect([namaBerikut("Zona"), namaBerikut("A9"), namaBerikut("K-09B")]).toEqual(["Zona 2", "A10", "K-10B"]);
  });
  test("banyak roll dibagi ke beberapa rak: rata sebatas tempatnya, yang diketik sendiri tidak diubah, urutannya nomor roll", () => {
    const tempat = { a: null, b: null, c: 8 }, bagi = (n, t) => bagiRata(n, t, (b) => tempat[b]).map((x) => x.n);
    expect([bagi(20, [{ bin: "a" }]), bagi(20, [{ bin: "a" }, { bin: "b" }]), bagi(20, [{ bin: "c" }]), bagi(20, [{ bin: "c" }, { bin: "a" }]), bagi(20, [{ bin: "a", n: 3, tetap: true }, { bin: "b" }])]).toEqual([[20], [10, 10], [8], [8, 12], [3, 17]]);
    expect(bagiRoll([1, 2, 3], [{ bin: "a", n: 2 }, { bin: "b", n: 9 }]).map((x) => x.rolls)).toEqual([[1, 2], [3]]);
  });
  test("warna isi: tanpa batas tidak pernah penuh", () => {
    expect([[0, 30], [14, 30], [15, 30], [29, 30], [30, 30], [31, 30], [900, 0]].map(([r, b]) => warnaIsi({ roll: r, batas: b }))).toEqual(["kosong", "sedikit", "banyak", "banyak", "penuh", "lebih", "tanpa"]);
  });
});

test("tingkat yang tersimpan \"Level 4\" dibaca Tingkat 4, juga di alamat; nama lain apa adanya", () => {
  expect(["Level 4", "level 12", "Tingkat 2", "Level atas", ""].map(namaTingkat)).toEqual(["Tingkat 4", "Tingkat 12", "Tingkat 2", "Level atas", ""]);
  expect(alamatTingkat("Zona W · Woven/Printing/Rak W01/Level 4/W01-L4-01")).toBe("Zona W · Woven/Printing/Rak W01/Tingkat 4/W01-L4-01");
});

describe("denah", () => {
  const baris = (id, n, pos) => ({ id, nama: `Baris ${id}`, lemari: Array.from({ length: n }, (_, i) => ({ id: `${id}${i + 1}`, nama: `Rak ${id}-${i + 1}`, node: { pos: pos?.(i) } })) });
  const letak = (d) => Object.fromEntries(d.rak.map((o) => [o.id, [o.x, o.y]]));
  test("otomatis menurut nomor (10 sesudah 9), tiap baris di bawah baris sebelumnya, dan turun baris bila tidak muat", () => {
    const A = baris("A", 10); A.lemari.reverse();
    const d = susunDenah([A, baris("B", 2)], { kolom: 6 });
    expect(letak(d)).toMatchObject({ A1: [0, 1], A6: [5, 1], A7: [0, 3], A10: [3, 3], B1: [0, 6], B2: [1, 6] });
  });
  test("yang sudah digeser tetap di tempatnya; rak baru menyusul di ujung barisnya; letak yang bertabrakan kembali otomatis", () => {
    const A = baris("A", 3, (i) => ({ x: 4, y: 1 + i * 2 })); A.lemari.push({ id: "A4", nama: "Rak A-4", node: {} });
    const d = susunDenah([A, baris("B", 2, () => ({ x: 0, y: 9 }))]);
    expect(letak(d)).toMatchObject({ A1: [4, 1], A3: [4, 5], A4: [5, 5], B1: [0, 9], B2: [1, 9] });
  });
  test("menggeser: pindah, bertukar tempat, ditolak bila terisi atau keluar denah; satu baris bergeser bersama dan bisa diputar", () => {
    const rak = susunDenah([baris("A", 3), baris("B", 2)]).rak;
    expect(geser(rak, ["A3"], 4, 0)).toEqual({ A3: { x: 6, y: 1 } });
    expect(geser(rak, ["A1"], 1, 0)).toEqual({ A1: { x: 1, y: 1 }, A2: { x: 0, y: 1 } });
    expect(geser(rak, ["A1", "A2", "A3"], 0, 3)).toBeNull();
    expect(geser(rak, ["A1"], -1, 0)).toBeNull();
    expect(putar(rak, ["B1", "B2"])).toEqual({ B1: { x: 0, y: 4 }, B2: { x: 0, y: 6 } });
  });
  test("Admin Gudang menggeser rak dengan tombol panah lalu menyimpan; petugas tidak ditawari", async () => {
    data.zones = [{ id: "z1", name: "Baris A", racks: ["A-01", "A-02"].map((k, i) => ({ id: `r${i + 1}`, name: `Rak ${k}`, levels: [{ id: `l${i}`, name: "Tingkat 1", bins: [{ id: `b${i + 1}`, code: k, capacity_rolls: 4 }] }] })) }];
    await buka(); await klik("lp-atur");
    await act(async () => { q("lp-rak-r2").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); });
    await klik("lp-atur-simpan"); await tick(30);
    expect(mockPut.mock.calls[0][1].zones[0].racks.map((r) => r.pos)).toEqual([{ x: 0, y: 1 }, { x: 1, y: 2 }]);
    expect(mockPut.mock.calls[0][1]).not.toHaveProperty("tanda");   // tidak menyentuh tanda = tidak dikirim
    expect(q("lp-atur-bilah")).toBeNull();
    await act(async () => { root.unmount(); }); root = createRoot(host);
    await buka({ orang: { permissions: { warehouse: ["update"] } } });
    expect(q("lp-atur")).toBeNull();
  });
  test("rak tanpa tingkat langsung menampilkan rollnya; persen hanya bila batasnya ada", async () => {
    data.zones = [{ id: "z1", name: "Baris A", racks: [["A-01", 4], ["A-02", null]].map(([k, cap], i) => ({ id: `r${i + 1}`, name: `Rak ${k}`, levels: [{ id: `l${i}`, name: "Tingkat 1", bins: [{ id: `b${i + 1}`, code: k, capacity_rolls: cap }] }] })) }];
    data.isi = { b1: 3, b2: 900 }; data.rolls.push(roll(7, { bin_id: "b1" }));
    await buka();
    expect(q("lp-rak-r1").textContent).toBe("A-0175%"); expect(q("lp-rak-r1").dataset.isi).toBe("banyak");
    expect(q("lp-rak-r2").textContent).toBe("A-02900"); expect(q("lp-rak-r2").dataset.isi).toBe("tanpa");
    await klik("lp-rak-r1"); await tick(20);
    expect(q("lp-gambar-lemari")).toBeNull();
    expect(q("lp-isi-r7")).not.toBeNull();
    expect(q("lp-kepala")).not.toBeNull(); expect(document.body.textContent).toMatch(/Rak A-01.*3 dari 4 roll · sisa 1 tempat/); expect(document.body.textContent).not.toMatch(/Tingkat|kotak/);
  });
});

test("satu kedatangan dibagi ke dua rak; tiap rak menyebut roll mana yang masuk ke sana", async () => {
  data.rolls = [roll(10), roll(9), roll(8), roll(11)].map((r) => ({ ...r, asal: "grn_1" })); data.datang[0].roll = 4;
  await buka(); await klik("lp-pilih-belum"); await klik("lp-datang-grn_1"); await tick(50);
  await klik("lp-isi-pindah"); await tick(20);
  await klik("lp-suggestion-W01-L1-02"); await tick(20);
  await klik("lp-bin-select"); await act(async () => { all('[role="option"]').find((o) => /W01-L1-01/.test(o.textContent)).click(); }); await tick(20);
  expect(q("lp-bagi-b2").textContent).toMatch(/RL-8 sampai RL-10/);   // rak pertama: tanpa batas
  expect(q("lp-bagi-b1").textContent).toMatch(/RL-11.*sisa 1 tempat/);  // tempatnya tinggal satu
  await klik("lp-assign"); await tick(30);
  expect(mockPost.mock.calls.map(([, d]) => [d.roll_id, d.bin_id])).toEqual([["r8", "b2"], ["r9", "b2"], ["r10", "b2"], ["r11", "b1"]]);
  expect(q("lp-put")).toBeNull();
});

describe("dua Admin mengatur denah bersamaan", () => {
  const rak = (id, pos) => ({ id, name: `Rak ${id}`, ...(pos ? { pos } : {}) });
  const p = (x, y) => ({ x, y });
  const terbaru = (...racks) => [{ id: "z", racks }];
  test("yang belakangan hanya memasang yang digesernya sendiri; rak yang digeser keduanya tetap di letak yang lebih dulu", () => {
    const awal = { simpanan: { a: p(0, 1), b: p(1, 1), c: p(2, 1), d: null }, tampil: { a: p(0, 1), b: p(1, 1), c: p(2, 1), d: p(3, 1) }, tanda: [{ id: "t1", nama: "Pintu", ...p(0, 9) }, { id: "t2", nama: "Meja", ...p(5, 9) }] };
    const z = terbaru(rak("a", p(8, 1)), rak("b", p(9, 5)), rak("c", p(2, 1)), rak("d"), rak("baru", p(0, 20)));   // orang pertama menggeser a dan b, dan menambah rak
    const h = pasangDenah(z, [{ id: "t1", nama: "Pintu", ...p(0, 9) }, { id: "t2", nama: "Meja", ...p(7, 9) }, { id: "t3", nama: "Truk", ...p(9, 9) }], awal,
      { pos: { ...awal.tampil, b: p(1, 7), c: p(2, 7) }, tanda: [{ id: "t1", nama: "Pintu", ...p(0, 12) }, { id: "t4", nama: "Baru", ...p(3, 3) }] });
    expect(z[0].racks.map((r) => r.pos)).toEqual([p(8, 1), p(9, 5), p(2, 7), p(3, 1), p(0, 20)]);
    expect(h.dilewati).toEqual(["Rak b"]);
    expect(h.tanda.map((t) => [t.id, t.x, t.y])).toEqual([["t1", 0, 12], ["t3", 9, 9], ["t4", 3, 3]]);   // t2 dihapus sendiri, t3 milik orang lain tetap
    // orang pertama baru saja menyimpan denah yang belum pernah diatur: rak d dibekukan di tempatnya, dan geseran saya untuk d tetap terpasang
    const beku = terbaru(rak("d", p(3, 1)));
    expect(pasangDenah(beku, [], awal, { pos: { ...awal.tampil, d: p(3, 5) }, tanda: awal.tanda }).dilewati).toEqual([]); expect(beku[0].racks[0].pos).toEqual(p(3, 5));
    expect(pasangDenah(terbaru(rak("a")), [], awal, { pos: awal.tampil, tanda: awal.tanda }).tanda).toBeNull();
  });
  test("ditolak karena nomornya lama: dikirim ulang dengan letak dan tanda orang pertama utuh", async () => {
    const z = (a, b) => [{ id: "z1", name: "Baris A", racks: [["r1", "A-01", a], ["r2", "A-02", b]].map(([id, k, pos], i) => ({ id, name: `Rak ${k}`, ...(pos ? { pos } : {}), levels: [{ id: `l${i}`, name: "Tingkat 1", bins: [{ id: `b${i + 1}`, code: k }] }] })) }];
    data.zones = z(p(0, 1), p(1, 1)); await buka(); await klik("lp-atur");
    mockPut.mockImplementation(async (_u, d) => { if (d.rev !== data.rev) throw Object.assign(new Error("x"), { response: { status: 409, data: { detail: { code: "SUSUNAN_BERUBAH" } } } }); return { data: {} }; });
    data = { ...data, rev: 5, zones: z(p(6, 6), p(1, 1)), tanda: [{ id: "t9", nama: "Pintu", x: 4, y: 9 }] };
    await act(async () => { q("lp-rak-r2").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); });
    await klik("lp-atur-simpan"); await tick(50);
    const [, akhir] = mockPut.mock.calls[1];
    expect(akhir.zones[0].racks.map((r) => r.pos)).toEqual([p(6, 6), p(1, 2)]); expect(akhir).not.toHaveProperty("tanda");
  });
});

describe("menaruh banyak roll: hasilnya selalu sampai", () => {
  const siapkan = async (gagal) => {
    mockPost.mockImplementation(async (_u, d) => { const g = gagal(d); if (g) throw Object.assign(new Error("x"), { response: { status: 409, data: { detail: g } } }); return { data: {} }; });
    await buka(); await klik("lp-pilih-belum"); await klik("lp-isi-semua"); await klik("lp-isi-pindah"); await tick(20);
    await klik("lp-suggestion-W01-L1-02"); await tick(20);
  };
  const esc = () => act(async () => { document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });
  test("Esc, tombol tutup, dan klik latar selama menaruh tidak menutup jendela; yang gagal disebut dan tinggal itu yang ditawarkan", async () => {
    let lepas; const tunggu = new Promise((r) => { lepas = r; });
    await siapkan((d) => (d.roll_id === "r2" ? { message: "RL-2 sudah dikirim." } : null));
    const asli = mockPost.getMockImplementation(); mockPost.mockImplementation(async (...a) => { await tunggu; return asli(...a); });
    await act(async () => { q("lp-assign").click(); });
    await esc(); expect(q("lp-put-close").disabled).toBe(true);
    await act(async () => { const l = q("lp-put-overlay"); l.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true })); l.click(); });
    expect(q("lp-put")).not.toBeNull(); expect(mockTanya).not.toHaveBeenCalled();
    await act(async () => { lepas(); }); await tick(40);
    expect(q("lp-put").textContent).toMatch(/2 roll sudah ditaruh, 1 belum\. RL-2 sudah dikirim\./);
    expect(q("lp-put").textContent).toMatch(/Taruh RL-2 di rak/);
  });
  test("pilihannya sudah dibuat: menutup bertanya dulu", async () => {
    await siapkan(() => null);
    mockTanya.mockClear(); await esc(); await tick(20);
    expect(mockTanya).toHaveBeenCalledTimes(1); expect(q("lp-put")).not.toBeNull();
  });
  test("layarnya hilang selama menaruh: yang belum ditaruh tetap diberitahukan", async () => {
    let lepas; const tunggu = new Promise((r) => { lepas = r; });
    await siapkan((d) => (d.roll_id === "r3" ? { message: "RL-3 sudah dikirim." } : null));
    const asli = mockPost.getMockImplementation(); mockPost.mockImplementation(async (...a) => { await tunggu; return asli(...a); });
    await act(async () => { q("lp-assign").click(); }); mockTanya.mockClear();
    await act(async () => { root.render(<div />); }); await act(async () => { lepas(); }); await tick(40);
    expect(mockTanya.mock.calls[0][0]).toMatchObject({ title: "1 roll belum ditaruh", message: expect.stringMatching(/2 roll sudah tercatat.*RL-3/) });
  });
  test("roll yang tercatat di rak lain: tombol Tetap taruh ada untuk banyak roll, dan mengirim rak yang sekarang", async () => {
    let sudah = false;
    await siapkan((d) => (d.roll_id !== "r1" && !sudah ? { code: "RAK_BERUBAH", bin_id: "b9", message: "RL sekarang tercatat di rak C-09. Tekan Tetap taruh." } : null));
    await klik("lp-assign"); await tick(40);
    sudah = true; mockPost.mockClear();
    expect(q("lp-tetap-taruh").textContent).toMatch(/Tetap taruh 2 roll/);
    await klik("lp-tetap-taruh"); await tick(40);
    expect(mockPost.mock.calls.map(([, d]) => [d.roll_id, d.bin_id, d.seen_bin_id])).toEqual([["r2", "b2", "b9"], ["r3", "b2", "b9"]]);
    expect(q("lp-put")).toBeNull();
  });
});

test("unduhan Belum punya rak membawa kata cari dan kedatangan yang dipilih; kolom Grade ada", async () => {
  data.rolls = data.rolls.map((r) => ({ ...r, asal: "grn_1", grade: "B" }));
  await buka(); await klik("lp-pilih-belum");
  expect(mockUnduh).toMatchObject({ dataset: "inventory_rolls", screenFilter: "roll_di_gudang", filters: [["warehouse_id", "eq", "wh1"], ["bin_id", "empty"]] });
  expect(q("lp-isi-tabel").textContent).toMatch(/Grade/); expect(q("lp-isi-r1").textContent).toMatch(/B/);
  await klik("lp-datang-grn_1"); await tick(30); await ketik("lp-isi-cari", "RL-2");
  expect(mockUnduh).toMatchObject({ screenFilter: "roll_di_gudang:grn_1", search: "RL-2" });
});

test("petugas tanpa izin susunan tetap bisa membaca aturan isi raknya", async () => {
  const z = zona(); z[0].racks[0].rules = { single_lot: true, categories: ["Kain"] }; data.zones = z;
  await buka({ orang: { permissions: { warehouse: ["update"] } } }); await klik("lp-rak-r1");
  expect(q("lp-ubah-lemari")).toBeNull();
  expect(q("lp-aturan-rak-rules-toggle").textContent).toMatch(/Kategori: Kain.*1 lot per rak/);
});

test("denah lebih lebar dari layarnya: ada petunjuk dan tombol menggesernya", async () => {
  const w = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"), s = Object.getOwnPropertyDescriptor(Element.prototype, "scrollWidth");
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get() { return 300; } });
  Object.defineProperty(Element.prototype, "scrollWidth", { configurable: true, get() { return 560; } });
  try { await buka(); expect(q("lp-denah-geser").textContent).toMatch(/Masih ada rak di sebelah kanan/); }
  finally { if (w) Object.defineProperty(HTMLElement.prototype, "clientWidth", w); else delete HTMLElement.prototype.clientWidth; if (s) Object.defineProperty(Element.prototype, "scrollWidth", s); }
});

test("kode rak: spasi dirapikan, dan kode kembar yang hanya beda spasi ditolak sebelum dikirim", async () => {
  const z = zona(); z[0].racks[0].levels[0].bins = [{ id: "b1", code: "A - 02", capacity_rolls: null }]; z[0].racks[0].name = "Rak A-01"; data.zones = z;
  await buka(); await klik("lp-tambah-lemari"); await tick(20);
  await ketik("lp-tambah-kode", "A-02");
  expect(q("lp-tambah-ringkas").textContent).toMatch(/A-02 sudah dipakai/); expect(q("lp-tambah-submit").disabled).toBe(true);
  await act(async () => { q("lp-tambah").querySelector('[aria-label^="Tutup"]').click(); }); await tick(20); mockTanya.mockResolvedValue(true);
});
