/**
 * G2-B T8 (N1-a) — satu angka capaian: meter HP "Pencapaian target penagihan" membaca Capaian kartu (uang masuk ÷ target
 * pencairan), bukan `achievement_pct` KPI mesin; kartu punya pilihan "Tahun" (Capaian tahunan).
 */
import { capaianPenagihan } from "../sales/mobile/MobileCollectionTargets";
import { labelPeriode, pilihanPeriode } from "../incentive/MyIncentiveCard";

jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api",
}));

test("meter HP memakai angka Capaian kartu", () => {
  expect(capaianPenagihan({ pct_pencairan: 93.3, uang_masuk: 700, target_collection: 750 }))
    .toEqual({ pct: 93.3, uang: 700, target: 750 });
  expect(capaianPenagihan({ pct_pencairan: null, uang_masuk: 5 })).toEqual({ pct: 0, uang: 5, target: 0 });
  expect(capaianPenagihan(undefined)).toEqual({ pct: 0, uang: 0, target: 0 });
});

test("pilihan periode kartu dimulai dari tahun berjalan; label tahun", () => {
  const opsi = pilihanPeriode("2026-11");
  expect(opsi[0].value).toMatch(/^\d{4}$/);
  expect(opsi[0].label).toBe(`Tahun ${opsi[0].value}`);
  expect(opsi.slice(1).every((o) => /^\d{4}-\d{2}$/.test(o.value))).toBe(true);
  expect(labelPeriode("2026")).toBe("Tahun 2026");
  expect(labelPeriode("2026-10")).toBe("Oktober 2026");
});
