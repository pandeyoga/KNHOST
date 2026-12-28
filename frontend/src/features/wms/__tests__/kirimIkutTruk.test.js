// PP-03, tinjauan kedua — pilihan truk/ekspedisi/diambil pelanggan, ikut perjalanan truk yang sama, jatah truk, cetak sesudah kirim, dan izin.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KirimMuatan from "../muat/KirimMuatan";
import MintaIzin, { izinkanDariNotif } from "../muat/MintaIzin";
import TrukKirim from "../muat/TrukKirim";
import { jumlahKelompok, perjalananTruk } from "../muat/muatTruk";
import { resetDocTypesCache } from "../../documents/docTypesAccess";
import NotificationCenter from "../../../components/NotificationCenter";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockAlasan = jest.fn(); const mockCetak = jest.fn(); const mockUnduh = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../services/confirmService", () => ({ ...jest.requireActual("../../../services/confirmService"), askReason: (...a) => mockAlasan(...a) }));
jest.mock("../../documents/cetakDokumen", () => ({ cetakPdf: (...a) => mockCetak(...a), unduhPdf: (...a) => mockUnduh(...a) }));
jest.mock("../../documents/WhatsAppModal", () => () => null);
jest.mock("../../documents/ESignModal", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };   // eslint-disable-line no-await-in-loop
const pasang = async (ui) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); await act(async () => { root.render(ui); }); await tunggu(); };
const lepas = async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => { resetDocTypesCache(); [mockGet, mockPost, mockAlasan, mockCetak, mockUnduh].forEach((m) => m.mockReset()); window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  setAccessContext({ role: "gudang_uji", permissions: { wms: ["*"], logistics: ["*"] } }); });
afterEach(async () => { await lepas(); setAccessContext(null); });

const R = (n) => ({ id: `r${n}`, roll_no: `RL-${n}`, product_id: "a", panjang: 50, satuan: "yard", lot: "" });
const TERAKHIR = { mode: "own_fleet", vehicle_id: "", vehicle_plate: "B 9123 KNT", driver_user_id: "", driver_name: "Pak Kurniawan", halangan: "" };
const JLN = { id: "p316", number: "JLN-00316", vehicle_plate: "B 9123 KNT", driver_user_id: "", driver_name: "Pak Kurniawan", pesanan: 1, pesanan_ini: false };
const ST = { sumber: "semua", perjalanan_id: "", rencana_id: "rk1", truk: [], rolls: [R(1), R(2)], calon: [], centang: ["r1", "r2"], jatah: {}, sj_terbit: [], untagged_rolls: [], ditolak: [], roll_susulan: [], perlu_truk: true,
  susun: { terakhir: TERAKHIR, kurir: { jenis: "armada" }, tanggal: "2026-12-28", hari_ini: "2026-12-28", kabar: null, perjalanan: [JLN] } };
const TUGAS = { id: "t1", order_id: "so1", order_number: "SO-1", warehouse_id: "w1", product_id: "a", product_name: "Kain A", unit: "yard", quantity: 100, picked_qty: 100, shipped_qty: 0, status: "packing" };
const LOGISTIK = { id: "u", permissions: { wms: ["*"], logistics: ["*"], document: ["*"], document_delivery: ["*"] } };
const jawab = (st) => mockGet.mockImplementation((url) => Promise.resolve({ headers: {}, data: /loading-check$/.test(url) ? st : /ekspedisi/.test(url) ? { items: [{ id: "e1", nama: "Indah Cargo", layanan: [] }] } : /doc-types/.test(url) ? [{ doc_type: "shipment", label: "Surat Jalan" }] : [] }));
const jendela = (x = {}) => <KirimMuatan task={TUGAS} user={LOGISTIK} namaBarang={{ a: "Kain A" }} onClose={() => {}} {...x} />;

test("jumlah di kepala barang: jatah truk ditulis terpisah dari yang tercentang", () => {
  const k = (x) => ({ rolls: [1, 2, 3, 4, 5].map(R), jumlah: 3, panjang: 270, satuan: "meter", jatah: undefined, ...x });
  expect(jumlahKelompok(k({ jatah: 270 }))).toBe("3 roll, 270 meter, sesuai jatah truk ini. 2 roll lain tidak ikut.");
  expect(jumlahKelompok(k({ jatah: 300 }))).toBe("3 roll, 270 meter, jatah truk ini 300 meter. 2 roll lain tidak ikut.");
  expect(jumlahKelompok(k({ jumlah: 5, panjang: 450 }))).toBe("5 roll, 450 meter.");
});

