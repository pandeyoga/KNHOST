// G3-B — aplikasi HP gudang: urutan barang masuk, ambil satu ketukan, layar dari menu, keputusan di Meja, jumlah di menu.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import MobileWarehouseApp from "../../MobileWarehouseApp";
import { LAYAR_HP, layarHpUntuk } from "../../layarHp";
import { setAccessContext } from "../../../../config/roles";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";
import { pengambilTerakhir } from "../Keluar";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../sales/mobile/MobilePwa", () => ({ MobilePushBanner: () => null, MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: async () => "sudah dicek", askConfirm: async () => true, askChoice: async () => "" }));
jest.mock("../../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../../../components/ProductSelect", () => ({ onSelect, triggerTestId }) => <button data-testid={triggerTestId} onClick={() => onSelect({ id: "p1" })} />);
jest.mock("../../pindai/tanda", () => ({ tandaPindai: () => {} }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const IZIN = { wms: ["*"], goods_receipt: ["view", "create", "count"], transfer: ["view", "create"], inventory: ["view", "cycle_count"], logistics: ["view"], sales_return: ["view"], task: ["view"], bs: ["view"], order: ["view"] };
const staf = { id: "u1", name: "Sari", role: "warehouse", permissions: IZIN, allowed_entity_ids: ["ent_ksc"], view_resources: null };
const admin = { ...staf, id: "u2", name: "Hendra", role: "warehouse_admin", permissions: { ...IZIN, transfer: ["*"], inventory: ["*"], inspection: ["*"], approval: ["view"] } };
const MASUK = [
  { id: "t_qc", flow_type: "inbound", status: "qc_pending", product_name: "Katun QC", expected_qty: 10, received_qty: 10, unit: "yard" },
  { id: "t_nanti", flow_type: "inbound", status: "waiting_goods", product_name: "Voile", expected_qty: 90, received_qty: 0, unit: "yard", tanggal_datang: "2026-12-30" },
  { id: "t_terima", flow_type: "inbound", status: "waiting_goods", product_name: "Rayon", po_number: "PO-51", expected_qty: 240, received_qty: 0, unit: "yard", tanggal_datang: "2026-12-20" }];
const PL = { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1", order_number: "SO-107", customer_name: "Toko Sinar", status: "belum_diambil", status_label: "Belum diambil", cara: "kirim", tanggal: "",
  roll: { total: 2, diambil: 0, dibawa: 0, tiba: 0 }, jumlah: [], menunggu_lain: [], task_ids: ["k1"], tahan: null };
const JALUR = { cara: "transit", transit_nama: "Gudang Transit" };
const rinci = (sudah = []) => ({ ...PL, gudang: "Gudang Woven", jalur: JALUR, barang: [], bawaan: [], tanpa_roll: [], qc: {}, roll: { ...PL.roll, diambil: sudah.length }, aksi: { bawa: { boleh: sudah.length > 0, sebab: "", roll: sudah.length, roll_ids: sudah } },
  rolls: [["r1", "RL-1", "A-02"], ["r2", "RL-2", "A-01"]].map(([roll_id, roll_no, bin]) => ({ roll_id, roll_no, bin, task_id: "k1", product_name: "Denim", panjang: 50, satuan: "yard", keadaan: sudah.includes(roll_id) ? "diambil" : "belum_diambil" })) });
let jawab;
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/"); Element.prototype.scrollTo = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  jawab = { "/api/wms/hp/ringkas": { jumlah: { inbound: 2, outbound: 1, transfer: 3, opname: 1 } }, "/api/picking-list": { gudang: [{ warehouse_id: "w1", gudang: "Gudang Woven", jalur: JALUR, picking_list: [PL] }] }, "/api/picking-list/w1/so1/rk1": rinci() };
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url, c) => {
    if (url === "/api/wms/tasks") return Promise.resolve({ data: c?.params?.jenis === "inbound" ? MASUK : [], headers: {} });
    return Promise.resolve({ data: jawab[url] ?? [], headers: {} });
  });
});
let host; let root;
const pasang = async (user, props = {}) => {
  setAccessContext(user); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<EntityScopeProvider entities={props.entities}><MobileWarehouseApp user={user} entities={[]} {...props} /></EntityScopeProvider>); }); await tunggu();
};
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ") || "";

test("tab dari izin: staf Masuk, Keluar, Pindai, Stok; admin mendapat Meja di depan", async () => {
  await pasang(staf); expect([...document.querySelectorAll('[data-testid^="mobile-tab-btn-"]')].map((b) => b.dataset.testid).filter((id) => !id.endsWith("-badge"))).toEqual(["mobile-tab-btn-inbound", "mobile-tab-btn-outbound", "mobile-tab-btn-scan", "mobile-tab-btn-stok", "mobile-tab-btn-more"]);
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  await pasang(admin); expect(q("hp-meja-gudang")).not.toBeNull(); expect(q("mobile-tab-btn-meja-gudang")).not.toBeNull();
});

test("Masuk: yang harus diterima lebih dulu, urut tanggal datang; yang menunggu pemeriksa mutu tidak ikut", async () => {
  await pasang(staf);
  expect([...document.querySelectorAll('[data-testid="mw-task-list-inbound"] > article')].map((a) => a.dataset.testid)).toEqual(["mw-task-t_terima", "mw-task-t_nanti"]);
  expect(teks("mw-task-kemajuan-t_terima")).toContain("0 dari 240 yard");
  await klik("hp-masuk-bagian-tunggu"); expect(q("mw-task-t_qc")).not.toBeNull(); expect(q("mw-task-t_terima")).toBeNull();
});

