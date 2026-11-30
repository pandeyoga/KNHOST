// G2-D T5 (4a; audit 05-A2-2; keputusan D-12 B) — umur uang muka pelanggan di layar memakai batas `ar.aging_buckets`
// yang dikirim server (`totals.aging_batas`); tanpa batas server = 30/60/90 (judul & kelompok sama dengan sebelumnya).
import { bucketForDays, bucketMeta } from "../finance/agingBuckets";

test("tanpa batas server: kelompok & judul lama", () => {
  expect([0, 1, 30, 31, 60, 61, 90, 91].map((d) => bucketForDays(d))).toEqual(
    ["current", "b1_30", "b1_30", "b31_60", "b31_60", "b61_90", "b61_90", "b90_plus"]);
  expect(["b1_30", "b31_60", "b61_90", "b90_plus"].map((k) => bucketMeta(k).label)).toEqual(
    ["1-30 hr", "31-60 hr", "61-90 hr", "90+ hr"]);
});

test("batas server bawaan = judul lama; batas lain = kelompok & judul lain", () => {
  expect(["b1_30", "b31_60", "b61_90", "b90_plus"].map((k) => bucketMeta(k, [30, 60, 90]).label)).toEqual(
    ["1-30 hr", "31-60 hr", "61-90 hr", "90+ hr"]);
  const e = [14, 30, 60];
  expect([10, 20, 45, 61].map((d) => bucketForDays(d, e))).toEqual(["b1_30", "b31_60", "b61_90", "b90_plus"]);
  expect(["b1_30", "b31_60", "b61_90", "b90_plus"].map((k) => bucketMeta(k, e).label)).toEqual(
    ["1-14 hr", "15-30 hr", "31-60 hr", "60+ hr"]);
  expect(bucketMeta("current", e).label).toBe("Lancar");
});