test("truk dan sopir yang sama: layar menyebut perjalanan yang diikuti sebelum ditekan, dan bisa diganti perjalanan baru", async () => {
  jawab(ST); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-9", qty: 100, unit: "yard", shipments: [{ id: "s1", rolls: [1, 2] }], surat_jalan: [{ perjalanan_id: "p316", perjalanan_nomor: "JLN-00316", ikut: 1, cara: "own_fleet" }], sisa: [] } });
  await pasang(jendela());
  expect(q("kirim-truk-ikut").textContent).toMatch(/^Ikut JLN-00316, 1 pesanan sudah di truk ini\.Buat perjalanan baru$/);
  await klik("kirim-truk-ikut-ganti"); expect(q("kirim-truk-ikut").textContent).toMatch(/Perjalanan baru.*sesudah JLN-00316 pulang/);
  await klik("kirim-truk-ikut-ganti"); await klik("dispatch-batch-t1");
  expect(mockPost.mock.calls[0][1].truk).toMatchObject({ mode: "own_fleet", vehicle_plate: "B 9123 KNT", ikut: "p316", baru: false });
  expect(q("kirim-berikutnya").textContent).toMatch(/Ikut perjalanan JLN-00316 bersama 1 pesanan lain/);
  await lepas(); mockPost.mockClear(); await pasang(jendela()); await klik("kirim-truk-ikut-ganti"); await klik("dispatch-batch-t1");
  expect(mockPost.mock.calls[0][1].truk).toMatchObject({ ikut: "", baru: true });
});

test("plat ditulis lain tetap truk yang sama; sopir lain disebut, bukan diikuti", () => {
  const i = { mode: "own_fleet", vehicle_plate: "b9123knt", driver_name: " pak  kurniawan" };
  expect(perjalananTruk(ST, i).sama.id).toBe("p316"); expect(perjalananTruk(ST, { ...i, driver_name: "Pak Lain" })).toEqual({ sopirLain: JLN });
  expect(perjalananTruk(ST, { ...i, vehicle_plate: "" })).toEqual({}); expect(perjalananTruk(ST, { ...i, mode: "expedition" })).toEqual({});
});

test("pilihan pertama: ekspedisi tidak meminta truk atau sopir, diambil pelanggan tidak meminta apa pun", async () => {
  jawab(ST); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-9", shipments: [], surat_jalan: [], sisa: [] } }); await pasang(jendela());
  expect([...q("kirim-truk-cara").querySelectorAll("label")].map((x) => x.textContent)).toEqual(["Truk sendiri", "Ekspedisi", "Diambil pelanggan"]); expect(q("kirim-truk-cara-own_fleet").checked).toBe(true);
  await klik("kirim-truk-cara-expedition"); expect(q("kirim-truk-plat")).toBeNull(); expect(q("kirim-truk-nama-sopir")).toBeNull(); expect(q("dispatch-batch-t1").disabled).toBe(true); expect(q("kirim-sebab").textContent).toMatch(/Pilih ekspedisinya/);
  expect(q("kirim-truk-beda").textContent).toMatch(/Sales merencanakannya truk sendiri/);
  await klik("kirim-truk-cara-diambil"); expect(q("kirim-truk-terpilih")).toBeNull(); expect(q("kirim-truk-ikut")).toBeNull(); expect(q("dispatch-batch-t1").disabled).toBe(false);
  await klik("dispatch-batch-t1"); expect(mockPost.mock.calls[0][1].truk).toMatchObject({ mode: "diambil", vehicle_plate: "", ikut: "" });
});

test("rencana sales diambil pelanggan: langsung bisa dikirim, juga tanpa wewenang logistik", async () => {
  jawab({ ...ST, perlu_truk: false, susun: { ...ST.susun, kurir: { jenis: "kurir_pelanggan" } } }); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-9", shipments: [], surat_jalan: [], sisa: [] } });
  await pasang(jendela({ user: { id: "g", permissions: { wms: ["*"] } } }));
  expect(q("kirim-truk-diambil")).not.toBeNull(); expect(q("kirim-truk-cara")).toBeNull(); expect(q("dispatch-batch-t1").disabled).toBe(false);
  await klik("dispatch-batch-t1"); expect(mockPost.mock.calls[0][1]).toEqual({ roll_ids: ["r1", "r2"] });
});

test("HP dengan beberapa truk: sopir di baris pertama; plat, nomor, dan tanggal di baris kedua", async () => {
  const pilih = jest.fn(); const t = (n, x) => ({ perjalanan_id: `p${n}`, number: `JLN-0014${n}`, armada: "", plat: "B 9123 KNT", pengemudi: "Pak Kurniawan Hidayat", tanggal: "2026-12-28", ...x });
  await pasang(<TrukKirim hp st={{ ...ST, susun: null, perlu_truk: false, truk: [t(8), t(9, { pengemudi: "Pak Asep Sunandar", plat: "D 8451 XY" })], perjalanan_id: "p8" }} isian={{}} setIsian={() => {}} orderId="so1" lingkup={{}} user={LOGISTIK} onTruk={pilih} />);
  const baris = [...q("kirim-truk-daftar").querySelectorAll("label")];
  expect(baris.map((b) => [...b.querySelectorAll("b, span span")].map((x) => x.textContent))).toEqual([["Pak Kurniawan Hidayat", "B 9123 KNT, JLN-00148, 28 Des 2026"], ["Pak Asep Sunandar", "D 8451 XY, JLN-00149, 28 Des 2026"]]);
  await act(async () => { baris[1].querySelector("input").click(); }); expect(pilih).toHaveBeenCalledWith("p9");
});