test("Keluar: satu ketukan mencatat roll dan barisnya langsung bertanda; ketukan kedua tidak mengirim lagi", async () => {
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push([c.url, c.params]); jawab["/api/picking-list/w1/so1/rk1"] = rinci(["r2"]); return { data: {}, status: 200, statusText: "OK", headers: {}, config: c }; };
  await pasang(staf, { initialTab: "outbound" }); await klik("hp-pl-w1-so1-buka");
  const baris = () => [...document.querySelectorAll('[data-testid^="hp-ambil-roll-RL"]')].map((b) => `${b.dataset.testid.slice(14)}:${b.dataset.tanda}`);
  expect(baris()).toEqual(["RL-2:belum", "RL-1:belum"]);   // urut rak
  await klik("hp-ambil-roll-RL-2");
  expect(kirim).toEqual([["/api/outbound/tasks/k1/scan-pick", { roll_id: "RL-2" }]]);
  expect(baris()).toEqual(["RL-2:sudah", "RL-1:belum"]); expect(q("hp-ambil-roll-RL-2").disabled).toBe(true);
  expect(teks("hp-ambil-bawa")).toBe("Bawa 1 roll ke Transit");
});

test("petugas yang hanya bekerja di Transit: tab Keluar diganti Pengiriman, dengan jumlahnya", async () => {
  jawab["/api/wms/hp/ringkas"] = { jumlah: { inbound: 2, outbound: 0, pengiriman: 3 }, di_transit: true };
  await pasang(staf);
  expect([...document.querySelectorAll('[data-testid^="mobile-tab-btn-"]')].map((b) => b.dataset.testid).filter((id) => !id.endsWith("-badge"))).toEqual(["mobile-tab-btn-inbound", "mobile-tab-btn-pengiriman", "mobile-tab-btn-scan", "mobile-tab-btn-stok", "mobile-tab-btn-more"]);
  expect(teks("mobile-tab-btn-pengiriman-badge")).toContain("3");
});

test("gudang yang mengirim langsung: petugasnya juga memuat, jadi Pengiriman di bilah bawah dan Stok di Lainnya; bila salah satu gudangnya lewat Transit tetap seperti biasa", async () => {
  const petugas = { ...staf, permissions: { ...IZIN, warehouse: ["view"], product: ["view"] } };
  const tab = () => [...document.querySelectorAll('[data-testid^="mobile-tab-btn-"]')].map((b) => b.dataset.testid.slice(15)).filter((id) => !id.endsWith("-badge"));
  jawab["/api/warehouses"] = [{ id: "w5", jalur_kirim_efektif: { cara: "langsung" } }, { id: "w1", jalur_kirim_efektif: { cara: "transit" } }];
  jawab["/api/location-scope"] = { warehouse_ids: ["w5"] };
  await pasang(petugas); expect(tab()).toEqual(["inbound", "outbound", "scan", "pengiriman", "more"]);
  await klik("mobile-tab-btn-more"); expect(q("hp-menu-stok")).not.toBeNull(); expect(q("hp-menu-pengiriman")).toBeNull();
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  jawab["/api/location-scope"] = { warehouse_ids: ["w5", "w1"] }; await pasang(petugas); expect(tab()).toEqual(["inbound", "outbound", "scan", "stok", "more"]);
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  jawab["/api/location-scope"] = { warehouse_ids: null }; await pasang(petugas); expect(tab()).toEqual(["inbound", "outbound", "scan", "stok", "more"]);      // akun tanpa batas gudang
});

test("lencana angka di tab Masuk dan Keluar mengikuti jumlah pekerjaan dari server", async () => {
  await pasang(staf); expect(teks("mobile-tab-btn-inbound-badge")).toContain("2"); expect(teks("mobile-tab-btn-outbound-badge")).toContain("1");
});

test("notifikasi: pesanan membuka Barang keluar disaring nomornya; transfer membuka transfernya", async () => {
  const kabar = [{ id: "n1", title: "Kirim pesanan", link: "operations", doc: { ref_type: "sales_order", ref_id: "so1", number: "SO-107" } },
    { id: "n2", title: "Transfer menunggu", link: "operations", doc: { ref_type: "warehouse_transfer", ref_id: "tr1", number: "TRF-1" } }];
  jawab["/api/transfers/tr1"] = { id: "tr1", code: "TRF-1", status: "dispatched", items: [], rolls: [] };
  await pasang(staf, { notifications: kabar, unreadCount: 2 });
  await klik("mobile-notif-btn"); await klik("mobile-notif-n1");
  expect(teks("mobile-appbar-title")).toBe("Barang keluar"); expect(q("hp-keluar-cari").value).toBe("SO-107"); expect(q("hp-pl-w1-so1")).not.toBeNull();
  await klik("mobile-notif-btn"); await klik("mobile-notif-n2");
  expect(mockGet.mock.calls.some(([u]) => u === "/api/transfers/tr1")).toBe(true);
});

