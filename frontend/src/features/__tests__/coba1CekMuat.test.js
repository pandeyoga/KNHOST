// COBA-1 — cek roll saat naik truk di HP menghitung yang diketik dan dipindai, cek yang berjalan bisa dilanjutkan atau dibatalkan dari rincian pengiriman,
// roll tanpa tag disebut beserta tombol cetaknya sebelum Berangkat, dan gerbang serta perangkatnya menyebut dokumen dan gudangnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CekMuat from "../mobile/gudang/CekMuat";
import Muat from "../mobile/gudang/Muat";
import PerjalananRinci from "../logistics/rencana/PerjalananRinci";
import { TanpaTag } from "../wms/muat/PenahanMuat";
import { dokumenLintasan } from "../rfid/GatePassageHistory";
import { kabarBawaan } from "../rfid/RfidDevicesView";
import { setAccessContext } from "../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: async () => true }));
jest.mock("../kerja/Obrolan", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const IZIN = { wms: ["*"], logistics: ["view", "update", "manage"] };
const user = { id: "u1", role: "warehouse", permissions: IZIN, allowed_entity_ids: ["e"], view_resources: null };
const R = (n) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, product_name: "Katun", panjang: 25, satuan: "yard", dimuat: true, dipindai: false });
const M = { id: "mu1", urut: 1, order_id: "so1", rencana_id: "", order_number: "SO-9", customer_name: "Toko Sinar", tujuan: "Bandung", kota: "Bandung", barang: [], surat_jalan: [], kurang: [], rolls: [R(3), R(4)], cek: null, tanpa_tag: null,
  surat: { nomor: "SJ-5", cetakan: 1, berlaku: false, lama: false, roll: 2, jumlah: [{ qty: 50, unit: "yard" }] } };
