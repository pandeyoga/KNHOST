// P1-B — muatan = satu kiriman: cek, izin, dan berangkatnya tidak menyentuh kiriman lain pesanan yang sama, dan tujuannya terbaca.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import FormModal from "../../../../components/FormModal";
import OrderPreviewCard from "../../../sales_admin/OrderPreviewCard";
import { sebabBelumBolehKirim } from "../../../wms/outbound/sebabKirim";
import { KeteranganKerja, rincianKirim } from "../../../wms/SaringanKerja";
import Muat, { kalimatCek } from "../Muat";
import { muatanDari } from "../Keluar";
import { jumlahMuat } from "../jumlahMuat";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: async () => true }));
jest.mock("../../../../utils/offlineQueue", () => ({ ...jest.requireActual("../../../../utils/offlineQueue"), offlinePost: (...a) => mockPost(...a) }));
jest.mock("../../../logistics/SuratJalanMuatanList", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const T = { flow_type: "outbound", status: "picking", order_id: "so1", order_number: "SO-110", customer_name: "Toko Sinar", warehouse_id: "w1", warehouse_name: "Gudang Kopo", unit: "yard", shipped_qty: 0 };
const SATU = { ...T, id: "t1", product_name: "Katun A", quantity: 50, picked_qty: 50, rencana_id: "rk1", kiriman_ke: 1, alamat_tujuan: "Toko, Jl. Soreang 32, Bandung", penerima: "Bu Rina", tanggal_kirim: "2026-12-26", cara_kirim: "kirim", kurir_rencana: "Armada sendiri" };
const DUA = { ...T, id: "t2", product_name: "Katun B", quantity: 50, picked_qty: 50, rencana_id: "rk2", kiriman_ke: 2, alamat_tujuan: "Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", penerima: "Pak Dadang", tanggal_kirim: "2026-12-28", cara_kirim: "kirim", pengantar: "Armada D 1234 AA" };
const CEK = { sumber: "semua", perjalanan_id: "", truk: [], calon: [], jatah: {}, sj_terbit: [], perlu_truk: false, pilih_truk: false, open_session: null, last_result: null, untagged_rolls: [], ditolak: [], roll_susulan: [], rolls: [{ id: "r3", roll_no: "RL-3", task_id: "t2" }, { id: "r4", roll_no: "RL-4", task_id: "t2" }] };
let host; let root;
const pasang = async (ui) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(ui); }); await tunggu(); };
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => {
  [mockGet, mockPost, mockTanya].forEach((m) => m.mockReset());
  Element.prototype.scrollTo = () => {}; window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  mockGet.mockResolvedValue({ data: CEK, headers: {} }); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-48", qty: 50, unit: "yard", shipments: [{ id: "sj1" }] } });
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });
const petugas = (izin) => ({ id: "u", permissions: { wms: ["*"], ...izin } });

test("dua kiriman satu pesanan = dua muatan; pesanan satu kiriman tetap satu", () => {
  expect(muatanDari([SATU, DUA]).map((m) => m.tugas.map((t) => t.id))).toEqual([["t1"], ["t2"]]);
  const biasa = [{ ...SATU, kiriman_ke: undefined }, { ...DUA, kiriman_ke: undefined, rencana_id: "rk1" }];
  expect(muatanDari(biasa).map((m) => m.tugas.length)).toEqual([2]);
});

test("layar Muat menyebut alamat, penerima, tanggal, kurir, dan hanya meminta kirimannya", async () => {
  mockTanya.mockResolvedValue("alat baca rusak");
  const buka = jest.fn();
  await pasang(<Muat muatan={{ tugas: [DUA] }} user={petugas({ logistics: ["view", "manage"] })} buka={buka} onTutup={() => {}} />);
  const isi = q("hp-muat").textContent;
  ["Gudang Cimahi, Jl. Cimahi No. 9, Cimahi", "Pak Dadang", "28 Des 2026", "Armada D 1234 AA", "Ke-2"].forEach((x) => expect(isi).toContain(x));
  const lingkup = { warehouse_id: "w1", rencana_id: "rk2" };
  expect(mockGet.mock.calls[0][1].params).toEqual(lingkup);
  await klik("hp-muat-setujui");
  expect(mockTanya.mock.calls[0][0].message).toContain("2 roll: RL-3, RL-4");
  expect(mockPost.mock.calls[0]).toEqual(["/api/outbound/so/so1/loading-check/override", { reason: "alat baca rusak", ...lingkup, roll_ids: ["r3", "r4"] }]);
  await klik("hp-muat-berangkat");
  expect(mockPost.mock.calls[1][1]).toEqual({ roll_ids: ["r3", "r4"] });      // PP-03: persis roll yang tampil
  expect(mockPost.mock.calls[1][2].params).toEqual(lingkup);
  await klik("hp-muat-pengiriman"); expect(buka).toHaveBeenCalledWith("pengiriman", { shipment_id: "sj1" });
});