test("Lainnya: Tugas saya dan Absen di atas, jumlah pekerjaan di kanan, Meja Saya tidak lagi menu sendiri", async () => {
  await pasang(staf, { initialTab: "more", onOpenFull: jest.fn() });
  expect([...q("hp-menu-atas").querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Tugas saya", "Absen dan profil"]);
  if (q("hp-menu-transfer")) expect(teks("hp-menu-transfer-jumlah")).toBe("3");
  expect(q("mobile-full-my-desk")).toBeNull(); expect(q("mobile-full-todo-tasks")).toBeNull();
  const isi = q("mobile-account-menu"); const posisi = (id) => [...isi.querySelectorAll("[data-testid]")].findIndex((e) => e.dataset.testid === id);
  expect(posisi("mobile-account-profile")).toBeGreaterThan(posisi("hp-menu-atas"));   // akun paling bawah
});

test("menu komputer yang punya layar HP dibuka di aplikasi HP; tampilan lengkapnya tetap ada pintunya", async () => {
  setAccessContext(staf);
  expect(layarHpUntuk(staf, "operations", "transfer")?.id).toBe("transfer"); expect(layarHpUntuk(staf, "operations", "opname")?.id).toBe("opname");
  expect(layarHpUntuk({ ...staf, role: "sales" }, "operations", "transfer")).toBeNull();
  expect(new Set(LAYAR_HP.map((l) => `${l.app}:${l.id}`)).size).toBe(LAYAR_HP.length);
  const onOpenFull = jest.fn(); await pasang(staf, { initialTab: "transfer", onOpenFull });
  expect(teks("mobile-appbar-title")).toBe("Transfer gudang"); expect(q("mobile-sub-back")).not.toBeNull(); expect(onOpenFull).not.toHaveBeenCalled();
});

const ketikAlasan = (id, v) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(q(id)), "value").set.call(q(id), v);
  q(id).dispatchEvent(new Event("input", { bubbles: true }));
});

test("Meja Gudang: transfer, opname, dan barang ditahan diputuskan langsung di kartunya", async () => {
  jawab["/api/home/warehouse"] = { waiting_boards: [
    { key: "transfer", rows: [{ id: "tr1", number: "TRF-1", title: "Woven ke Retur", entity_id: "ent_ksc", days_waiting: 2 }] },
    { key: "cycle_count", rows: [{ id: "cc1", number: "cc1", title: "Opname A1" }] },
    { key: "inspection_hold", rows: [{ id: "ins1", number: "INS-1", title: "Kain bernoda" }] }] };
  jawab["/api/transfers/tr1"] = { id: "tr1", code: "TRF-1", status: "waiting_approval", items: [] };
  jawab["/api/inspections/ins1"] = { lines: [{ id: "l1", hold: true, roll_no: "RL-9" }, { id: "l2", hold: false }, { id: "l3", hold: true, md_quality_decision: { action: "reject" } }] };
  mockPost.mockResolvedValue({ data: {} }); await pasang(admin);
  await klik("hp-meja-setujui-tr1"); await klik("hp-meja-setujui-cc1"); await klik("hp-meja-setujui-ins1");
  // PP-06 (PG-318) — barang ditahan: rollnya dipilih dan alasannya ditulis; yang tinggal satu sudah tertandai, yang sudah ditolak tidak ditawarkan
  expect([mockPost.mock.calls.length, q("hp-putus-tahanan-l1").checked, q("hp-putus-tahanan-l3"), q("hp-putus-tahanan-kirim").disabled]).toEqual([2, true, null, true]);
  await ketikAlasan("hp-putus-tahanan-alasan", "Sudah diperiksa ulang, bagus"); await klik("hp-putus-tahanan-kirim");
  expect(mockPost.mock.calls.map(([u]) => u)).toEqual(["/api/transfers/tr1/approve", "/api/cycle-count/sessions/cc1/approve", "/api/inspections/ins1/lines/l1/release-hold"]);
});

