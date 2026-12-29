/** LencanaKeadaan (STOK-1) — keadaan satu roll dari server (`keadaan_roll.tandai`): kartu tempat rollnya dihitung, atau sebab belum bisa dipakai. */
import StatusBadge from "../../components/StatusBadge";
import { KEADAAN_ROLL } from "./kartuStok";

const PER = Object.fromEntries(KEADAAN_ROLL.map((k) => [k.key, k]));

export default function LencanaKeadaan({ roll, testId = "roll-keadaan" }) {
  const k = PER[roll?.keadaan];
  if (!k) return null;
  return <StatusBadge status={k.key} tone={k.tone} icon={k.icon} label={roll.keadaan_label || k.label} title={roll.sebagian || undefined} testId={testId} />;
}
