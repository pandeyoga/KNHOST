// GUDANG-1 (U08) — Buku Besar › Harga Pokok Stok: harga yang diketik diingat waktu pindah halaman, disimpan sekaligus, dan yang
// hanya boleh melihat tidak mendapat isian. Kalimat sebelum menyimpan menyebut jurnalnya dan bagian yang sudah keluar.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockCostView from "../hargapokok/StockCostView";
import TanyaSimpan from "../hargapokok/TanyaSimpan";
import { hasilBatal } from "../hargapokok/RiwayatIsian";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askReason: jest.fn(), askChoice: jest.fn() }));
jest.mock("../../../components/ExportMenu", () => ({ __esModule: true, default: () => null, unduhTabel: () => {}, blobErrorText: () => "" }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PTS = [{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }];
const barang = (i, lain = {}) => ({ id: `k${i}`, product_ids: [`p${i}`], satuan: "yard", nama: `Kain ${i}`, warna: "HITAM", roll: 10, panjang: 500, keluar: 0,
  asal: ["stok awal"], usulan: { harga: 12000, asal: "PO PO/7", tanggal: "2026-12-01" }, ...lain });
const HAL = { 1: [barang(1), barang(2, { usulan: { harga: 0, asal: "", tanggal: "" } })], 2: [barang(3)] };
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 14) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(izin, pt = "ent_ksc") {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider selectedEntity={pt} entities={PTS} canSwitch pickEntity={() => {}}>
      <StockCostView currentUser={{ permissions: { costing: izin } }} />
    </EntityScopeProvider>); });
  await act(async () => { jest.advanceTimersByTime(400); });
  await flush();
}
async function klik(el) { await act(async () => { el.click(); }); await flush(); }
async function ketik(el, isi) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, isi);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush(3);
}

