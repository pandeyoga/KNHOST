// P1-B — di HP: cek dan izin satu surat jalan tidak menyentuh kiriman lain pesanan yang sama, tujuannya terbaca, dan berangkatnya satu tombol per pengiriman.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FormModal from "../../../../components/FormModal";
import OrderPreviewCard from "../../../sales_admin/OrderPreviewCard";
import { KeteranganKerja, rincianKirim } from "../../../wms/SaringanKerja";
import CekMuat, { kalimatCek } from "../CekMuat";
import Muat from "../Muat";
import PerjalananSopir from "../../sopir/PerjalananSopir";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: async () => true }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const T = { flow_type: "outbound", status: "picking", order_id: "so1", order_number: "SO-110", customer_name: "Toko Sinar", warehouse_id: "w1", warehouse_name: "Gudang Kopo", unit: "yard", shipped_qty: 0 };
const SATU = { ...T, id: "t1", product_name: "Katun A", quantity: 50, picked_qty: 50, rencana_id: "rk1", kiriman_ke: 1, alamat_tujuan: "Toko, Jl. Soreang 32, Bandung", penerima: "Bu Rina", tanggal_kirim: "2026-12-26", cara_kirim: "kirim", kurir_rencana: "Armada sendiri" };
const DUA = { ...T, id: "t2", product_name: "Katun B", quantity: 50, picked_qty: 50, rencana_id: "rk2", kiriman_ke: 2, alamat_tujuan: "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", penerima: "Pak Dadang", tanggal_kirim: "2026-12-28", cara_kirim: "kirim", pengantar: "Armada D 1234 AA" };
let host; let root;
const pasang = async (ui) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(ui); }); await tunggu(); };
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => {
  [mockGet, mockPost, mockTanya].forEach((m) => m.mockReset());
  Element.prototype.scrollTo = () => {}; window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  mockPost.mockResolvedValue({ data: {} });
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });
const petugas = (izin) => ({ id: "u", permissions: { wms: ["*"], ...izin } });


const R = (n, x = {}) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, product_name: "Katun B", panjang: 25, satuan: "yard", dipindai: false, ...x });
const MUATAN = { id: "mu1", urut: 1, order_id: "so1", rencana_id: "rk2", order_number: "SO-110", customer_name: "Toko Sinar", tujuan: "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", kota: "Cimahi", barang: [], surat_jalan: [], kurang: [], rolls: [R(3), R(4)],
  surat: { nomor: "SJ-48", cetakan: 1, berlaku: false, lama: false, roll: 2, jumlah: [{ qty: 50, unit: "yard" }] } };
const JALAN = { id: "p1", number: "JLN-1", status: "disusun", status_label: "Disusun", mode: "own_fleet", armada: "D 1234 AA, Pak Dadang", tanggal: "2026-12-28", warehouse_id: "w1", gudang_asal: "Gudang Transit", photos: [], jemput: [], pengiriman: [], muatan: [MUATAN],
  tombol: { aksi: "berangkat", label: "Berangkat", boleh: false, sebab: "Ambil foto muatnya dulu." } };
const CEK = { open_session: null, last_result: null, untagged_rolls: [], ditolak: [], roll_susulan: [], rolls: [{ id: "r3", roll_no: "RL-3" }, { id: "r4", roll_no: "RL-4" }] };

test("izin tanpa cek muat hanya untuk roll dan kiriman surat jalan ini", async () => {
  mockTanya.mockResolvedValue("alat baca rusak"); mockGet.mockResolvedValue({ data: CEK, headers: {} });
  await pasang(<CekMuat m={MUATAN} p={JALAN} user={petugas({ logistics: ["view", "manage"] })} onTutup={() => {}} onBerubah={() => {}} />);
  const lingkup = { warehouse_id: "w1", rencana_id: "rk2", perjalanan_id: "p1" };
  expect(mockGet.mock.calls[0]).toEqual(["/api/outbound/so/so1/loading-check", { params: lingkup }]);
  await klik("hp-muat-setujui");
  expect(mockTanya.mock.calls[0][0].message).toContain("2 roll: RL-3, RL-4");
  expect(mockPost.mock.calls[0]).toEqual(["/api/outbound/so/so1/loading-check/override", { reason: "alat baca rusak", ...lingkup, roll_ids: ["r3", "r4"] }]);
});

