// Gelombang besar G5-B putaran 5 — sebelum menahan roll atau mengembalikan barang ke pemasok, layar menyebut pesanan yang barangnya
// ikut terambil; angka di tombol varian sama artinya dengan "Tersedia" di bawahnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TandaJanjiRoll from "../../components/TandaJanjiRoll";
import ShipToSupplierModal from "../purchasing/ShipToSupplierModal";
import RollHoldControl from "../wms/inventory/RollHoldControl";
import useTindakanRoll from "../mobile/pindai/useTindakanRoll";
import { kalimatTerdampak } from "../../utils/janjiRoll";
import { tersediaVarian } from "../../utils/pasokan";
import { mergeHiddenTwins } from "../../utils/variants";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("../../services/confirmService", () => ({ askConfirm: jest.fn(), askReason: jest.fn() }));
jest.mock("../../components/KNDatePicker", () => () => null);
jest.mock("../rfid/CetakUlangDialog", () => () => null);
jest.mock("../wms/RollJourneyPopup", () => ({ RollJourneyPopup: () => null }));

const axios = require("../../services/apiClient").default;
const { askReason } = require("../../services/confirmService");
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const diam = () => act(async () => { await new Promise((r) => setTimeout(r, 5)); });
let root;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await diam();
};
const A = { number: "KSC/SO-12", customer_name: "Toko Maju", qty: 100, unit: "yard" };
const KALIMAT = "Barang ini sudah dijanjikan ke KSC/SO-12 (Toko Maju, 100 yard). Janjinya dipindah ke barang lain, dan salesnya dikabari.";
beforeEach(() => { axios.get.mockReset(); axios.post.mockReset(); axios.get.mockResolvedValue({ data: { pesanan: [A] } }); axios.post.mockResolvedValue({ data: {} }); });
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); root = null; document.body.innerHTML = ""; });

test("kalimatnya: satu, beberapa, tidak ada, dan tidak terbaca", () => {
  expect(kalimatTerdampak([A])).toBe(KALIMAT);
  expect(kalimatTerdampak([])).toBe("");
  expect(kalimatTerdampak(null)).toBe("Pesanan yang menunggu barang ini belum bisa diperiksa.");
  const banyak = [1, 2, 3, 4, 5].map((n) => ({ ...A, number: `SO-${n}`, customer_name: "" }));
  expect(kalimatTerdampak(banyak)).toMatch(/^Barang ini sudah dijanjikan ke SO-1 \(100 yard\), SO-2 \(100 yard\), SO-3 \(100 yard\) dan 2 pesanan lain\./);
});

test("tahan roll dari daftar roll: pesanannya disebut sebelum menekan Tahan", async () => {
  await pasang(<RollHoldControl roll={{ id: "r1", roll_no: "R-1", status: "available", aksi_tahan: { aksi: "hold", minimal: 5 } }} />);
  expect(axios.get).not.toHaveBeenCalled();
  await act(async () => { q("roll-hold-btn-r1").click(); });
  await diam();
  expect(axios.get).toHaveBeenCalledWith("/api/inventory/rolls/r1/janji-terdampak");
  expect(q("roll-hold-janji").textContent).toBe(KALIMAT);
});

test("tahan roll dari kartu pindai di HP: kalimat yang sama, dan aksinya tetap jalan walau daftarnya tidak terbaca", async () => {
  let jalankan;
  const Layar = () => { jalankan = useTindakanRoll({}).jalankan; return null; };
  await pasang(<Layar />);
  askReason.mockResolvedValue("Kain belang");
  await act(async () => { await jalankan({ key: "tahan" }, { roll: { id: "r1", roll_no: "R-1" } }); });
  expect(askReason.mock.calls[0][0].message).toContain(KALIMAT);
  axios.get.mockRejectedValue(new Error("putus"));
  await act(async () => { await jalankan({ key: "tahan" }, { roll: { id: "r1", roll_no: "R-1" } }); });
  expect(askReason.mock.calls[1][0].message).toContain("belum bisa diperiksa");
  expect(axios.post).toHaveBeenCalledTimes(2);
  expect(axios.post).toHaveBeenCalledWith("/api/inventory/rolls/r1/hold", { reason: "Kain belang" });
});

test("kirim retur ke pemasok menyebut pesanan yang terdampak", async () => {
  await pasang(<ShipToSupplierModal ret={{ id: "ret1", number: "PR-1", supplier_name: "Pemasok" }} onClose={() => {}} onSend={() => {}} />);
  expect(axios.get).toHaveBeenCalledWith("/api/purchase-returns/ret1/janji-terdampak");
  expect(q("ship-supplier-janji").textContent).toBe(KALIMAT);
});

test("daftar pilihan roll menandai yang sudah untuk pesanan", async () => {
  await pasang(<><TandaJanjiRoll nomor={["SO-1", "SO-2"]} testId="dua" /><TandaJanjiRoll nomor={[]} testId="kosong" /></>);
  expect(q("dua").textContent).toContain("Untuk SO-1 +1");
  expect(q("kosong")).toBeNull();
});

test("tombol varian menulis Tersedia milik PT penjual, bukan jumlah semua PT tanpa keterangan", () => {
  expect(tersediaVarian({ available_qty: 900, entity_available_qty: 120 })).toEqual({ ada: true, teks: "Tersedia 120" });
  expect(tersediaVarian({ available_qty: 900, entity_available_qty: 0 })).toEqual({ ada: false, teks: "Ada di PT lain" });
  expect(tersediaVarian({ available_qty: 900 })).toEqual({ ada: true, teks: "Tersedia 900 di semua PT" });
  expect(tersediaVarian({ available_qty: 0, entity_available_qty: 0 })).toEqual({ ada: false, teks: "Habis" });
  const kembar = (id, grup, pt) => ({ id, template_id: "t", name: "Rayon Navy", color: "Navy", available_qty: grup, entity_available_qty: pt });
  const [g] = mergeHiddenTwins([kembar("a", 5, 2), kembar("b", 7, 3)]);
  expect([g.available_qty, g.entity_available_qty, tersediaVarian(g).teks]).toEqual([12, 5, "Tersedia 5"]);
});