const P = { id: "p1", number: "JLN-1", status: "disusun", status_label: "Disusun", mode: "own_fleet", armada: "D 1 AA", tanggal: "2026-12-29", warehouse_id: "w1", gudang_asal: "Transit", photos: [{ id: "f1" }], jemput: [], pengiriman: [], timeline: [], entity_ids: [], muatan: [M],
  tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" } };
const SESI = { id: "rvs1", status: "open", expected: [{ epc: "E3", roll_id: "r3", roll_no: "RL-3" }, { epc: "E4", roll_id: "r4", roll_no: "RL-4" }], untagged: [], untagged_resolved: [], scanned_epcs: [], matched_count: 0, expected_count: 2 };
let host; let root; let isi; let p;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(ui); }); await tunggu(); };
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const ketik = async (id, v) => { const el = q(id); await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { el.form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await tunggu(); };
beforeEach(() => {
  [mockGet, mockPost, mockTanya].forEach((m) => m.mockReset()); setAccessContext(user);
  Element.prototype.scrollTo = () => {}; window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  isi = { open_session: SESI, last_result: null, untagged_rolls: [], ditolak: [], roll_susulan: [], rolls: [], kalimat_cek: "Cek muat tidak wajib di gudang ini, tetapi mencegah roll tertukar." }; p = P;
  mockGet.mockImplementation((url) => Promise.resolve({ data: /loading-check$/.test(url) ? isi : /perjalanan\/p1$/.test(url) ? p : [], headers: {} }));
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; setAccessContext(null); });

test("HP: nomor yang diketik menghitung, roll yang salah ditolak dengan sebabnya, lalu Selesai cek menyala", async () => {
  mockPost.mockImplementation((url, b) => {
    if (b?.code === "RL-99") return Promise.reject({ response: { status: 409, data: { detail: { code: "BUKAN_ISI", message: "RL-99 isi pengiriman JLN-2, bukan surat jalan ini. Turunkan dari truk." } } } });
    isi = { ...isi, open_session: { ...SESI, scanned_epcs: ["E3"] } };
    return Promise.resolve({ data: { roll_no: "RL-3", sudah: false, dicek: 1, dari: 2 } });
  });
  await pasang(<CekMuat m={M} p={P} user={user} onTutup={() => {}} onBerubah={() => {}} />);
  expect(q("hp-muat-cek-selesai").disabled).toBe(true);
  await ketik("hp-muat-pindai-isian", "RL-99");
  expect(q("hp-muat-pindai-hasil").textContent).toContain("isi pengiriman JLN-2, bukan surat jalan ini");
  expect(q("hp-muat-cek").textContent).toContain("0 dari 2 roll sudah dicek");
  await ketik("hp-muat-pindai-isian", "RL-3");
  expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/loading-check/rvs1/scan-roll", { code: "RL-3", cara: "ketik" });
  expect(q("hp-muat-pindai-hasil").textContent).toContain("RL-3 dicek"); expect(q("hp-muat-cek").textContent).toContain("1 dari 2 roll sudah dicek");
  expect(q("hp-muat-roll-RL-3").dataset.ada).toBe("true"); expect(q("hp-muat-cek-selesai").disabled).toBe(false);
});

test("satu kalimat wajib tidaknya cek muat, dari server", async () => {
  isi = { ...isi, open_session: null, wajib_cek: false, gate_out_reason: "Reader mati", kalimat_cek: "Alat baca di pintu sedang tidak jalan. Cek muat tidak wajib di gudang ini, tetapi mencegah roll tertukar." };
  await pasang(<CekMuat m={M} p={P} user={user} onTutup={() => {}} onBerubah={() => {}} />);
  expect(q("hp-muat-wajib").textContent).toBe(isi.kalimat_cek); expect(q("hp-cek").textContent).not.toContain("wajib dipakai");
});

test("HP: Berangkat selagi ceknya berjalan menawarkan lanjutkan atau batalkan ceknya, bukan mengeluarkan kirimannya", async () => {
  mockPost.mockImplementation((url) => {
    if (/berangkat$/.test(url)) { p = { ...P, muatan: [{ ...M, cek: { id: "rvs1", dicek: 1, dari: 2 } }] };
      return Promise.reject({ response: { status: 409, data: { detail: { code: "KIRIMAN_DITAHAN", message: "SO-9: Cek roll masih berjalan.", muatan: [{ muatan_id: "mu1", order_number: "SO-9", kode: "CEK_BERJALAN", sebab: "Cek roll masih berjalan, 1 dari 2 roll sudah dicek." }] } } } }); }
    p = P; return Promise.resolve({ data: {} });
  });
  mockTanya.mockResolvedValue("salah mulai");
  await pasang(<Muat id="p1" user={user} onTutup={() => {}} onBerubah={() => {}} />);
  await klik("hp-muat-berangkat");
  expect(q("hp-muat-ditahan-mu1").textContent).toContain("Lanjutkan cek, 1 dari 2 roll"); expect(q("hp-muat-ditahan-mu1").textContent).not.toContain("Keluarkan");
  expect(q("hp-muat-galat")).toBeNull(); expect(q("hp-muat-cek-1")).toBeNull();
  await klik("hp-muat-ditahan-mu1-cek-batal");
  expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/loading-check/rvs1/cancel", { reason: "salah mulai" });
  expect(q("hp-muat-ditahan-mu1")).toBeNull(); expect(q("hp-muat-cek-1")).not.toBeNull();
});

test("komputer: rincian menyebut cek yang berjalan, dan roll tanpa tag beserta tombol cetaknya", async () => {
  p = { ...P, tombol: { ...P.tombol, boleh: false, sebab: "SO-9: 2 roll belum bertag RFID aktif" }, muatan: [{ ...M, cek: { id: "rvs1", dicek: 1, dari: 2 }, tanpa_tag: { roll_ids: ["r3", "r4"], kalimat: "2 roll belum bertag RFID aktif: RL-3, RL-4." } }] };
  await pasang(<PerjalananRinci id="p1" currentUser={user} canManage canUpdate onClose={() => {}} />);
  expect(q("rinci-cek-berjalan-1-lanjut").textContent).toContain("Lanjutkan cek, 1 dari 2 roll");
  expect(q("rinci-tanpa-tag-1").textContent).toContain("RL-3, RL-4"); expect(q("rinci-tanpa-tag-1-cetak").textContent).toContain("Cetak label 2 roll");
  expect(q("perjalanan-berangkat").disabled).toBe(true);
});

test("roll tanpa tag yang tidak ikut dibawa tidak disebut", async () => {
  const t = { roll_ids: ["r3", "r4"], kalimat: "2 roll belum bertag: RL-3, RL-4." };
  await pasang(<><TanpaTag isi={t} ikut={["r4"]} testId="a" /><TanpaTag isi={t} ikut={["r9"]} testId="b" /><TanpaTag isi={null} testId="c" /></>);
  expect(q("a").textContent).toContain("1 roll yang ikut belum bertag"); expect(q("b")).toBeNull(); expect(q("c")).toBeNull();
});

test("gerbang menyebut nomor surat jalannya; perangkat bawaan menyebut yang dibuat dan yang dilewati", () => {
  expect(dokumenLintasan([{ movement: { dokumen: "SJ-5, pesanan SO-9", number: "SO-9" } }, { movement: { dokumen: "SJ-5, pesanan SO-9" } }, { movement: { number: "TRF-1" } }, {}])).toBe("SJ-5, pesanan SO-9; TRF-1");
  expect(kabarBawaan({ created: 2, gudang: [{ nama: "Gudang Woven", dibuat: ["GATE-RCM-WOVEN-IN", "GATE-RCM-WOVEN-OUT"], sudah_ada: [] }, { nama: "Transit", dibuat: [], sudah_ada: ["GATE-RCM-IN"] }] }))
    .toBe("2 perangkat bawaan dibuat: Gudang Woven (GATE-RCM-WOVEN-IN, GATE-RCM-WOVEN-OUT). Dilewati karena sudah punya: Transit.");
  expect(kabarBawaan({ created: 0, gudang: [] })).toContain("semua gudang sudah punya");
});
