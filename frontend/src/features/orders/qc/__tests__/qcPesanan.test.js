// GQ-1 — QC yang diminta sales: keadaannya terbaca di pesanan, bisa diminta/diubah/dibatalkan, dan petugas mengirim hasilnya sendiri.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { kabarQcPesanan, QcTugas } from "../../../../components/QcStatusBadge";
import { aturanSpk } from "../../../inspections/aturanSpk";
import { alasanKurang, kalimatHasil, kirimHasilPesanan } from "../../../inspections/hasilPesanan";
import InspectionLinesTable from "../../../inspections/InspectionLinesTable";
import { kalimatQcGudang } from "../../../wms/outbound/KabarQc";
import { sebabBelumBolehKirim } from "../../../wms/outbound/sebabKirim";
import QcPesanan, { kalimatQc } from "../QcPesanan";

const mockGet = jest.fn(); const mockPut = jest.fn(); const mockPost = jest.fn(); const mockYa = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), put: (...a) => mockPut(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askConfirm: (...a) => mockYa(...a) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const SO = { id: "so1", number: "KSC/SO-1", status: "confirmed" };
const roll = (n, qc, x = {}) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, panjang: 50, unit: "yard", qc, ...x });
const K = { mode: "full", sebutan: "QC seluruh roll", status: "required", naik: false, ringkas: { total: 2, wajib: 2, lulus: 1, ditolak: 0, belum: 1 },
  tolakan: [], spk: [{ id: "i1", number: "INS-9", status: "in_progress", assigned_name: "Mulyadi" }], rolls: [roll(1, "lulus"), roll(2, "belum")] };
const BALASAN = { order_id: "so1", order_number: "KSC/SO-1", qc_request: { mode: "full", sample_pct: 10 }, keadaan: K, boleh_diubah: true, sebab: "" };
let host; let root;
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const ketik = async (id, v) => act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
beforeEach(() => {
  [mockGet, mockPut, mockPost, mockYa].forEach((m) => m.mockReset());
  Element.prototype.scrollTo = () => {}; window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  mockGet.mockResolvedValue({ data: BALASAN }); mockPut.mockResolvedValue({ data: BALASAN });
});
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });

test("rincian pesanan menyebut kemajuan, petugas, dan keadaan tiap roll", async () => {
  await pasang(<QcPesanan order={SO} />);
  const isi = q("qc-pesanan").textContent;
  ["1 dari 2 roll lulus", "Diperiksa Mulyadi", "Barang belum bisa berangkat", "RL-1", "RL-2", "Menunggu QC", "Lulus QC"].forEach((x) => expect(isi).toContain(x));
});

test("roll yang tidak lolos disebut nomornya dan alasannya", async () => {
  mockGet.mockResolvedValue({ data: { ...BALASAN, keadaan: { ...K, status: "failed", tolakan: [{ roll_id: "r3", roll_no: "RL-3", alasan: "garis lusi putus", oleh: "Mulyadi", spk: "INS-9" }] } } });
  await pasang(<QcPesanan order={SO} />);
  expect(q("qc-pesanan-tolakan").textContent).toContain("RL-3: garis lusi putus");
  expect(q("qc-pesanan-kalimat").textContent).toContain("sedang diganti");
});

test("meminta QC mengirim cara dan besar contohnya; membatalkan wajib beralasan", async () => {
  mockGet.mockResolvedValue({ data: { ...BALASAN, qc_request: {}, keadaan: null } });
  await pasang(<QcPesanan order={SO} />);
  expect(q("qc-pesanan-tidak").textContent).toContain("Tidak diminta");
  await klik("qc-pesanan-ubah");
  expect(q("checkout-qc-none")).toBeNull();                       // belum diminta: tidak ada yang bisa dibatalkan
  await klik("checkout-qc-sampling"); await klik("ubah-qc-submit");
  expect(mockPut.mock.calls[0]).toEqual(["/api/sales-orders/so1/qc-request", { mode: "sampling", sample_pct: 10, reason: "" }]);
  await klik("qc-pesanan-ubah"); await klik("checkout-qc-none");
  expect(q("ubah-qc-submit").disabled).toBe(true);
  await ketik("ubah-qc-alasan", "pelanggan setuju"); await klik("ubah-qc-submit");
  expect(mockPut.mock.calls[1][1]).toEqual({ mode: "none", sample_pct: 10, reason: "pelanggan setuju" });
});

test("tidak diminta dan sudah tidak bisa diminta: bagiannya tidak tampil; sampel juga tidak", async () => {
  mockGet.mockResolvedValue({ data: { ...BALASAN, qc_request: {}, keadaan: null, boleh_diubah: false, sebab: "Barangnya sudah berangkat." } });
  await pasang(<QcPesanan order={SO} />); expect(q("qc-pesanan")).toBeNull();
  await act(async () => { root.render(<QcPesanan order={{ ...SO, id: "s2", order_type: "sample" }} />); });
  expect(mockGet).toHaveBeenCalledTimes(1);
});

test("daftar pesanan hanya menandai yang masih menunggu atau sedang diganti", () => {
  const so = (status, qr) => kabarQcPesanan({ status, qc_request: { mode: "full", ...qr } })?.teks;
  expect(so("confirmed", { status: "required", ringkas: { wajib: 4, lulus: 1 } })).toBe("Menunggu QC, 1 dari 4 roll lulus");
  expect(so("confirmed", { status: "failed" })).toContain("tidak lolos QC");
  expect(so("confirmed", { status: "passed" })).toBeUndefined();
  expect(so("pending", { status: "required" })).toBeUndefined();
  expect(so("cancelled", { status: "required" })).toBeUndefined();
  expect(kabarQcPesanan({ status: "confirmed" })).toBeNull();
});

