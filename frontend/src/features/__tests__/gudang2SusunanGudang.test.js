// GUDANG-2 (T-40, pemilik 28 Des 2026): Lokasi Rak. Gudang dipilih di bilah atas saja; tiga keadaan kosong terbedakan; satu kedatangan ditaruh sekali jalan;
// pindai kotak lalu pindai roll berturut-turut; dua orang yang mengubah susunan tidak saling menimpa.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import LocationPutawayView from "../wms/LocationPutawayView";
import { alamatTingkat, namaTingkat } from "../wms/location/locUtils";
import { buatLemari, keadaanBin, kodeBin, namaBerikut, semuaBin, susun, teksSisa } from "../wms/location/susunan";

const mockGet = jest.fn(), mockPost = jest.fn(), mockPut = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api", connectNotificationSocket: () => () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../hooks/useLiveList", () => ({ ...jest.requireActual("../../hooks/useLiveList"), useLive: () => {} }));
jest.mock("../wms/PutawayOrdersPanel", () => () => null);
jest.mock("../wms/PendingCutsPanel", () => () => null);
const mockCetak = jest.fn(() => Promise.resolve(true));
jest.mock("../../utils/rollLabels", () => ({ printRackLabels: (...a) => mockCetak(...a) }));
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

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
  bin_count: 2, bins_without_capacity: 1, binned_rolls: Object.values(data.isi).reduce((a, b) => a + b, 0), total_rolls: data.total, unassigned: { rolls: data.rolls.filter((r) => !r.bin_id).length, by_unit: {} }, orphan: { rolls: data.yatim || 0 } });
