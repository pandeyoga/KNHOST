// G4-A — HP Sopir: perjalanan paling atas, muatan per surat jalan, foto → berangkat → tiba → serah terima, dan jemput retur.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MobileDriverApp from "../../MobileDriverApp";
import { setAccessContext } from "../../../../config/roles";
import { todayWib } from "../../../../utils/formatters";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../sales/mobile/MobilePwa", () => ({ MobilePushBanner: () => null, MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: async () => "Toko tutup", askConfirm: async () => true }));
jest.mock("../../../logistics/DeliveryPhoto", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const SOPIR = { id: "u1", name: "Asep", role: "driver", permissions: { logistics: ["view", "update"] }, allowed_entity_ids: ["ent_ksc"], view_resources: null };
const SJ = { id: "sh1", shipment_no: "SJ-1", qty_rolls: 2, qty_text: "60 yard", barang: [{ product_name: "Katun", qty: 60, unit: "yard" }] };
const jalan = (x = {}) => ({ id: "pjl1", number: "JLN-1", status: "disusun", mode: "own_fleet", tanggal: "2030-01-02", vehicle_plate: "D 1 AB", driver_user_id: "u1", jumlah_kiriman: 2, jumlah_jemput: 1, kota: ["Bandung"], photos: [], siap_berangkat: true,
  muatan: [{ id: "m1", urut: 1, order_id: "so1", customer_name: "Toko Maju", tujuan: "Jl. Braga 1", surat_jalan: [SJ], barang: [], entity_id: "ent_ksc" }, { id: "m2", urut: 2, order_id: "so2", customer_name: "Toko Dua", tujuan: "Jl. Asia 2", surat_jalan: [{ ...SJ, id: "sh2", shipment_no: "SJ-2" }], barang: [], entity_id: "ent_kanda" }],
  jemput: [{ return_id: "ret1", return_number: "RET-1", status: "rencana", customer_name: "Toko Retur", alamat: "Jl. Riau 3", barang: [{ product_name: "Denim", qty: 25, unit: "yard", rolls: 1 }] }],
  pengiriman: [{ id: "lg2", order_id: "so2", status: "in_transit", customer_name: "Toko Dua", destination: "Jl. Asia 2", shipment_nos: ["SJ-2"], positions: [] }, { id: "lg1", order_id: "so1", status: "in_transit", customer_name: "Toko Maju", destination: "Jl. Braga 1", shipment_nos: ["SJ-1"], positions: [] }], ...x });
let jawab; let host; let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ") || "";
const foto = async (id) => {
  const el = q(`${id}-isian`); Object.defineProperty(el, "files", { configurable: true, value: [new File(["x"], "foto.jpg", { type: "image/jpeg" })] });
  await act(async () => { el.dispatchEvent(new Event("change", { bubbles: true })); }); await tunggu();
};
const pasang = async (p, kirim = {}) => {
  jawab = { "/api/logistics/perjalanan": { items: [p, { ...p, id: "lain", driver_user_id: "u9" }, { ...p, id: "lama", status: "selesai" }], total: 3 }, "/api/logistics/perjalanan/pjl1": p, "/api/logistics/deliveries": [], ...kirim };
  setAccessContext(SOPIR); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MobileDriverApp user={SOPIR} entities={[]} />); }); await tunggu();
};
beforeEach(() => {
  localStorage.clear(); window.history.replaceState(null, "", "/"); Element.prototype.scrollTo = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab[url] ?? [], headers: {} })); mockPost.mockResolvedValue({ data: {} });
});
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });

test("hanya perjalanan sendiri yang belum selesai; muatan per surat jalan; sopir memfoto, petugas gudang yang memberangkatkan", async () => {
  await pasang(jalan({ gudang_asal: "Gudang Kopo A" }));
  expect(document.querySelectorAll('[data-testid^="sopir-jalan-"][data-testid$="-buka"]').length).toBe(1);
  // server yang menyaring: sopir bisa melihat perjalanan se-PT, jadi 50 teratas belum tentu memuat miliknya
  expect(mockGet.mock.calls.find((c) => c[0] === "/api/logistics/perjalanan")[1].params).toMatchObject({ saya: true });
  expect(teks("sopir-jalan-pjl1")).toMatch(/2 kiriman, 1 jemput retur/);
  await klik("sopir-jalan-pjl1-buka");
  expect(teks("sopir-perjalanan-rinci")).toMatch(/Gudang Kopo A/);
  expect(teks("sopir-sj-sh1")).toMatch(/SJ-1, 2 roll.*Katun 60 yard/);
  expect(q("sopir-berangkat")).toBeNull();
  jawab["/api/logistics/perjalanan/pjl1"] = jalan({ photos: [{ id: "f1" }] });
  await foto("sopir-foto-muat");
  expect(mockPost.mock.calls[0][0]).toBe("/api/logistics/perjalanan/pjl1/foto");
  expect(q("sopir-foto-muat")).toBeNull(); expect(q("sopir-berangkat")).toBeNull();
  expect(teks("sopir-tunggu")).toMatch(/Menunggu petugas gudang menekan Berangkat/);
});

test("belum semua surat jalan terbit: sopir diberi tahu, tombol berangkat tidak ada", async () => {
  await pasang(jalan({ muatan: jalan().muatan.map((m, i) => (i ? { ...m, surat_jalan: [], surat: null } : m)) })); await klik("sopir-jalan-pjl1-buka");
  expect(teks("sopir-tunggu")).toMatch(/Menunggu gudang/); expect(q("sopir-berangkat")).toBeNull();
});

