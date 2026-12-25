/** P1-B (S-10) — tanda di pemilih roll: rollnya sudah ditulis di draf perbaikan. Masih boleh dipilih sampai perbaikannya dikirim. */
export const teksDraf = (roll) => (roll?.di_perbaikan ? `Di draf perbaikan ${roll.di_perbaikan.number || ""}`.trim() : "");

export default function DrafPerbaikan({ roll, className = "" }) {
  const teks = teksDraf(roll);
  if (!teks) return null;
  return <span className={`text-fs-12 font-semibold text-kn-warning-text ${className}`} data-testid={`roll-draf-perbaikan-${roll.id || roll.roll_id}`}>{teks}</span>;
}