test("sesudah Kirim: satu jendela, Cetak surat jalan paling utama, Unduh dan Kirim WhatsApp bertulisan", async () => {
  jawab(ST); mockPost.mockResolvedValue({ data: { shipment_no: "SJ-9", qty: 100, unit: "yard", shipments: [{ id: "s1", entity_id: "ent_ksc", rolls: [1, 2] }], surat_jalan: [{ perjalanan_id: "p9", perjalanan_nomor: "JLN-9", ikut: 0 }], sisa: [] } });
  const selesai = jest.fn(); await pasang(jendela({ onSelesai: selesai })); await klik("dispatch-batch-t1");
  expect(document.querySelectorAll("[role=dialog]")).toHaveLength(1); expect(q("kirim-isi-surat").textContent).toBe("2 roll, 100 yard");
  const baris = [...q("doc-actions-shipment").querySelectorAll("button")]; expect(baris.map((b) => b.textContent)).toEqual(["Cetak surat jalan", "Unduh", "Kirim WhatsApp"]); expect(baris[0].className).toMatch(/primary-button/);
  expect(document.querySelectorAll("[role=dialog] .primary-button")).toHaveLength(1);
  mockCetak.mockResolvedValue("unduh"); await klik("doc-act-print"); expect(mockCetak.mock.calls[0][0]).toMatchObject({ doc_type: "shipment", source_id: "s1" }); expect(q("doc-act-print-unduh").textContent).toMatch(/sudah terunduh/);
  await klik("kirim-tutup"); expect(selesai).toHaveBeenCalledTimes(1);
});

test("roll tanpa tag tanpa orang berizin: izinnya diminta dengan daftar rollnya, lalu layarnya menunggu", async () => {
  mockPost.mockResolvedValue({ data: {} }); const segar = jest.fn(); const p = { orderId: "so1", lingkup: { warehouse_id: "w1" }, rolls: [R(1), R(2)], onBerubah: segar };
  await pasang(<MintaIzin st={ST} {...p} />); expect(q("minta-izin-tombol").textContent).toBe("Minta izin kirim"); await klik("minta-izin-tombol");
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so1/loading-check/minta-izin", { warehouse_id: "w1", rencana_id: "rk1", perjalanan_id: "", roll_ids: ["r1", "r2"] }); expect(segar).toHaveBeenCalled();
  await lepas(); const m = { pada: "2026-12-28T07:05:00+00:00", oleh: "Eko", penerima: 2, rolls: [R(1), R(2)] };
  await pasang(<MintaIzin st={{ ...ST, minta_izin: m }} {...p} />); expect(q("minta-izin-terkirim").textContent).toMatch(/Izin sudah diminta.*2 roll: RL-1, RL-2/); expect(q("minta-izin-tombol").textContent).toBe("Ingatkan lagi");
  await lepas(); await pasang(<MintaIzin st={{ ...ST, minta_izin: { ...m, penerima: 0 } }} {...p} />); expect(q("minta-izin-terkirim").textContent).toMatch(/Belum ada akun yang berwenang/);
});

test("lonceng: Beri izin hanya untuk yang berwenang, menanyakan alasan, dan mengizinkan roll yang disebut saja", async () => {
  const n = { id: "n1", type: "izin_muat", title: "Izin kirim diminta: SO-1", body: "RL-1", action_type: "izin_muat", action_id: "so1:w1:rk1:", read: false, recipient_user: "u" };
  const setuju = jest.fn(); await pasang(<NotificationCenter notifications={[n]} unreadCount={1} currentUserPermissions={{ wms: ["view", "approve"] }} onApprove={setuju} />);
  await klik("notif-bell"); expect(q("notif-approve-n1").textContent).toBe("Beri izin"); await klik("notif-approve-n1"); expect(setuju).toHaveBeenCalledWith(n);
  await lepas(); await pasang(<NotificationCenter notifications={[n]} unreadCount={1} currentUserPermissions={{ wms: ["view", "update"] }} onApprove={setuju} />); await klik("notif-bell"); expect(q("notif-approve-n1")).toBeNull();
  jawab({ ...ST, untagged_rolls: ["RL-1"], minta_izin: { oleh: "Eko", rolls: [R(1)] } }); mockAlasan.mockResolvedValue("labelnya menyusul"); mockPost.mockResolvedValue({ data: {} });
  expect(await izinkanDariNotif(n)).toMatch(/1 roll diizinkan kirim/); expect(mockAlasan.mock.calls[0][0].message).toMatch(/RL-1.*1 di antaranya belum bertag.*Diminta Eko/);
  expect(mockPost).toHaveBeenCalledWith("/api/outbound/so/so1/loading-check/override", { reason: "labelnya menyusul", warehouse_id: "w1", rencana_id: "rk1", roll_ids: ["r1"] });
  jawab({ ...ST, minta_izin: null }); mockPost.mockClear(); expect(await izinkanDariNotif(n)).toMatch(/sudah diputus/); expect(mockPost).not.toHaveBeenCalled();
});