test("Muat menyebut truk, tujuan, dan nomor suratnya; Berangkat menunggu foto dan hanya untuk petugas pengiriman", async () => {
  mockGet.mockResolvedValue({ data: JALAN, headers: {} });
  await pasang(<Muat id="p1" user={petugas({ logistics: ["view", "update"] })} onTutup={() => {}} onBerubah={() => {}} />);
  ["D 1234 AA, Pak Dadang", "28 Des 2026", "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", "SJ-48", "2 roll, 50 yard"].forEach((x) => expect(q("hp-muat").textContent).toContain(x));
  expect(q("hp-muat-foto")).not.toBeNull(); expect(q("hp-muat-berangkat")).toBeNull();
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  mockGet.mockResolvedValue({ data: { ...JALAN, photos: [{ id: "f1" }], tombol: { ...JALAN.tombol, boleh: true, sebab: "" } }, headers: {} });
  await pasang(<Muat id="p1" user={petugas({ logistics: ["view", "update"] })} onTutup={() => {}} onBerubah={() => {}} />);
  await klik("hp-muat-berangkat");
  expect(mockPost.mock.calls[0].slice(0, 2)).toEqual(["/api/logistics/perjalanan/p1/berangkat", expect.objectContaining({ tahap: "berangkat" })]);
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  await pasang(<Muat id="p1" user={petugas({ logistics: ["view"] })} onTutup={() => {}} onBerubah={() => {}} />);
  expect(q("hp-muat-kiriman-1")).not.toBeNull(); expect(q("hp-muat-berangkat")).toBeNull();
});

test("Muat dan sopir: kiriman yang dikirim ulang bersama barang baru menyebut dua surat jalannya, mana yang dikirim ulang dan mana yang baru", async () => {
  const dua = { ...MUATAN, surat: { ...MUATAN.surat, nomor: "SJ-50", roll: 1, jumlah: [{ qty: 25, unit: "yard" }] }, rolls: [R(5, { product_id: "p1", dimuat: true })],
    surat_jalan: [{ id: "sh41", shipment_no: "SJ-41", qty_rolls: 2, dikirim_ulang: true, barang: [{ product_name: "Katun B", qty: 50, unit: "yard" }] }],
    kurang: [{ product_id: "p1", product_name: "Katun B", qty: 25, unit: "yard", rolls: [{ roll_no: "RL-5", diambil: true }] }] };
  mockGet.mockResolvedValue({ data: { ...JALAN, muatan: [dua] }, headers: {} });
  await pasang(<Muat id="p1" user={petugas({ logistics: ["view", "update"] })} onTutup={() => {}} onBerubah={() => {}} />);
  expect(q("hp-muat").textContent).toContain("2 surat jalan, 3 roll");
  expect(q("hp-muat-surat-1-sh41").textContent).toMatch(/SJ-41, 2 roll.*Dikirim ulang.*Katun B 50 yard/); expect(q("hp-muat-surat-1-baru").textContent).toMatch(/SJ-50, 1 roll.*Barang baru.*25 yard/);
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  await pasang(<PerjalananSopir id="p1" user={petugas({ logistics: ["view"] })} onTutup={() => {}} onBerubah={() => {}} />);
  expect(q("sopir-sj-sh41").textContent).toMatch(/SJ-41, 2 roll.*Dikirim ulang/); expect(q("sopir-sj-baru").textContent).toMatch(/SJ-50, 1 roll.*Barang baru/); expect(q("sopir-kurang-mu1")).toBeNull();
});

