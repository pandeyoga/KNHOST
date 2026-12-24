// Des 2026 — tanggal kolom daftar: tahun hanya ditulis bila bukan tahun ini (kolom tabel muat satu baris di 1366 px).
import { formatDateShort, todayWib } from "../formatters";

test("tahun ini tanpa tahun; tahun lain dengan tahun; kosong → —", () => {
  const thn = todayWib().slice(0, 4);
  expect(formatDateShort(`${thn}-10-05T03:00:00Z`)).toBe("05 Okt");
  expect(formatDateShort("2024-10-05T03:00:00Z")).toBe("05 Okt 2024");
  expect(formatDateShort("")).toBe("—");
});
