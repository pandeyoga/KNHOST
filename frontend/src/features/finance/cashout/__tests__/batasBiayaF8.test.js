// G5-B T9 (F8) — catatan batas biaya kas manual di form Catat Transaksi (server tetap penentu; kategori bukan beban
// seperti Prive tidak terkena di server).
import { catatanBatasBiaya } from "../cashOutShared";

const nb = (s) => String(s || "").replace(/[  ]/g, " ");

test("catatanBatasBiaya — hanya kas keluar di atas batas yang berlaku", () => {
  const data = { batas_biaya: 500000 };
  expect(nb(catatanBatasBiaya(data, { direction: "out", amount: "600000" })))
    .toBe("Biaya di atas Rp 500.000 dicatat sebagai tagihan biaya (Keuangan › Hutang › Tagihan), lalu dibayar dari sana.");
  expect(catatanBatasBiaya(data, { direction: "out", amount: "500000" })).toBe("");
  expect(catatanBatasBiaya(data, { direction: "in", amount: "600000" })).toBe("");
  expect(catatanBatasBiaya({ batas_biaya: 0 }, { direction: "out", amount: "9000000" })).toBe("");
  expect(catatanBatasBiaya(null, { direction: "out", amount: "9000000" })).toBe("");
});