test("roll yang diambil sesudah izinnya tidak dianggap boleh berangkat", () => {
  const izin = { result: "override", by: "Pak Budi", reason: "rusak" };
  expect(kalimatCek(izin)).toMatchObject({ baik: true });
  expect(kalimatCek(izin, false, ["RL-9"])).toEqual({ baik: false, teks: expect.stringContaining("RL-9") });
});

test("keterangan kartu menulis kiriman dan alamatnya; yang diambil sendiri tanpa alamat dan kurir", async () => {
  await pasang(<><KeteranganKerja task={DUA} /><KeteranganKerja task={{ ...SATU, id: "x", kiriman_ke: undefined, kota_tujuan: "Bandung" }} /></>);
  expect(q("kerja-ket-t2").textContent).toBe("Kiriman 2 · Kirim 28 Des 2026 · Gudang Cimahi, Jl. Cimahi No. 9, Cimahi · Armada D 1234 AA");
  expect(q("kerja-ket-x").textContent).toBe("Kirim 26 Des 2026 · Bandung · Armada sendiri");
  expect(rincianKirim({ cara: "ambil", tanggal: "" })).toEqual([["Kirim ke", "Diambil sendiri"], ["Tanggal ambil", "Belum ditentukan"]]);
});

test("jendela periksa: semua kiriman disebut dan tanggal ditulis biasa", async () => {
  const kiriman = [{ rencana_id: "a", kiriman_ke: 1, cara: "kirim", alamat_tujuan: "Jl. Raya Soreang No. 32", penerima: "Bu Rina", telepon: "0812", tanggal: "2026-12-26", kurir: "", baris: [] },
    { rencana_id: "b", kiriman_ke: 2, cara: "kirim", alamat_tujuan: "Gudang Uji, Jl. Uji No. 5", penerima: "", tanggal: "2026-12-28", kurir: "JNE Reguler", baris: [{ product_name: "Katun B", qty: 50, unit: "yard" }] }];
  await pasang(<OrderPreviewCard preview={{ created_at: "2026-12-25T03:00:00+00:00", kiriman, shipping_address: { address: "Jl. Raya Soreang No. 32" }, totals: {} }} testPrefix="p" />);
  expect(q("p-kiriman-1").textContent).toContain("Jl. Raya Soreang No. 32");
  expect(q("p-kiriman-2").textContent).toContain("Gudang Uji, Jl. Uji No. 5"); expect(q("p-kiriman-2").textContent).toContain("Penerima belum diisi");
  expect(q("p-kiriman-2").textContent).toContain("28 Des 2026 · JNE Reguler"); expect(q("p-kiriman-2").textContent).toContain("Katun B 50 yard");
  expect(q("p-date").textContent).toContain("25 Des 2026"); expect(host.textContent).not.toMatch(/2026-12/);
});

test("jendela yang isian pertamanya di bawah layar terbuka dari atas, tanpa memunculkan papan ketik", async () => {
  jest.useFakeTimers();
  const asli = Element.prototype.getBoundingClientRect;
  Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, get() { return 400; } });
  let bawah = 900;
  Element.prototype.getBoundingClientRect = function kotak() { return { top: 0, bottom: this.tagName === "TEXTAREA" ? bawah : 400 }; };
  try {
    await pasang(<FormModal open onClose={() => {}} title="Periksa" testId="fm"><textarea data-testid="catatan" /></FormModal>);
    await act(async () => { jest.advanceTimersByTime(100); });
    expect(document.activeElement).toBe(q("fm"));
    await act(async () => { root.unmount(); }); document.body.innerHTML = ""; bawah = 200;
    await pasang(<FormModal open onClose={() => {}} title="Isi" testId="fm"><textarea data-testid="catatan" /></FormModal>);
    await act(async () => { jest.advanceTimersByTime(100); });
    expect(document.activeElement).toBe(q("catatan"));
  } finally { Element.prototype.getBoundingClientRect = asli; delete HTMLElement.prototype.clientHeight; jest.useRealTimers(); }
});