test("tanpa hak kelola pengiriman, tombol Buat pengiriman tidak ada", async () => {
  await pasang(<Muat muatan={{ tugas: [DUA] }} user={petugas({ logistics: ["view"] })} buka={() => {}} onTutup={() => {}} />);
  await klik("hp-muat-berangkat");
  expect(q("hp-muat-sj")).not.toBeNull(); expect(q("hp-muat-pengiriman")).toBeNull();
});

test("roll yang diambil sesudah izinnya tidak dianggap boleh berangkat", () => {
  const izin = { result: "override", by: "Pak Budi", reason: "rusak" };
  expect(kalimatCek(izin)).toMatchObject({ baik: true });
  expect(kalimatCek(izin, false, ["RL-9"])).toEqual({ baik: false, teks: expect.stringContaining("RL-9") });
  const cekMuat = { ...CEK, last_result: izin, rolls: [...CEK.rolls, { id: "r9", roll_no: "RL-9", task_id: "t3" }], roll_susulan: ["RL-9"], untagged_rolls: ["RL-3", "RL-4", "RL-9"] };
  expect(sebabBelumBolehKirim({ task: DUA, cekMuat })).toContain("RL-9");
  // muatan yang seluruh rollnya di luar izin itu memakai syarat biasa: labelnya
  const lain = { ...cekMuat, rolls: [{ id: "r9", roll_no: "RL-9", task_id: "t3" }], untagged_rolls: ["RL-9"] };
  expect(sebabBelumBolehKirim({ task: { id: "t3" }, cekMuat: lain })).toMatch(/1 roll belum bertag: RL-9/);
  expect(sebabBelumBolehKirim({ task: { id: "t3" }, cekMuat: { ...lain, untagged_rolls: [] } })).toBe("");
});

// ── PP-03: satu truk, satu daftar roll ─────────────────────────────────────────────────────────────────────────────────
const TRUK = [{ perjalanan_id: "p1", number: "JLN-1", armada: "D 1 AA", tanggal: "2026-12-28" }, { perjalanan_id: "p2", number: "JLN-2", armada: "D 2 BB", tanggal: "2026-12-29" }];
const R = (n, p = "a") => ({ id: `r${n}`, roll_no: `RL-${n}`, task_id: "t1", product_id: p, panjang: 50, satuan: "yard", lot: "" });

test("barang yang dibagi ke dua truk tampil sebagai dua muatan; truk yang sudah terbit tidak ditawarkan lagi", () => {
  const t = { ...SATU, product_id: "a", kiriman_ke: undefined, picked_qty: 100, quantity: 100, truk: TRUK.map((x, i) => ({ ...x, jatah: i ? 40 : 60, terbit: false })) };
  expect(muatanDari([t]).map((m) => jumlahMuat(t, m.truk))).toEqual([60, 40]);      // tiap kartu menulis bagian truknya, bukan seluruh pesanan
  expect(muatanDari([t]).map((m) => m.truk?.perjalanan_id)).toEqual(["p1", "p2"]);
  expect(muatanDari([{ ...t, truk: [{ ...t.truk[0], terbit: true }, t.truk[1]] }]).map((m) => m.truk?.perjalanan_id)).toEqual(["p2"]);
  expect(muatanDari([{ ...t, truk: [] }]).map((m) => m.truk)).toEqual([null]);
});