test("kalimat untuk sales dan gudang: belum ada petugas, belum ada barang, sudah lulus", async () => {
  expect(kalimatQc({ ...K, spk: [{ number: "INS-9" }] })).toContain("Belum ada petugas QC yang mengambilnya.");
  expect(kalimatQc({ ...K, ringkas: { total: 0 }, spk: [] })).toContain("begitu barangnya ada di gudang");
  expect(kalimatQcGudang({ ...K, spk: [{ number: "INS-9" }] })).toBe("Sales minta semua roll diperiksa dulu: 1 dari 2 roll lulus. Belum ada petugas QC yang mengambil INS-9. Roll yang sudah lulus boleh dimuat, sisanya menunggu hasil.");
  expect(kalimatQcGudang({ ...K, status: "passed" })).toContain("boleh dimuat");
  await pasang(<><QcTugas task={{ id: "t3", qc: { status: "required", ringkas: { wajib: 4, lulus: 3 } } }} /></>);
  expect(document.querySelector('[data-testid="qc-tugas-t3"]').textContent).toBe("QC 3 dari 4 roll lulus");
  await pasang(<><QcTugas task={{ id: "t1", qc: { status: "required" } }} /><QcTugas task={{ id: "t2", qc: { status: "passed" } }} /></>);
  expect(q("qc-tugas-t1").textContent).toContain("Menunggu QC"); expect(q("qc-tugas-t2")).toBeNull();
});

test("tombol kirim: QC menahan seluruh muatan; per barang hanya bila rollnya sendiri belum lulus", () => {
  const cek = (qc) => ({ rolls: [{ id: "r1", roll_no: "RL-1", task_id: "t1" }, { id: "r2", roll_no: "RL-2", task_id: "t2" }], ditolak: [], untagged_rolls: [], qc });
  const qc = { sebab: "Roll RL-2 belum lulus QC yang diminta sales.", semua: true, per: { r1: "lulus", r2: "belum" } };
  expect(sebabBelumBolehKirim({ task: { id: "t1" }, cekMuat: cek(qc) })).toBe(qc.sebab);
  expect(sebabBelumBolehKirim({ task: { id: "t1" }, cekMuat: cek(qc), satuTugas: true })).toBe("");
  expect(sebabBelumBolehKirim({ task: { id: "t2" }, cekMuat: cek(qc), satuTugas: true })).toContain("RL-2");
  expect(sebabBelumBolehKirim({ task: { id: "t1" }, cekMuat: cek({ ...qc, semua: false }), satuTugas: true })).toBe(qc.sebab);   // contoh mewakili semuanya
  expect(sebabBelumBolehKirim({ task: { id: "t1" }, cekMuat: cek(null) })).toBe("");
});

const DOC = { id: "i1", number: "INS-9", kind: "sales_order", status: "in_progress", lines: [
  { id: "l1", roll_id: "r1", roll_no: "RL-1", qc_at: "x", decision: "terima" }, { id: "l2", roll_id: "r2", roll_no: "RL-2", qc_at: "x", decision: "tolak", qc_remark: "garis lusi putus" }] };
test("petugas QC boleh mengirim hasil pesanan sendiri; jenis lain tetap menunggu yang memutus", () => {
  const meta = { can_qc: true }; const a = aturanSpk(DOC, meta);
  expect(a.isPesanan && a.perRoll && a.canDecide).toBe(true);
  expect(aturanSpk({ ...DOC, kind: "po_receipt" }, meta).canDecide).toBe(false);
});

test("hasil dikirim sekali dengan kalimat akibatnya; yang tidak lolos wajib beralasan", async () => {
  expect(kalimatHasil(DOC.lines)).toBe("1 roll lolos. 1 roll tidak lolos (RL-2): ditahan, dan gantinya dicarikan lalu ikut diperiksa.");
  expect(kalimatHasil([{ id: "l3", roll_no: "RL-3" }])).toBe("1 roll belum diperiksa: RL-3.");
  expect(alasanKurang("tolak", "sobek", 15)).toContain("minimal 15 huruf"); expect(alasanKurang("tolak", "garis lusi putus panjang", 15)).toBe(""); expect(alasanKurang("terima", "", 15)).toBe("");
  mockYa.mockResolvedValue(false); expect(await kirimHasilPesanan(DOC)).toBeNull(); expect(mockPost).not.toHaveBeenCalled();
  mockYa.mockResolvedValue(true); mockPost.mockResolvedValue({ data: { ...DOC, status: "done" } });
  expect((await kirimHasilPesanan(DOC)).status).toBe("done");
  expect(mockPost.mock.calls[0][0]).toBe("/api/inspections/i1/finish"); expect(mockPost.mock.calls[0][1]).toMatchObject({ decision: "terima_sebagian" });
});

test("tabel SPK pesanan: satu tombol periksa per roll dan hasil dengan alasannya, tanpa kolom warna dan handfeel", async () => {
  const lines = [...DOC.lines, { id: "l3", roll_id: "r3", roll_no: "RL-3" }];
  await pasang(<InspectionLinesTable doc={{ ...DOC, lines }} lines={lines} open isPesanan canQc canInspectAll onOpenLine={() => {}} onRelease={() => {}} onReject={() => {}} />);
  expect(q("ins-line-hasil-l1").textContent).toContain("Lolos"); expect(q("ins-line-hasil-l2").textContent).toContain("Tidak lolos"); expect(host.textContent).toContain("garis lusi putus");
  expect(q("ins-line-qc-l3").textContent).toBe("Periksa"); expect(q("ins-line-inspect-l3")).toBeNull(); expect(host.textContent).not.toContain("Handfeel");
});