test("truk yang hanya menjemput retur diberangkatkan sopirnya sendiri", async () => {
  await pasang(jalan({ muatan: [], jumlah_kiriman: 0, tombol: { aksi: "berangkat", label: "Berangkat", boleh: true, sebab: "" } })); await klik("sopir-jalan-pjl1-buka");
  expect(q("sopir-tunggu")).toBeNull(); await klik("sopir-berangkat");
  expect(mockPost).toHaveBeenLastCalledWith("/api/logistics/perjalanan/pjl1/berangkat", { tahap: "berangkat", setuju_kurang: false });
});

test("tujuan urut: tiba, foto dan nama penerima, serahkan", async () => {
  const lg1 = { id: "lg1", status: "in_transit", customer_name: "Toko Maju", destination: "Jl. Braga 1", receiver_phone: "0812", shipment_nos: ["SJ-1"], positions: [], photos: [] };
  await pasang(jalan({ status: "berangkat" }), { "/api/logistics/deliveries/lg1": lg1,
    "/api/logistics/deliveries/lg1/manifest": { orders: [{ shipments: [{ shipment_id: "sh1", shipment_no: "SJ-1", products: [{ product_name: "Katun", qty: 60, unit: "yard" }], rolls: [{ roll_no: "R-1" }, { roll_no: "R-2" }] }] }] } });
  await klik("sopir-jalan-pjl1-buka");
  expect([...document.querySelectorAll('[data-testid^="sopir-tujuan-lg"]')].map((x) => x.dataset.testid).filter((x) => !x.endsWith("-buka"))).toEqual(["sopir-tujuan-lg1", "sopir-tujuan-lg2"]);
  expect(teks("sopir-kemajuan")).toMatch(/0 dari 3 tujuan/);
  await klik("sopir-tujuan-berikut");
  expect(teks("sopir-tujuan-sj-sh1")).toMatch(/SJ-1, 2 roll.*Katun 60 yard.*R-1, R-2/);
  jawab["/api/logistics/deliveries/lg1"] = { ...lg1, positions: [{ note: "Tiba di tujuan", at: "2030-01-02T03:00:00Z" }] };
  await klik("sopir-tiba");
  expect(mockPost).toHaveBeenCalledWith("/api/logistics/deliveries/lg1/positions", expect.objectContaining({ note: "Tiba di tujuan", location: "Jl. Braga 1" }));
  expect(q("sopir-serahkan").disabled).toBe(true);
  jawab["/api/logistics/deliveries/lg1"] = { ...jawab["/api/logistics/deliveries/lg1"], photos: [{ id: "p1", kind: "pod" }] };
  await foto("sopir-foto-serah");
  await act(async () => { const el = q("sopir-penerima"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, "Bu Ani"); el.dispatchEvent(new Event("input", { bubbles: true })); });
  expect(q("sopir-tanggal-terima").dataset.isian).toBe(todayWib());   // C43 — terisi hari ini, bisa dimundurkan sampai hari berangkat
  await klik("sopir-serahkan");
  expect(mockPost).toHaveBeenLastCalledWith("/api/logistics/deliveries/lg1/transition", { to: "delivered", receiver_name: "Bu Ani", received_at: todayWib() });
  expect(q("sopir-kemajuan")).not.toBeNull();   // kembali ke daftar tujuan
});

test("gagal kirim beralasan, dan barang retur dijemput dengan foto", async () => {
  await pasang(jalan({ status: "berangkat" }), { "/api/logistics/deliveries/lg1": { id: "lg1", status: "in_transit", customer_name: "Toko Maju", positions: [], photos: [] }, "/api/logistics/deliveries/lg1/manifest": { orders: [] } });
  await klik("sopir-jalan-pjl1-buka"); await klik("sopir-tujuan-lg1-buka"); await klik("sopir-gagal");
  expect(mockPost).toHaveBeenLastCalledWith("/api/logistics/deliveries/lg1/transition", { to: "failed", reason: "Toko tutup" });
  await klik("sopir-jemput-ret1-buka");
  expect(teks("sopir-jemput")).toMatch(/Toko Retur.*Jl\. Riau 3.*Denim 25 yard/);
  await foto("sopir-jemput-foto");
  const [url, isi] = mockPost.mock.calls[mockPost.mock.calls.length - 1];
  expect(url).toBe("/api/logistics/perjalanan/pjl1/jemput/ret1"); expect(isi.get("hasil")).toBe("dibawa"); expect(isi.get("file")).toBeTruthy();
});

test("barang PT lain: nama PT dari server, dan tugas tanpa perjalanan tampil untuk PT mana pun", async () => {
  const p = jalan(); p.muatan[1].entity_name = "Kanda";
  await pasang(p, { "/api/logistics/deliveries": [{ id: "lg9", number: "KANDA/LG-1", status: "prepared", customer_name: "Toko Kanda", destination: "Jl. Asia 9", shipment_nos: ["SJ-9"], work_entity_name: "Kanda" }] });
  expect(teks("driver-task-pt-lg9")).toBe("Kanda");
  expect(mockGet.mock.calls.find((c) => c[0] === "/api/logistics/deliveries")[1]).toEqual({ params: { mine: true } });
  await klik("sopir-jalan-pjl1-buka");
  expect(teks("sopir-muatan-m2")).toMatch(/Kanda/); expect(teks("sopir-muatan-m2")).not.toMatch(/ent_kanda/);
});
