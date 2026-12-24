// G1-I (X1-19) — pratinjau impor Barang Masuk Manual merangkum baris yang kolom Kemasannya bukan yard.
import { kemasanLain } from "../wms/manual/ManualReceiptImport";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { defaults: { headers: { common: {} } } }, API: "/api",
}));

test("ringkasan kemasan bukan yard hanya dari baris yang masuk", () => {
  const b = (n, kemasan_lain, status = "masuk") => ({ lembar: "Woven", baris: n, status, kemasan_lain });
  expect(kemasanLain([b(2), b(3, "Meter"), b(4, "METER"), b(5, "KG"), b(6, "METER", "ditolak")])).toEqual([
    { kemasan: "METER", jumlah: 2, tempat: "Woven baris 3, Woven baris 4" }, { kemasan: "KG", jumlah: 1, tempat: "Woven baris 5" }]);
  expect(kemasanLain([b(2)])).toEqual([]);
});
