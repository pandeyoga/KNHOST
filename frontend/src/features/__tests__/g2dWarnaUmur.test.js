// G2-D T7 (12-CC-05) — warna umur baris kartu antrean mengikuti cap server `age_tone` (batas `desk.umur_jingga_hari` /
// `desk.umur_merah_hari`); baris tanpa cap (meja Potong, Admin Sample) memakai aturan lama 3/7 hari.
import { ageClass } from "../sales_admin/DeskQueueCard";

jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api" }));

test("tanpa cap server: aturan lama (≥ 7 merah, ≥ 3 jingga, lewat jatuh tempo merah)", () => {
  expect([0, 2, 3, 6, 7].map((d) => ageClass({ age_days: d }))).toEqual(
    ["text-kn-text-2", "text-kn-text-2", "text-kn-warning-text", "text-kn-warning-text", "text-kn-danger-text"]);
  expect(ageClass({ age_days: 0, age_kind: "overdue" })).toBe("text-kn-danger-text");
});

test("cap server menang atas umur", () => {
  expect(ageClass({ age_days: 30, age_tone: "" })).toBe("text-kn-text-2");
  expect(ageClass({ age_days: 1, age_tone: "danger" })).toBe("text-kn-danger-text");
  expect(ageClass({ age_days: 1, age_tone: "warning" })).toBe("text-kn-warning-text");
});
