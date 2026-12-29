/**
 * UAT 24 Okt (P11.4) — dua status pemeriksaan sebuah roll, dibaca dari penanda DATAR di roll:
 *   MD Quality : ✓ dicek · sampling (lolos tanpa dicek, ikut keputusan SPK MD) · belum
 *   QC 4-point : ✓ diinspeksi · belum
 * Roll yang grade-nya belum diisi ikut disebut (LN-012).
 * `sebaris` = tetap satu baris (di dalam tabel).
 * Dipakai di daftar roll, detail roll, baris SPK, pilih roll pesanan, dan Lokasi Rak.
 */
import { GRADE_KOSONG } from "../utils/batasMutu";

export function rollCheckState(roll = {}) {
  const md = roll.md_quality_checked ? "ok" : roll.md_quality_via_sampling ? "sampling" : "none";
  const fp = roll.inspected_4point ? "ok" : "none";
  return { md, fp };
}

const MD = {
  ok: ["MDQ ✓", "text-kn-success-text", "Sudah dicek MD Quality"],
  sampling: ["MDQ sampling", "text-kn-warning-text", "Lolos karantina tanpa dicek MD Quality (ikut sampel SPK)"],
  none: ["MDQ belum", "text-kn-text-2", "Belum dicek MD Quality"],
};
const FP = {
  ok: ["4-pt ✓", "text-kn-success-text", "Sudah diinspeksi QC 4-point"],
  none: ["4-pt belum", "text-kn-text-2", "Belum diinspeksi QC 4-point"],
};

export default function RollCheckChips({ roll, testId = "roll-check", className = "", sebaris = false }) {
  if (!roll) return null;
  const { md, fp } = rollCheckState(roll);
  const spk = roll.md_quality_spk || (roll.md_quality_via_sampling || {}).spk || "";
  const chip = ([label, cls, title], key, extra = "") => (
    <span key={key} data-testid={`${testId}-${key}`} title={`${title}${extra}`}
      className={`whitespace-nowrap text-fs-12 ${cls}`}>{label}</span>
  );
  return (
    <span className={`inline-flex items-center gap-x-2 ${sebaris ? "" : "flex-wrap"} ${className}`} data-testid={testId}>
      {chip(MD[md], "md", spk ? ` · ${spk}` : "")}
      {roll.grade_belum_diisi && chip([GRADE_KOSONG, "font-semibold text-kn-warning-text", "Toko yang meminta batas mutu tidak bisa memakai roll ini sebelum grade-nya diisi"], "grade")}
      {chip(FP[fp], "4p", roll.inspected_4point_spk ? ` · ${roll.inspected_4point_spk}` : "")}
    </span>
  );
}

/** Pilihan filter stok berdasarkan status pemeriksaan (parameter `check` di GET /inventory/rolls). */
export const ROLL_CHECK_FILTERS = [
  { value: "", label: "Semua status cek" },
  { value: "no_mdq", label: "Belum dicek MD Quality" },
  { value: "mdq_sampling", label: "MDQ lewat sampling" },
  { value: "no_4point", label: "Belum 4-point" },
  { value: "grade_kosong", label: GRADE_KOSONG },
];