test("beberapa truk: petugas memindai roll truk ini, dan hanya roll itu yang diberangkatkan", async () => {
  const st = { ...CEK, sumber: "belum_dipilih", perjalanan_id: "p1", truk: TRUK, jatah: { a: 50 }, rolls: [], calon: [R(1), R(2)] };
  mockGet.mockResolvedValue({ data: st, headers: {} });
  const task = { ...SATU, product_id: "a", kiriman_ke: undefined };
  await pasang(<Muat muatan={{ tugas: [task], truk: TRUK[0] }} user={petugas({})} buka={() => {}} onTutup={() => {}} />);
  expect(mockGet.mock.calls[0][1].params).toEqual({ warehouse_id: "w1", perjalanan_id: "p1" });
  expect(q("hp-muat-berangkat").disabled).toBe(true); expect(q("hp-muat-berangkat").textContent).toBe("Pilih rollnya dulu");
  expect(q("hp-muat-isi-roll-RL-1").dataset.naik).toBe("false");
  const jadi = { ...st, sumber: "dipilih", rolls: [R(1)], calon: [R(2)] };
  mockPost.mockResolvedValueOnce({ data: { ditambah: ["RL-1"], dilepas: [], ditolak: [], muatan: jadi } }); mockGet.mockResolvedValue({ data: jadi, headers: {} });
  await act(async () => { q("hp-muat-isi-roll-RL-1").querySelector("input").click(); }); await tunggu();
  expect(mockPost.mock.calls[0]).toEqual(["/api/outbound/so/so1/loading-check/rolls", { warehouse_id: "w1", perjalanan_id: "p1", tambah: ["r1"] }]);
  await klik("hp-muat-berangkat");
  expect(mockPost.mock.calls[1][1]).toEqual({ roll_ids: ["r1"] });
  expect(mockPost.mock.calls[1][2].params).toEqual({ warehouse_id: "w1", perjalanan_id: "p1" });
});

const TERAKHIR = { vehicle_id: "", vehicle_plate: "D 77 UJ", driver_user_id: "", driver_name: "Pak Uji", halangan: "" };
test("belum masuk perjalanan: truk terakhir gudang ini terpilih, satu tombol menyusun dan mengirim; tanpa wewenang logistik dikabari", async () => {
  const st = { ...CEK, perlu_truk: true, rencana_id: "rk9", centang: ["r3", "r4"], susun: { terakhir: TERAKHIR, kurir: {}, tanggal: "", hari_ini: "2026-12-28", kabar: null } };
  mockGet.mockResolvedValue({ data: st, headers: {} });
  mockPost.mockResolvedValue({ data: { shipment_no: "SJ-48", qty: 50, unit: "yard", shipments: [{ id: "sj1", perjalanan_id: "p7", logistics_id: "l7" }], surat_jalan: [{ perjalanan_id: "p7", perjalanan_nomor: "JLN-7" }] } });
  const buka = jest.fn(); const task = { ...SATU, kiriman_ke: undefined };
  await pasang(<Muat muatan={{ tugas: [task] }} user={petugas({ logistics: ["*"] })} buka={buka} onTutup={() => {}} />);
  expect([...q("hp-muat-isi-terpilih").children].map((x) => x.textContent)).toEqual(["Pak Uji", "D 77 UJ"]);      // dua baris: tidak ada yang terpotong
  expect(q("hp-muat-berangkat").textContent).toBe("Kirim 2 roll");
  await klik("hp-muat-berangkat");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ roll_ids: ["r3", "r4"], truk: { vehicle_plate: "D 77 UJ", driver_name: "Pak Uji" } });
  expect(q("hp-muat-perjalanan").textContent).toMatch(/foto muat.*Berangkat.*JLN-7/); expect(q("hp-muat-pengiriman")).toBeNull();
  await klik("hp-muat-lanjut"); expect(buka).toHaveBeenCalledWith("pengiriman", { ref: { id: "l7" } });
  await act(async () => { root.unmount(); }); document.body.innerHTML = ""; mockPost.mockClear();
  mockPost.mockResolvedValue({ data: { pada: "2026-12-28T07:05:00+00:00", roll: 2, penerima: 1 } });
  await pasang(<Muat muatan={{ tugas: [task] }} user={petugas({})} buka={() => {}} onTutup={() => {}} />);
  expect(q("hp-muat-berangkat").disabled).toBe(true); expect(q("hp-muat-berangkat").textContent).toBe("Menunggu logistik"); expect(q("hp-muat-isi-kabar").textContent).toMatch(/Logistik sudah dikabari/);
});

test("sebab belum boleh kirim menyebut truknya lebih dulu", () => {
  const s = (x) => sebabBelumBolehKirim({ task: SATU, cekMuat: { ...CEK, ...x } });
  expect(s({ perlu_truk: true })).toMatch(/Menunggu bagian logistik/); expect(s({ pilih_truk: true })).toMatch(/Pilih truknya/);
  expect(s({ sj_terbit: ["SJ-1"] })).toMatch(/SJ-1/); expect(s({})).toBe("");
  expect(sebabBelumBolehKirim({ task: SATU, cekMuat: { ...CEK, sumber: "belum_dipilih" }, naik: [] })).toMatch(/Centang dulu/);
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