beforeEach(() => {
  jest.useFakeTimers({ doNotFake: ["queueMicrotask", "nextTick", "setImmediate"] });
  mockGet.mockReset(); mockPost.mockReset(); 
  mockGet.mockImplementation((_url, cfg) => Promise.resolve({ data: { items: HAL[cfg.params.page] || [], total: 30, page: cfg.params.page, page_size: 25,
    has_more: cfg.params.page === 1, roll_total: 300, dilihat_pada: "2026-12-28T01:00:00+00:00", dijurnal: true } }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { roll: 20, nilai: 11000000, dokumen: [], dilewati: [{ nama: "Kain 3", sebab: "Harga pokoknya sudah diisi oleh Sari." }] } }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
  jest.useRealTimers();
});

test("usulan dan ketikan dari dua halaman disimpan sekaligus, sekali kirim ber-kunci", async () => {
  await mount(["view", "set"]);
  expect(q("stock-cost-simpan").disabled).toBe(true);
  expect(q("stock-cost-row-k1").textContent).toMatch(/PO PO\/7/);
  await klik(q("stock-cost-usulan-semua"));              // hanya yang punya usulan
  expect(q("stock-cost-input-k1").value).toBe("12.000");
  expect(q("stock-cost-input-k2").value).toBe("");
  await klik(q("stock-cost-pager-next"));
  await ketik(q("stock-cost-input-k3"), "10.000");
  expect(q("stock-cost-simpan").textContent).toBe("Simpan 2 harga");
  await klik(q("stock-cost-simpan"));
  expect(q("stock-cost-confirm").textContent).toMatch(/Roll, dari 2 barang20/);
  expect(mockPost).not.toHaveBeenCalled();
  await klik(q("stock-cost-confirm-ok"));
  const [url, isi, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/finance/harga-pokok");
  expect(isi).toEqual({ dilihat_pada: "2026-12-28T01:00:00+00:00", kelompok: [
    { product_ids: ["p1"], satuan: "yard", nama: "Kain 1 HITAM", harga: 12000 }, { product_ids: ["p3"], satuan: "yard", nama: "Kain 3 HITAM", harga: 10000 }] });
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect(q("stock-cost-ok").textContent).toMatch(/20 roll tersimpan/);
  expect(q("stock-cost-error").textContent).toMatch(/sudah diisi oleh Sari/);
  expect(q("stock-cost-simpan").disabled).toBe(true);
});

test("hanya boleh melihat: tanpa isian dan tanpa tombol simpan", async () => {
  await mount(["view"]);
  expect(q("stock-cost-row-k1")).not.toBeNull();
  expect(q("stock-cost-simpan")).toBeNull();
  expect(q("stock-cost-input-k1")).toBeNull();
});

test("Semua PT: minta memilih satu PT, daftar tidak dimuat", async () => {
  await mount(["view", "set"], "all");
  expect(q("stock-cost-entity-required")).not.toBeNull();
  expect(mockGet).not.toHaveBeenCalled();
});

test("jendela sebelum menyimpan: angka, akibatnya, dan yang sudah keluar sebagai daftar pendek", async () => {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  const pilihan = [1, 2, 3, 4, 5, 6, 7].map((i) => ({ harga: "1000", k: barang(i, { keluar: i * 10 }) }));
  await act(async () => { root.render(<TanyaSimpan open pilihan={pilihan} dijurnal onSimpan={() => {}} onClose={() => {}} />); });
  const teks = q("stock-cost-confirm").textContent;
  expect(teks).toMatch(/Roll, dari 7 barang70NilaiRp\s?3\.500\.000/);
  expect(teks).toMatch(/buku besar bertambah/);
  const li = [...q("stock-cost-confirm-keluar").querySelectorAll("li")].map((x) => x.textContent);
  expect(li).toEqual(["Kain 7 HITAM70 yard", "Kain 6 HITAM60 yard", "Kain 5 HITAM50 yard", "Kain 4 HITAM40 yard", "Kain 3 HITAM30 yard", "dan 2 barang lain"]);
  await act(async () => { root.render(<TanyaSimpan open pilihan={[{ harga: "1000", k: barang(1) }]} dijurnal={false} onSimpan={() => {}} onClose={() => {}} />); });
  expect(q("stock-cost-confirm").textContent).toMatch(/belum ada jurnal/);
  expect(q("stock-cost-confirm-keluar")).toBeNull();
});

test("ongkos perbaikan disebut di barisnya, dan roll BS dikirim sebagai kelompok sendiri tanpa usulan", async () => {
  HAL[1] = [barang(1, { ongkos: 100000, panjang: 200 }), barang(2, { id: "k2bs", mutu: "BS", warna: "HITAM BS", usulan: { harga: 0, asal: "", tanggal: "" } })];
  await mount(["view", "set"]);
  expect(q("stock-cost-ongkos-k1").textContent).toMatch(/termasuk ongkos perbaikan Rp\s?100\.000/);
  expect(q("stock-cost-row-k2bs").textContent).toMatch(/Barang BS, isi sendiri/);
  await ketik(q("stock-cost-input-k1"), "10000");
  expect(q("stock-cost-row-k1").textContent).toMatch(/2\.100\.000/);      // nilai rollnya sesudah diisi
  await ketik(q("stock-cost-input-k2bs"), "500");
  await klik(q("stock-cost-simpan"));
  expect(q("stock-cost-confirm").textContent).toMatch(/2\.250\.000/);     // yang masuk buku hanya tambahannya: 200 x 10.000 + 500 x 500
  await klik(q("stock-cost-confirm-ok"));
  expect(mockPost.mock.calls[0][1].kelompok.map((k) => [k.mutu, k.harga])).toEqual([[undefined, 10000], ["BS", 500]]);
});

test("hasil batal menyebut yang sudah keluar dan yang nilainya sudah berubah", () => {
  const d = { nama: "Kain 1", satuan: "yard" };
  expect(hasilBatal(d, { jumlah_roll: 2, keluar: 12, berubah: 0 })).toBe("2 roll Kain 1 kembali tanpa harga pokok. 12 yard sudah keluar dan tetap memakai harga ini.");
  expect(hasilBatal(d, { jumlah_roll: 1, keluar: 0, berubah: 3 })).toMatch(/3 roll lain tetap/);
});
