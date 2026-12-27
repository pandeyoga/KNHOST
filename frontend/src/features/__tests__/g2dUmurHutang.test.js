// G2-D T4 (4a; audit 05-A2-1, 05-A2-3, 08-NL-07) — judul kolom umur hutang mengikuti batas `ap.aging_buckets` yang
// dikirim server (Menara Keuangan, GR/IR, Hutang per Pemasok). Tanpa jawaban server = judul batas bawaan 30/60/90.
import { apAgingData } from "../finance/FinanceTowerParts";
import { pilihanUmur } from "../purchasing/GrIrView";
import { lewatLabel, saringanUntuk } from "../finance/ap/apPartyApi";

jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api" }));

test("Posisi Keuangan: bawaan tanpa judul server = kelompok yang sama dengan Hutang › Tagihan", () => {
  const d = apAgingData({ aging: { not_due: 9, "1-30": 1, "31-60": 2, "61-90": 3, ">90": 4 } });
  expect(d.map((x) => [x.name, x.value])).toEqual(
    [["Belum jatuh tempo", 9], ["1–30 hari", 1], ["31–60 hari", 2], ["61–90 hari", 3], ["> 90 hari", 4]]);
});

test("Menara: judul dari server, kolom yang tidak dipakai disembunyikan", () => {
  const d = apAgingData({
    aging: { not_due: 9, "1-30": 1, "31-60": 2, "61-90": 0, ">90": 4 },
    aging_labels: [{ key: "not_due", label: "Belum jatuh tempo" }, { key: "1-30", label: "1–15 hari" }, { key: "31-60", label: "16–45 hari" },
      { key: ">90", label: "> 45 hari" }],
  });
  expect(d.map((x) => x.name)).toEqual(["Belum jatuh tempo", "1–15 hari", "16–45 hari", "> 45 hari"]);
});

test("GR/IR: pilihan umur dari server, cadangan judul bawaan", () => {
  expect(pilihanUmur(undefined).map((u) => u.label)).toEqual(
    ["Semua", "0–30 hari", "31–60 hari", "61–90 hari", "Lebih dari 90 hari"]);
  expect(pilihanUmur([{ key: "0-30", label: "0–7 hari" }, { key: ">90", label: "Lebih dari 7 hari" }])
    .map((u) => [u.key, u.label])).toEqual([["", "Semua"], ["0-30", "0–7 hari"], [">90", "Lebih dari 7 hari"]]);
});

test("Hutang per Pemasok: 'Lewat lebih dari N hari' = batas kedua dari server", () => {
  expect(lewatLabel(undefined)).toBe("Lewat lebih dari 60 hari");
  expect(lewatLabel([15, 45, 75])).toBe("Lewat lebih dari 45 hari");
  expect(lewatLabel([30])).toBe("Lewat lebih dari 30 hari");
  expect(saringanUntuk([15, 45, 75]).find((s) => s.value === "lewat60").label).toBe("Lewat lebih dari 45 hari");
});