test("terima retur: roll dalam kiriman dicatat tiba; barang lama tanpa nomor roll diterima sekali ketuk", async () => {
  const r1 = { id: "rt1", number: "SRET-1", status: "approved", customer_name: "Toko A", items: [{ product_name: "Katun", unit: "yard", roll_ids: ["r1"], roll_nos: { r1: "RL-1" }, roll_qtys: { r1: 20 } }],
    roll_locations: { r1: { stage: "in_transit", to_warehouse_id: "w1" } } };
  const r2 = { id: "rt2", number: "SRET-2", status: "approved", customer_name: "Toko B", items: [{ product_name: "Voile", unit: "yard", quantity_returned: 12 }] };
  jawab["/api/warehouses"] = [{ id: "w1", name: "Gudang Retur" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1"] };
  jawab["/api/sales-returns"] = [r1, r2]; jawab["/api/sales-returns/rt1"] = r1; jawab["/api/sales-returns/rt2"] = r2;
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push([c.url, JSON.parse(c.data)]); return { data: {}, status: 200, statusText: "OK", headers: {}, config: c }; };
  mockPost.mockResolvedValue({ data: {} });
  await pasang(staf, { initialTab: "terima-retur" });   // izin gudang saja sudah cukup
  expect(teks("hp-retur-rt2")).toContain("12 yard Voile, tanpa nomor roll");
  await klik("hp-retur-terima-rt1"); await klik("hp-retur-roll-RL-1");
  expect(kirim.map(([u, d]) => [u, d.stage, d.warehouse_id])).toEqual([["/api/sales-returns/rt1/journey/scan", "arrived", "w1"]]);
  await klik("mobile-sub-back"); await klik("hp-retur-terima-rt2"); await klik("hp-retur-sampai");
  expect(mockPost.mock.calls.map(([u, d]) => [u, d.milestone])).toEqual([["/api/sales-returns/rt2/milestone", "shipped_to_store"], ["/api/sales-returns/rt2/milestone", "goods_arrived"]]);
});

test("terima retur campuran: petugas gudang memindai roll yang bernomor, tidak bisa mencatat semuanya sampai sekaligus", async () => {
  const r3 = { id: "rt3", number: "SRET-3", status: "approved", customer_name: "Toko C", roll_locations: {},
    items: [{ product_name: "Voile", unit: "yard", quantity_returned: 12 }, { product_name: "Katun", unit: "yard", roll_ids: ["r1"], roll_nos: { r1: "RL-1" }, roll_qtys: { r1: 20 } }] };
  jawab["/api/warehouses"] = [{ id: "w1", name: "Gudang Retur" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1"] };
  jawab["/api/sales-returns"] = [r3]; jawab["/api/sales-returns/rt3"] = r3;
  await pasang(staf, { initialTab: "terima-retur" }); await klik("hp-retur-terima-rt3");
  expect(q("hp-retur-sampai")).toBeNull(); expect(teks("hp-retur-tanpa-nomor")).toContain("Pindai roll yang bernomor"); expect(q("hp-retur-roll-RL-1")).not.toBeNull();
});

test("transfer: gudang asal tidak diminta menerima barang yang dikirimnya; yang menerima gudang tujuannya", async () => {
  jawab["/api/warehouses"] = [{ id: "w1", name: "Woven" }, { id: "w2", name: "Kanda" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w2"] };
  const t = { id: "tr9", code: "TRF-9", status: "dispatched", source_warehouse_id: "w2", dest_warehouse_id: "w1", source_warehouse_name: "Kanda", dest_warehouse_name: "Woven", items: [] };
  jawab["/api/transfers"] = [t]; jawab["/api/transfers/tr9"] = t; jawab["/api/transfers/tr9/receipt"] = { rolls: [{ roll_id: "r1", roll_no: "RL-1", length: 5, unit: "yard", state: "pending" }] };
  await pasang(staf, { initialTab: "transfer" }); expect(teks("hp-transfer-bagian-terima")).toContain("0"); await klik("hp-transfer-bagian-lain");
  await klik("hp-transfer-tr9-buka"); expect(q("hp-transfer-terima")).toBeNull(); expect(teks("hp-transfer-lain")).toContain("Woven");
});

test("terima tanpa label: tiap roll bernomor sendiri, walau PO-nya berisi barang lain atau rollnya pernah dibatalkan", async () => {
  jawab["/api/inbound/tasks/t_terima/scanned-rolls"] = { rolls: [] };   // layar ini belum melihat roll barang lain di PO yang sama
  const kirim = []; http.defaults.adapter = async (c) => { const d = JSON.parse(c.data); kirim.push(d.manual); return { data: { roll: { id: `x${kirim.length}`, roll_no: `RL-9${kirim.length}`, supplier_roll_no: d.manual.supplier_roll_no, declared_task_qty: 50, unit: "yard" } }, status: 200, statusText: "OK", headers: {}, config: c }; };
  await pasang(staf); await klik("mw-task-t_terima-buka");
  for (let i = 0; i < 2; i += 1) {
    await act(async () => { const el = q("hp-terima-ukuran"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, "50"); el.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { q("hp-terima-tambah").closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await tunggu();
  }
  const nomor = kirim.map((m) => m.supplier_roll_no); expect(nomor).toHaveLength(2); expect(new Set(nomor).size).toBe(2);
  nomor.forEach((n) => { expect(n).toMatch(/^PO-51-T[0-9A-Z]{8,}$/); }); expect(teks("hp-terima-pindai-hasil")).toBe("RL-92 tercatat50 yard");
});

test("pindah rak dua kali dari layar yang sama: tidak dianggap dipindah orang lain; bila memang tercatat di rak lain, ada Tetap taruh", async () => {
  jawab["/api/warehouses"] = [{ id: "w1", name: "Woven" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1"] };
  const r7 = { id: "roll_abc", roll_no: "RL-7", product_name: "Katun", length_remaining: 5, unit: "yard", warehouse_id: "w1" };
  jawab["/api/inventory/putaway/queue"] = { items: [r7], total: 1 }; jawab["/api/wms/hp/kartu-roll"] = { roll: { ...r7, bin_id: "b2" }, product_name: "Katun", rak: "A-02" };
  jawab["/api/warehouses/w1/locations"] = { bins: [{ bin_id: "b1", code: "A-01" }, { bin_id: "b2", code: "A-02" }] };
  jawab["/api/inventory/putaway/suggest"] = { suggestions: [{ bin_id: "b1", bin_code: "A-01", reason: "Bin menyimpan SKU & lot yang sama, masih muat 12 roll" }, { bin_id: "b2", bin_code: "A-02", reason: "Bin kosong" }] };
  const kirim = []; let tolak = null;
  http.defaults.adapter = async (c) => {
    const d = JSON.parse(c.data); kirim.push([d.bin_id, d.seen_bin_id]);
    if (tolak && d.seen_bin_id !== tolak) { const e = new Error("409"); e.response = { status: 409, headers: {}, data: { detail: { code: "RAK_BERUBAH", bin_id: tolak, bin_code: "C-09", message: "RL-7 sekarang tercatat di rak C-09." } } }; throw e; }
    return { data: { id: "roll_abc" }, status: 200, statusText: "OK", headers: {}, config: c };
  };
  await pasang(staf, { initialTab: "rak" }); await klik("hp-rak-roll-RL-7"); expect(teks("hp-rak-saran-A-01")).toBe("Rak A-01Rak menyimpan barang dan lot yang sama, masih muat 12 roll");
  await klik("hp-rak-saran-A-01");
  const pindai = async (kode) => {
    await act(async () => { const el = q("hp-rak-pindai-isian"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, kode); el.dispatchEvent(new Event("input", { bubbles: true })); }); await klik("hp-rak-pindai-kirim"); };
  await pindai("RL-7"); await klik("hp-rak-saran-A-02");   // daftar di layar masih menyebut roll ini belum punya rak
  expect(kirim).toEqual([["b1", ""], ["b2", "b1"]]);
  tolak = "b9"; await pindai("RL-7"); await klik("hp-rak-saran-A-01");   // askConfirm tiruan menjawab ya: Tetap taruh
  expect(kirim.slice(2)).toEqual([["b1", "b2"], ["b1", "b9"]]); expect(teks("hp-rak-sudah")).toContain("RL-7");
});

test("menaruh di rak tanpa sinyal dan roll retur tanpa nomor: layar menyebut nama yang dikenal petugas, bukan kode dalam", async () => {
  jawab["/api/warehouses"] = [{ id: "w1", name: "Woven" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1"] };
  jawab["/api/inventory/putaway/queue"] = { items: [{ id: "roll_abc", roll_no: "RL-7", product_name: "Katun", length_remaining: 5, unit: "yard", warehouse_id: "w1" }], total: 1 };
  jawab["/api/inventory/putaway/suggest"] = { suggestions: [{ bin_id: "b1", bin_code: "A-01", reason: "Bin kosong" }] };
  http.defaults.adapter = async () => { const e = new Error("Network Error"); e.code = "ERR_NETWORK"; throw e; };
  await pasang(staf, { initialTab: "rak" }); await klik("hp-rak-roll-RL-7"); await klik("hp-rak-saran-A-01");
  expect(teks("hp-rak-pindai-hasil")).toContain("RL-7 tersimpan di HP"); expect(document.body.textContent).not.toContain("roll_abc");
  await act(async () => { root.unmount(); }); document.body.innerHTML = ""; localStorage.clear();
  const r4 = { id: "rt4", number: "SRET-4", status: "approved", customer_name: "Toko D", roll_locations: {}, items: [{ product_name: "Katun", unit: "yard", roll_ids: ["roll_x1", "roll_x2"], roll_nos: {}, roll_qtys: { roll_x1: 20, roll_x2: 21 } }] };
  jawab["/api/sales-returns"] = [r4]; jawab["/api/sales-returns/rt4"] = r4;
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push(JSON.parse(c.data).codes); return { data: {}, status: 200, statusText: "OK", headers: {}, config: c }; };
  await pasang(staf, { initialTab: "terima-retur" }); await klik("hp-retur-terima-rt4");
  const baris = () => [...document.querySelectorAll('[data-testid="hp-retur-rolls"] button')];
  for (const i of [0, 1]) { await act(async () => { baris()[i].click(); }); await tunggu(); }   // askConfirm tiruan menjawab ya
  expect(kirim).toEqual([["roll_x1"], ["roll_x2"]]); expect(document.body.textContent).not.toContain("roll_x"); expect(teks("hp-retur-pindai-hasil")).toContain("Roll tanpa nomor diterima");
});

test("Opname di HP: persetujuan yang gagal menyebut sebabnya dan Hitung ulang bisa ditekan di tempat yang sama", async () => {   // G3-A
  Element.prototype.scrollIntoView = () => {};
  const sesi = { id: "cc9", name: "Opname A9", status: "submitted", warehouse_id: "w1", warehouse_name: "Woven", item_count: 2, items: [{ id: "i1", adjustment: { status: "proses" } }] };   // PP-18 — opname lama yang sudah mulai diterapkan
  jawab["/api/cycle-count/sessions"] = [sesi]; jawab["/api/cycle-count/sessions/cc9"] = sesi; jawab["/api/cycle-count/sessions/cc9/roll-reconcile"] = { enabled: false };
  mockPost.mockImplementation((u) => {
    if (!u.endsWith("/approve")) return Promise.resolve({ data: {} });
    jawab["/api/cycle-count/sessions/cc9"] = { ...sesi, terhenti: { sebab: "Stok bergerak sejak dihitung: KTN-1 (50→40)." } };
    return Promise.reject({ response: { status: 409, data: { detail: "Stok bergerak sejak dihitung: KTN-1 (50→40). Tekan Hitung ulang." } } });
  });
  await pasang(admin, { initialTab: "opname" }); await klik("hp-opname-cc9-buka"); await klik("hp-opname-setujui");
  expect(teks("hp-opname-galat")).toContain("KTN-1 (50→40)"); expect(teks("hp-opname-catatan")).toContain("sebagian stok sudah disesuaikan");
  await klik("hp-opname-ulang");
  expect(mockPost.mock.calls.map(([u]) => u)).toEqual(["/api/cycle-count/sessions/cc9/approve", "/api/cycle-count/sessions/cc9/reopen"]);
});

test("Opname di HP yang dibuka kembali: roll yang sudah dihitung bisa dipindai lagi, sekali", async () => {   // G7-T2
  const sesi = { id: "cc6", name: "Opname A6", status: "open", warehouse_id: "w1", warehouse_name: "Woven", items: [], roll_count: {}, reopened_at: "2026-12-25T08:00:00+00:00" };
  const garis = (hitung_lagi) => ({ enabled: true, node_label: "Seluruh gudang", expected_rolls: 1, scanned_rolls: 1, missing: [], labels: {},
    lines: [{ id: "s1", roll_id: "r1", roll_no: "RL-1", code: "RL-1", kinds: ["qty_diff"], measured_qty: 5, live_qty: 50, unit: "meter", hitung_lagi }] });
  Object.assign(jawab, { "/api/cycle-count/sessions": [sesi], "/api/cycle-count/sessions/cc6": sesi, "/api/cycle-count/sessions/cc6/roll-reconcile": garis(true),
    "/api/warehouses/w1/locations": { zones: [], bins: [{ bin_id: "b1", code: "A-01" }] } });
  const kirim = []; http.defaults.adapter = async (c) => { kirim.push(JSON.parse(c.data)); jawab["/api/cycle-count/sessions/cc6/roll-reconcile"] = garis(false);
    return { data: { duplicate: false, scan: { roll_no: "RL-1", kinds: ["matched"], live_qty: 50, unit: "meter" } }, status: 200, statusText: "OK", headers: {}, config: c }; };
  const pindai = async (kode) => { const i = q("hp-opname-pindai").querySelector("input");
    await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(i, kode); i.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { i.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await tunggu(); };
  await pasang(staf, { initialTab: "opname" }); await klik("hp-opname-cc6-buka");
  expect(teks("hp-opname-catatan-dibuka")).toContain("Pindai lagi roll yang salah");
  await pindai("A-01"); await pindai("RL-1");
  expect(kirim).toEqual([{ code: "RL-1", bin_id: "b1", tag: "ok" }]); expect(teks("hp-opname-pindai")).toContain("RL-1 cocok");
  await pindai("RL-1"); expect(kirim).toHaveLength(1); expect(teks("hp-opname-pindai")).toContain("RL-1 sudah dihitung");
});

describe("Opname di HP: kode yang tidak dikenal", () => {   // G3-A putaran 4
  const sesi = { id: "cc7", name: "Opname A7", status: "open", warehouse_id: "w1", warehouse_name: "Woven", items: [], tindak_lanjut: { belum_ketemu: 0, kode: 1, tertahan: 0, label: 0, kalimat: "1 kode tidak dikenal belum diisi produk dan PT-nya." } };
  const kode = { id: "s1", code: "LBL-9", kinds: ["unknown"], bin_id: "", measured_qty: 12 };
  const isi = (x = {}, baris = {}) => {
    const s = { ...sesi, ...x };
    jawab["/api/cycle-count/sessions"] = [s]; jawab["/api/cycle-count/sessions/cc7"] = s;
    jawab["/api/cycle-count/sessions/cc7/roll-reconcile"] = { enabled: true, expected_rolls: 0, scanned_rolls: 0, labels: {}, lines: [{ ...kode, ...baris }], missing: [], per_pt: [], tindak_lanjut: s.tindak_lanjut };
    mockPost.mockResolvedValue({ data: {} });
  };
  const PTS = [{ id: "ent_ksc", short_name: "KSC", legal_name: "PT KSC" }, { id: "ent_kanda", short_name: "Kanda", legal_name: "PT Kanda" }];

  test("petugas mengisi produk, PT, dan panjangnya di HP", async () => {
    isi(); await pasang(staf, { initialTab: "opname", entities: PTS }); await klik("hp-opname-cc7-buka");
    expect(teks("hp-opname-catatan")).toContain("1 kode tidak dikenal");
    await klik("hp-opname-isi-LBL-9"); expect(teks("hp-temuan")).toContain("LBL-9");
    await klik("hp-temuan-simpan"); expect(teks("hp-temuan-galat")).toContain("produk"); expect(mockPost).not.toHaveBeenCalled();
    await klik("hp-temuan-produk"); await klik("hp-temuan-pt");
    await act(async () => { [...document.querySelectorAll('[role="option"]')].find((o) => /Kanda/.test(o.textContent)).click(); }); await tunggu();
    expect(q("hp-temuan-panjang").value).toBe("12");
    await klik("hp-temuan-simpan");
    expect(mockPost.mock.calls).toEqual([["/api/cycle-count/sessions/cc7/roll-scans/s1/temuan", { product_id: "p1", owner_entity_id: "ent_kanda", qty: 12 }]]);
    expect(q("hp-temuan")).toBeNull();
  });

  test("salah pindai ditutup dengan alasan; hasil yang isinya hanya kode tetap bisa dikirim", async () => {
    isi(); await pasang(staf, { initialTab: "opname", entities: PTS }); await klik("hp-opname-cc7-buka");
    await klik("hp-opname-isi-LBL-9"); await klik("hp-temuan-bukan-roll");
    expect(mockPost.mock.calls[0]).toEqual(["/api/cycle-count/sessions/cc7/roll-scans/s1/temuan", { bukan_roll: true, alasan: "sudah dicek" }]);
    expect(q("hp-opname-kirim").disabled).toBe(false);
  });

  test("kode yang ditutup sebagai bukan roll tertulis di HP, sebelum dan sesudah disetujui", async () => {   // putaran 5
    const ditutup = [{ kode: "LBL-9", diukur: 47.5, alasan: "Label kardus pemasok yang ikut terpindai", oleh: "Gilang Ramadhan", at: "" }];
    const tindak_lanjut = { belum_ketemu: 0, kode: 0, tertahan: 0, label: 0, bukan_roll: 1, ditutup, kalimat: "1 kode ditutup sebagai bukan roll dan tidak masuk stok." };
    for (const [status, pilah] of [["submitted", "setuju"], ["approved", "selesai"]]) {
      isi({ status, tindak_lanjut }, { measured_qty: 47.5, temuan: { bukan_roll: true, alasan: ditutup[0].alasan, by: "Gilang Ramadhan" } });
      await pasang(staf, { initialTab: "opname", entities: PTS }); await klik(`hp-opname-pilah-${pilah}`); await klik("hp-opname-cc7-buka");
      expect(teks("hp-opname-catatan")).toContain("1 kode ditutup sebagai bukan roll");
      ["LBL-9", "47,5", "Label kardus pemasok", "Gilang Ramadhan"].forEach((x) => expect(teks("hp-opname-per-pt-ditutup")).toContain(x));
      expect(teks("hp-opname-roll-LBL-9")).toContain("diukur 47,5");
      await act(async () => { root.render(null); });
    }
  });

  test("sesudah dikirim: penyetuju masih bisa melengkapi, petugas tidak", async () => {
    isi({ status: "submitted" }); await pasang(admin, { initialTab: "opname", entities: PTS }); await klik("hp-opname-cc7-buka"); expect(q("hp-opname-isi-LBL-9")).not.toBeNull();
    await act(async () => { root.unmount(); }); document.body.innerHTML = "";
    await pasang(staf, { initialTab: "opname", entities: PTS }); await klik("hp-opname-pilah-setuju"); await klik("hp-opname-cc7-buka"); expect(q("hp-opname-isi-LBL-9")).toBeNull();
  });

  test("disetujui: sisanya menjadi opname lanjutan yang bisa dibuka dari sini", async () => {
    const lanjut = { ...sesi, id: "cc8", name: "Hitung ulang A7", status: "open" };
    isi({ status: "approved_with_exceptions", lanjutan: { id: "cc8", name: "Hitung ulang A7", status: "open" }, tindak_lanjut: { ...sesi.tindak_lanjut, kalimat: "1 kode belum diisi: dilanjutkan di opname Hitung ulang A7." } });
    jawab["/api/cycle-count/sessions/cc8"] = lanjut; jawab["/api/cycle-count/sessions/cc8/roll-reconcile"] = jawab["/api/cycle-count/sessions/cc7/roll-reconcile"];
    await pasang(staf, { initialTab: "opname", entities: PTS }); await klik("hp-opname-pilah-selesai"); await klik("hp-opname-cc7-buka");
    expect(teks("hp-opname-catatan")).toContain("dilanjutkan di opname"); await klik("hp-opname-catatan-buka");
    expect(document.body.textContent).toContain("Hitung ulang A7"); expect(q("hp-opname-pindai")).not.toBeNull();
  });
});

test("Keluar: yang baru sebagian diambil menyebut pengambil terakhirnya, yang belum atau sudah lengkap tidak", () => {
  const terakhir = { oleh: "Gilang", pada: "2026-12-16T06:10:00+00:00" };
  expect(pengambilTerakhir({ status: "sebagian", terakhir })).toMatch(/^Terakhir diambil Gilang, 16 Des 2026/);
  expect(pengambilTerakhir({ status: "belum_diambil", terakhir })).toBe(""); expect(pengambilTerakhir({ status: "diambil", terakhir })).toBe(""); expect(pengambilTerakhir({ status: "sebagian" })).toBe("");
});

test("opname per barang di HP: dilanjutkan per roll dari sini, dan hitungan lamanya tetap bisa dilihat", async () => {   // PP-18, A03
  const sesi = { id: "cc5", name: "Opname rak A", status: "open", item_count: 8, warehouse_id: "w1" }; const onOpenFull = jest.fn(); mockPost.mockResolvedValue({ data: {} });
  jawab["/api/cycle-count/sessions"] = [sesi]; jawab["/api/cycle-count/sessions/cc5"] = sesi; jawab["/api/cycle-count/sessions/cc5/roll-reconcile"] = { enabled: false };
  await pasang(staf, { onOpenFull }); await klik("mobile-tab-btn-more"); await klik("hp-menu-opname"); await klik("hp-opname-cc5-buka");
  expect(teks("hp-opname-lama")).toContain("dihitung per barang"); await klik("hp-opname-per-roll");
  expect(mockPost.mock.calls.map(([u, b]) => [u, b])).toEqual([["/api/cycle-count/sessions/cc5/roll-scope", { node_id: "" }]]);
  await klik("hp-opname-per-barang"); expect(onOpenFull).toHaveBeenCalledWith(expect.anything(), "operations", { tab: "cycle", lengkap: true });
});

describe("Opname di HP (PP-18)", () => {
  const sesi = { id: "cc4", name: "Opname A4", status: "open", warehouse_id: "w1", warehouse_name: "Woven", items: [], roll_count: {} };
  const kirim = [];
  const siap = async (rec = {}) => {
    kirim.length = 0; mockPost.mockResolvedValue({ data: {} });
    Object.assign(jawab, { "/api/cycle-count/sessions": [sesi], "/api/cycle-count/sessions/cc4": sesi, "/api/warehouses/w1/locations": { zones: [], bins: [{ bin_id: "b1", code: "A-01" }] },
      "/api/cycle-count/sessions/cc4/roll-reconcile": { enabled: true, node_id: "", node_label: "Seluruh gudang", expected_rolls: 3, scanned_rolls: 1, labels: {},
        lines: [{ id: "s1", roll_id: "r1", roll_no: "RL-1", code: "RL-1", kinds: ["qty_diff"], measured_qty: 2, live_qty: 50, unit: "meter", bin_id: "b1" }],
        missing: [{ roll_id: "r2", roll_no: "RL-2", qty: 50 }, { roll_id: "r3", roll_no: "RL-3", qty: 50 }], ...rec } });
    http.defaults.adapter = async (c) => { kirim.push(JSON.parse(c.data)); return { data: { duplicate: false, diganti: true, message: "Yang dipakai hitungan terakhir: 2 meter menjadi 24 meter.",
      scan: { roll_no: "RL-1", kinds: ["qty_diff"], live_qty: 50, unit: "meter" } }, status: 200, statusText: "OK", headers: {}, config: c }; };
    await pasang(staf, { initialTab: "opname" }); await klik("hp-opname-cc4-buka");
  };
  const tulis = async (el, v) => { await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
  const pindai = async (kode) => { const i = q("hp-opname-pindai").querySelector("input"); await tulis(i, kode);
    await act(async () => { i.closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await tunggu(); };

  test("salah ketik dibetulkan dengan mengukur lagi; label rusak ikut tercatat; tanpa isian baru tetap pindaian ganda", async () => {
    await siap(); await pindai("A-01"); await pindai("RL-1");
    expect(kirim).toHaveLength(0); expect(teks("hp-opname-pindai")).toContain("RL-1 sudah dihitung, diukur 2");
    await klik("hp-opname-ukur"); await tulis(q("hp-opname-ukuran"), "24"); await klik("hp-opname-label-damaged"); await pindai("RL-1");
    expect(kirim).toEqual([{ code: "RL-1", bin_id: "b1", tag: "damaged", measured_qty: 24 }]); expect(teks("hp-opname-pindai")).toContain("2 meter menjadi 24 meter");
  });

  test("roll di luar rak, banyak roll hilang dengan satu alasan, membuang pindaian, dan membatalkan opname", async () => {
    await siap(); await klik("hp-opname-luar-rak"); await pindai("RL-2"); expect(kirim[0]).toEqual({ code: "RL-2", bin_id: "", tag: "ok" });
    await klik("hp-opname-buang-RL-1"); await klik("hp-opname-bagian-hilang"); await klik("hp-opname-cari-semua"); await klik("hp-opname-batal");
    expect(mockPost.mock.calls.map(([u, b]) => [u.replace("/api/cycle-count/sessions/cc4/", ""), b])).toEqual([["roll-scans/s1/hapus", undefined],
      ["roll-missing-recount", { roll_ids: ["r2", "r3"], note: "sudah dicek" }], ["reject", { reason: "sudah dicek" }]]);
  });
});

test("Rak: gudang yang belum berisi roll tidak disebut semua sudah punya rak (GUDANG-2)", async () => {
  jawab["/api/warehouses"] = [{ id: "w1", name: "Woven" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1"] };
  jawab["/api/inventory/putaway/queue"] = { items: [], total: 0 };
  jawab["/api/warehouses/w1/locations"] = { bins: [{ bin_id: "b1", code: "A-01" }], total_rolls: 0 };
  await pasang(staf, { initialTab: "rak" });
  expect(document.body.textContent).toContain("Gudang ini belum berisi roll."); expect(document.body.textContent).not.toContain("sudah punya rak");
});

test("Rak: selama gudangnya masih dicari tidak menyebut semua roll sudah punya rak (GUDANG-2)", async () => {
  jawab["/api/warehouses"] = []; jawab["/api/location-scope"] = { warehouse_ids: [] };
  await pasang(staf, { initialTab: "rak" });
  expect(document.body.textContent).not.toContain("sudah punya rak"); expect(document.body.textContent).toContain("Belum ada gudang tugas untuk akun ini.");
});

test("Rak: Lihat denah gudang membuka gudang yang dipilih di layar ini, bukan pilihan lama di kepala layar (GUDANG-2)", async () => {
  jawab["/api/warehouses"] = [{ id: "w1", name: "Woven" }, { id: "w2", name: "Knitting" }]; jawab["/api/location-scope"] = { warehouse_ids: ["w1", "w2"] };
  jawab["/api/inventory/putaway/queue"] = { items: [], total: 0 }; jawab["/api/warehouses/w2/locations"] = { bins: [], total_rolls: 3 };
  localStorage.setItem("kn_hp_gudang", "w2");
  const pilih = jest.fn(), buka = jest.fn();
  await pasang(staf, { initialTab: "rak", onLocationChange: pilih, onOpenFull: buka }); await klik("hp-rak-denah");
  expect(pilih).toHaveBeenCalledWith("wh:w2"); expect(buka.mock.calls[0][1]).toBe("wms-locations");
});
