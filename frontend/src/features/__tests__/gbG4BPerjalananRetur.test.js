// G4-B — barang retur sekarang di mana: satu kartu posisi, satu linimasa, kolom dan saringan "Posisi" di kedua daftar retur,
// layar HP yang memakai komponen yang sama, dan obrolan dokumen di layar kiriman, perjalanan, serta ongkir.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PosisiRetur from "../../components/PosisiRetur";
import ReturnTimeline from "../../components/ReturnTimeline";
import DeliveryDetailModal from "../logistics/DeliveryDetailModal";
import OngkirRinci from "../logistics/rencana/OngkirRinci";
import PerjalananRinci from "../logistics/rencana/PerjalananRinci";
import JemputSopir from "../mobile/sopir/JemputSopir";
import PerjalananSopir, { DaftarPerjalanan, usePerjalananSaya } from "../mobile/sopir/PerjalananSopir";
import { notifDocTarget } from "../notifications/notifDocTarget";
import PurchaseReturns from "../purchasing/PurchaseReturns";
import SalesReturns from "../sales/SalesReturns";
import { MobileReturns } from "../sales/mobile/MobileSalesNative";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {}, setAuthToken: () => {}, setActiveEntity: () => {}, rememberDocEntities: () => {}, docEntityOf: () => "",
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>);
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../kerja/Obrolan", () => (p) => <i data-testid={`obrolan-${p.tipe}-${p.id}`} />);
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../../components/ExportMenu", () => (p) => <i data-testid={`${p.testId}-uji`} data-tolak={p.unsupported || ""} data-kolom={(p.columns || []).map((c) => c.header).join("|")} />);
jest.mock("../../components/LineFilter", () => () => null);
jest.mock("../logistics/DeliveryPhoto", () => () => null);
jest.mock("../logistics/PositionMap", () => () => null);
jest.mock("../logistics/ManifestPanel", () => () => null);
const axios = require("../../services/apiClient").default;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ").trim() || "";
const tunggu = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const pilih = async (id, v) => {
  await act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("change", { bubbles: true })); });
  await tunggu(20);
};
let root; let jawab = {}; let diminta = [];
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); }); await tunggu(20);
};
beforeEach(() => {
  jest.clearAllMocks(); jawab = {}; diminta = [];
  axios.get.mockImplementation((url, c) => {
    diminta.push([url, c?.params || {}]);
    const v = jawab[url];
    if (v instanceof Error) return Promise.reject(v);
    return Promise.resolve({ data: v ?? [], headers: {} });
  });
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

const POSISI = { kunci: "jalan", label: "Di perjalanan", teks: "Dibawa sopir Asep ke Gudang Rancamalang", pemegang: "Asep, D 1 AB", sejak: "2030-01-02T03:00:00+00:00", tujuan: "Gudang Rancamalang",
  tiba: { tanggal: "2030-01-03", dasar: "rencana", lewat_hari: 0 }, langkah: [{ teks: "Terima barangnya di gudang", oleh: "Gudang Rancamalang", jalur: "barang" }], pecah: [{ teks: "Di Gudang Woven", roll: 1 }, { teks: "Dibawa sopir", roll: 2 }] };
const LINIMASA = { posisi: POSISI, tahap: [
  { kunci: "diajukan", label: "Diajukan", keadaan: "selesai", pada: "2030-01-01T03:00:00+00:00", oleh: "Rina", catatan: "" },
  { kunci: "dibawa", label: "Dijemput sopir", keadaan: "sekarang", pada: "", oleh: "", catatan: "2 dari 3 roll" },
  { kunci: "tiba", label: "Tiba di gudang", keadaan: "nanti", pada: "", oleh: "", catatan: "" }],
  events: [{ tahap: "diajukan", lane: "approval", title: "Retur diajukan", at: "2030-01-01T03:00:00+00:00", by: "Rina" }, { tahap: "dibawa", lane: "inbound", title: "Dibawa sopir", doc_no: "JLN-1", at: "2030-01-02T03:00:00+00:00", by: "Asep", detail: "Roll R-1" }] };

test("kartu posisi: di mana, siapa pemegangnya, kapan tiba, siapa berikutnya", async () => {
  await pasang(<PosisiRetur posisi={POSISI} />);
  expect(teks("posisi-retur-teks")).toBe("Dibawa sopir Asep ke Gudang Rancamalang");
  expect(teks("posisi-retur-tiba")).toMatch(/^Kira-kira tiba 0?3 Jan 2030/);
  expect(teks("posisi-retur-langkah")).toBe("Berikutnya: Terima barangnya di gudang (Gudang Rancamalang)");
  expect(teks("posisi-retur-pecah")).toBe("1 roll di Gudang Woven, 2 roll dibawa sopir");
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(<PosisiRetur posisi={{ ...POSISI, tiba: { tanggal: "2030-01-01", lewat_hari: 2 } }} />);
  expect(teks("posisi-retur-tiba")).toMatch(/^Terlambat 2 hari, seharusnya 0?1 Jan 2030/);
});

test("linimasa: langkah dan kejadian dari server; di HP kejadiannya dibuka lewat tombol", async () => {
  jawab["/api/sales-returns/r1/timeline"] = LINIMASA;
  await pasang(<ReturnTimeline ret={{ id: "r1" }} />);
  expect([...document.querySelectorAll('[data-testid^="return-timeline-step-"]')].map((x) => [x.dataset.testid.slice(21), x.dataset.keadaan])).toEqual([["diajukan", "selesai"], ["dibawa", "sekarang"], ["tiba", "nanti"]]);
  expect(teks("return-timeline-step-dibawa")).toMatch(/Dijemput sopir.*Sedang ditunggu, 2 dari 3 roll.*Dibawa sopir JLN-1.*Asep.*Roll R-1/);
  expect(q("posisi-retur")).not.toBeNull();
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(<ReturnTimeline ret={{ id: "r1" }} ringkas posisi={false} />);
  expect(q("posisi-retur")).toBeNull(); expect(q("return-timeline-event-dibawa")).toBeNull();
  await klik("return-timeline-rinci");
  expect(q("return-timeline-event-dibawa")).not.toBeNull();
});

test("linimasa ringkas: waktu dan penerima di gudang pertama ditulis sebelum gudang berikutnya", async () => {
  jawab["/api/sales-returns/r1/timeline"] = { ...LINIMASA, events: [], tahap: [{ kunci: "tiba", label: "Tiba di Jakarta", keadaan: "selesai", pada: "2030-01-02T03:00:00+00:00", oleh: "Eko", catatan: "lalu tiba di Rancamalang" }] };
  await pasang(<ReturnTimeline ret={{ id: "r1" }} ringkas posisi={false} />);
  expect(teks("return-timeline-step-tiba")).toMatch(/^Tiba di Jakarta.*Eko.*lalu tiba di Rancamalang$/i);
});

test("linimasa retur ke pemasok memakai komponen yang sama; gagal dimuat bisa dicoba lagi", async () => {
  jawab["/api/purchase-returns/p1/timeline"] = new Error("putus");
  await pasang(<ReturnTimeline ret={{ id: "p1" }} jenis="beli" />);
  expect(q("return-timeline-error")).not.toBeNull();
  jawab["/api/purchase-returns/p1/timeline"] = LINIMASA;
  await act(async () => { [...q("return-timeline-error").querySelectorAll("button")].find((b) => /coba lagi/i.test(b.textContent)).click(); }); await tunggu();
  expect(q("return-timeline-step-dibawa")).not.toBeNull();
});

const JUAL = { id: "r1", number: "SRET-1", status: "approved", flow: "qc2", goods_stage: "in_transit", customer_name: "Toko A", items: [], created_at: "2030-01-01T00:00:00", posisi: POSISI };

test("daftar retur jual: kolom Posisi dan saringannya dikerjakan server", async () => {
  jawab["/api/sales-returns"] = { items: [JUAL], total: 1, page: 1, page_size: 20 };
  await pasang(<SalesReturns currentUser={{ id: "u1", permissions: { sales_return: ["view"] } }} />);
  await tunggu(350);
  expect([...document.querySelectorAll("th")].map((x) => x.textContent)).toContain("Posisi");
  expect(teks("return-goods-r1")).toMatch(/Dibawa sopir Asep ke Gudang Rancamalang.*Kira-kira tiba/);
  await pilih("return-position-filter", "jalan"); await tunggu(350);
  expect(diminta.filter(([u]) => u === "/api/sales-returns").pop()[1].posisi).toBe("jalan");
  expect(diminta.filter(([u]) => u === "/api/sales-returns/status-counts").pop()[1].posisi).toBe("jalan");
});

test("daftar retur ke pemasok: kolom Posisi dan saringannya", async () => {
  jawab["/api/purchase-returns"] = { items: [{ id: "p1", number: "PRT-1", status: "approved", items: [], posisi: { ...POSISI, teks: "Di perjalanan ke PT Benang" } }], total: 1, page: 1, page_size: 20 };
  await pasang(<PurchaseReturns currentUser={{ permissions: { purchase_return: ["view"] } }} selectedEntity="ent_ksc" />);
  await tunggu(350);
  expect(teks("pret-position-p1")).toMatch(/Di perjalanan ke PT Benang/);
  await pilih("pret-position-filter", "pemasok"); await tunggu(350);
  expect(diminta.filter(([u]) => u === "/api/purchase-returns").pop()[1].posisi).toBe("pemasok");
});

test("HP sales: posisi di kartu daftar, saringan, dan rincian dengan linimasa yang sama", async () => {
  jawab["/api/sales-returns"] = [JUAL]; jawab["/api/sales-returns/r1/timeline"] = LINIMASA;
  await pasang(<MobileReturns user={{ permissions: { sales_return: ["view"] } }} />);
  expect(teks("m-return-posisi-r1")).toMatch(/Dibawa sopir Asep/);
  await pilih("m-return-position-filter", "gudang");
  expect(diminta.filter(([u]) => u === "/api/sales-returns").pop()[1].posisi).toBe("gudang");
  await klik("m-return-r1"); await tunggu(20);
  expect(q("posisi-retur")).not.toBeNull(); expect(q("return-timeline-step-dibawa")).not.toBeNull();
});

test("HP sopir: titik jemput menyebut barangnya sedang di mana dan harus ke mana", async () => {
  await pasang(<JemputSopir perjalananId="pjl1" j={{ return_id: "r1", return_number: "SRET-1", status: "dibawa", customer_name: "Toko A", barang: [], posisi: POSISI }} onTutup={() => {}} />);
  expect(teks("posisi-retur-langkah")).toMatch(/Terima barangnya di gudang/);
});

test("HP sopir: retur yang masih dibawa tetap tampil sesudah semua tujuan didatangi, hilang sesudah gudang memindainya", async () => {
  const jalan = (posisi) => ({ id: "pjl9", number: "JLN-9", status: "selesai", tanggal: "2030-01-02", driver_user_id: "u1", photos: [], muatan: [], pengiriman: [], jumlah_jemput: 1,
    jemput: [{ return_id: "r1", return_number: "SRET-1", status: "dibawa", customer_name: "Toko A", barang: [], posisi }] });
  const Beranda = () => { const x = usePerjalananSaya({ id: "u1" }); return <DaftarPerjalanan muat={x.muat} jalan={x.jalan} onBuka={() => {}} />; };
  jawab["/api/logistics/perjalanan"] = { items: [jalan(POSISI)], total: 1 };
  jawab["/api/logistics/perjalanan/pjl9"] = jalan(POSISI);
  await pasang(<Beranda />);
  expect(teks("sopir-jalan-pjl9")).toMatch(/Bawa ke gudang/);
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(<PerjalananSopir id="pjl9" user={{ id: "u1" }} onTutup={() => {}} />);
  expect(teks("sopir-bawa-balik")).toMatch(/SRET-1.*Antar ke Gudang Rancamalang/);
  act(() => root.unmount()); document.body.innerHTML = "";
  const tiba = { ...POSISI, kunci: "gudang", teks: "Di Gudang Rancamalang" };
  jawab["/api/logistics/perjalanan"] = { items: [jalan(tiba)], total: 1 }; jawab["/api/logistics/perjalanan/pjl9"] = jalan(tiba);
  await pasang(<Beranda />);
  expect(q("sopir-jalan-pjl9")).toBeNull();
  act(() => root.unmount()); document.body.innerHTML = "";
  await pasang(<PerjalananSopir id="pjl9" user={{ id: "u1" }} onTutup={() => {}} />);
  expect(q("sopir-bawa-balik")).toBeNull(); expect(teks("sopir-retur-diterima")).toMatch(/SRET-1, Toko A: Di Gudang Rancamalang/);
});

test("linimasa: akun yang tidak boleh melihat returnya tidak diberi bilah galat", async () => {
  jawab["/api/sales-returns/r1/timeline"] = Object.assign(new Error("tidak boleh"), { response: { status: 403 } });
  await pasang(<ReturnTimeline ret={{ id: "r1" }} ringkas />);
  expect(q("return-timeline")).toBeNull(); expect(q("return-timeline-error")).toBeNull();
});

test("kabar perpindahan membuka returnya, bukan hanya daftarnya", () => {
  expect(notifDocTarget({ type: "posisi_retur", ref: "sret_9:dibawa" })?.link).toMatchObject({ view: "returns", focus_type: "sales_return", focus_id: "sret_9" });
  expect(notifDocTarget({ type: "posisi_retur", ref: "pret_9:dikirim#u1" })?.link).toMatchObject({ view: "purchase-returns", focus_type: "purchase_return", focus_id: "pret_9" });
});

test("obrolan dokumen terpasang di kiriman, perjalanan, dan ongkir", async () => {
  jawab["/api/logistics/perjalanan/pjl1"] = { id: "pjl1", number: "JLN-1", status: "berangkat", tanggal: "2030-01-02", mode: "own_fleet", muatan: [], photos: [], jemput: [{ return_id: "r1", return_number: "SRET-1", status: "dibawa", customer_name: "Toko A", barang: [], posisi: POSISI }] };
  await pasang(<PerjalananRinci id="pjl1" currentUser={{ permissions: {} }} onClose={() => {}} />);
  expect(q("obrolan-perjalanan_kirim-pjl1")).not.toBeNull();
  expect(teks("rinci-jemput-posisi-r1")).toMatch(/Dibawa sopir Asep/);
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/api/logistics/ongkir/okr1"] = { id: "okr1", status: "dicatat", mode: "own_fleet", sumber: { jenis: "perjalanan", id: "pjl1", number: "JLN-1" }, amount: 1000, rincian: [], bukti: [], tanggal: "2030-01-02" };
  await pasang(<OngkirRinci id="okr1" currentUser={{ permissions: {} }} onClose={() => {}} />);
  expect(q("obrolan-biaya_kirim-okr1")).not.toBeNull();
  act(() => root.unmount()); document.body.innerHTML = "";
  jawab["/api/logistics/deliveries/lg1"] = { id: "lg1", number: "DLV-1", status: "in_transit", mode: "own_fleet", customer_name: "Toko A", photos: [], positions: [], timeline: [], shipment_nos: [] };
  await pasang(<DeliveryDetailModal id="lg1" currentUser={{ permissions: {} }} onClose={() => {}} onChanged={() => {}} />);
  expect(q("obrolan-logistics_delivery-lg1")).not.toBeNull();
});