beforeEach(() => {
  data = { zones: zona(), rev: 4, isi: { b1: 2 }, total: 5, rolls: [roll(1), roll(2), roll(3)], datang: [{ kunci: "grn_1", nomor: "KSC/GRN-00012", jenis: "Penerimaan", roll: 2, tanggal: "2026-12-28T02:00:00Z" }] };
  mockGet.mockReset(); mockPost.mockReset(); mockPut.mockReset(); mockCetak.mockClear();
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
  test("satu kedatangan dipilih, semua rollnya ditaruh ke satu kotak; tiap kiriman menyebut rak yang dilihat", async () => {
    data.rolls[0].asal = "grn_1"; data.rolls[1].asal = "grn_1";
    await buka(); await klik("lp-pilih-belum");
    await klik("lp-isi-kedatangan");
    const pilihan = all('[role="option"]').find((o) => /KSC\/GRN-00012/.test(o.textContent));
    expect(pilihan.textContent).toMatch(/2 roll/);
    await act(async () => { pilihan.click(); }); await tick(50);
    expect(q("lp-isi-r3")).toBeNull();
    await klik("lp-isi-pilih-semua"); await tick(20);
    expect(q("lp-isi-pindah").textContent).toBe("Taruh 2 roll di rak");
    await klik("lp-isi-pindah"); await tick(20);
    await klik("lp-suggestion-r1-W01-L1-02"); await tick(20);
    await klik("lp-assign-r1"); await tick(20);
    expect(mockPost.mock.calls.map(([u, d]) => [u, d])).toEqual([
      ["/api/inventory/putaway", { roll_id: "r1", bin_id: "b2", seen_bin_id: "" }], ["/api/inventory/putaway", { roll_id: "r2", bin_id: "b2", seen_bin_id: "" }]]);
    expect(q("lp-put")).toBeNull();
  });
  test("sebagian gagal: yang belum ditaruh tetap di jendela dengan sebabnya, yang sudah tidak dikirim dua kali", async () => {
    mockPost.mockImplementation(async (_u, d) => { if (d.roll_id === "r2") throw Object.assign(new Error("x"), { response: { status: 409, data: { detail: "RL-2 sedang dalam perpindahan TRF-1." } } }); return { data: {} }; });
    await buka(); await klik("lp-pilih-belum");
    await klik("lp-isi-semua"); await klik("lp-isi-pindah"); await tick(20);
    await klik("lp-suggestion-r1-W01-L1-02"); await tick(20); await klik("lp-assign-r1"); await tick(20);
    expect(q("lp-put").textContent).toMatch(/2 roll sudah ditaruh, 1 belum\. RL-2 sedang dalam perpindahan TRF-1/);
    mockPost.mockClear(); mockPost.mockResolvedValue({ data: {} });
    await klik("lp-assign-r1"); await tick(20);
    expect(mockPost.mock.calls.map(([, d]) => d.roll_id)).toEqual(["r2"]);
  });
  test("pindai kode kotak lalu pindai roll berturut-turut, ditaruh sekali simpan", async () => {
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

test("roll dengan alamat yang sudah tidak ada muncul di daftar zona dan bisa dibetulkan dari sana", async () => {
  data.yatim = 1;
  await buka();
  expect(q("lp-pilih-yatim").textContent).toMatch(/Alamat tak terdaftar.*1 roll/);
  await klik("lp-pilih-yatim"); await tick(20);
  expect(q("lp-orphan-r9").textContent).toMatch(/b_lama/);
});

test("label dicetak untuk satu kotak, satu rak, dan satu zona", async () => {
  await buka();
  await klik("lp-cetak-zona");
  await klik("lp-lemari-r1"); await klik("lp-cetak-lemari");
  await klik("lp-kotak-b2"); await klik("lp-cetak-bin");
  expect(mockCetak.mock.calls.map(([b]) => b.map((x) => x.kode))).toEqual([["W01-L1-01", "W01-L1-02"], ["W01-L1-01", "W01-L1-02"], ["W01-L1-02"]]);
});

describe("mengubah susunan", () => {
  const berubah = () => Object.assign(new Error("x"), { response: { status: 409, data: { detail: { code: "SUSUNAN_BERUBAH", message: "Baru diubah." } } } });
  test("orang lain baru menambah zona: rak baru dipasang di susunan terbaru, zonanya tidak hilang", async () => {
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
  test("rak yang sama sudah diubah orang lain: tidak ditimpa", async () => {
    await buka(); await klik("lp-lemari-r1"); await klik("lp-ubah-lemari"); await tick(20);
    mockPut.mockImplementationOnce(async () => { data = { ...data, rev: 5, zones: zona(9) }; throw berubah(); });
    await ketik("lp-lemari-nama", "Rak W01 baru");
    await klik("lp-lemari-simpan"); await tick(50);
    expect(mockPut).toHaveBeenCalledTimes(1);
    expect(q("lp-lemari").textContent).toMatch(/baru saja diubah orang lain/);
  });
});

test("batas isi diisi sekaligus untuk satu rak; kotak yang sudah punya batas tidak tertimpa kecuali diminta", async () => {
  await buka(); await klik("lp-lemari-r1");
  await klik("lp-isi-batas"); await tick(20);
  expect(q("lp-batas-ringkas").textContent).toMatch(/Berlaku untuk 1 kotak/);
  await ketik("lp-batas-nilai", "30"); await klik("lp-batas-submit"); await tick(30);
  expect(mockPut.mock.calls[0][1].zones[0].racks[0].levels[0].bins.map((b) => b.capacity_rolls)).toEqual([3, 30]);
  await klik("lp-isi-batas"); await tick(20);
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
  test("rak baru: nama dan kodenya berurutan, tidak ada yang kembar", () => {
    const l = buatLemari({ nama: "Rak W09", awalan: "W09", banyak: 2, rak: 2, bin: 2, batas: 10 });
    expect(l.map((r) => r.name)).toEqual(["Rak W09", "Rak W10"]);
    expect(l[0].levels.map((x) => x.name)).toEqual(["Tingkat 1", "Tingkat 2"]);
    expect(kodeBin(l)).toEqual(["W09-L1-01", "W09-L1-02", "W09-L2-01", "W09-L2-02", "W10-L1-01", "W10-L1-02", "W10-L2-01", "W10-L2-02"]);
    expect([namaBerikut("Zona"), namaBerikut("A9"), namaBerikut("K-09B")]).toEqual(["Zona 2", "A10", "K-10B"]);
  });
});

test("tingkat yang tersimpan \"Level 4\" dibaca Tingkat 4, juga di alamat; nama lain apa adanya", () => {
  expect(["Level 4", "level 12", "Tingkat 2", "Level atas", ""].map(namaTingkat)).toEqual(["Tingkat 4", "Tingkat 12", "Tingkat 2", "Level atas", ""]);
  expect(alamatTingkat("Zona W · Woven/Printing/Rak W01/Level 4/W01-L4-01")).toBe("Zona W · Woven/Printing/Rak W01/Tingkat 4/W01-L4-01");
});
