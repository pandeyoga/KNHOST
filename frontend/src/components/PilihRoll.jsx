/**
 * PilihRoll (PP-17) — kain yang ada di gudang tetapi di luar "Tersedia", karena mutunya di bawah grade kode barangnya.
 * Satu kalimat di semua layar stok: "70 yard grade B, dipesan dengan memilih rollnya". Angkanya dari server
 * (`backend/services/stok_pilih_roll.py`): `{ qty, rolls, grades: [{ grade, qty, rolls }] }`. Yang tidak boleh melihat mutu tidak menerima `grades`.
 */
import { formatQty } from "../utils/formatters";

const BS = "BS";

export function kalimatPilihRoll(data, satuan = "") {
  if (!(Number(data?.qty) > 0)) return "";
  const q = (n) => `${formatQty(n)} ${satuan}`.trim();
  if (!data.grades?.length) return `${q(data.qty)} lagi, dipesan dengan memilih rollnya`;
  const pilih = data.grades.filter((g) => g.grade !== BS).map((g) => `${q(g.qty)} grade ${g.grade}`);
  const bs = data.grades.find((g) => g.grade === BS);
  return [pilih.length > 0 && `${pilih.join(" dan ")}, dipesan dengan memilih rollnya`, bs && `${q(bs.qty)} BS, dijual lewat pesanan BS`].filter(Boolean).join(". ");
}

/** Jumlah beberapa varian yang tampil sebagai satu pilihan (satuan sama); null = tidak ada. */
export function gabungPilihRoll(daftar) {
  const ada = daftar.filter((d) => Number(d?.qty) > 0);
  if (!ada.length) return null;
  const per = {};
  ada.flatMap((d) => d.grades || []).forEach((g) => { const p = per[g.grade] || { grade: g.grade, qty: 0, rolls: 0 }; per[g.grade] = { ...p, qty: Math.round((p.qty + g.qty) * 100) / 100, rolls: p.rolls + g.rolls }; });
  return { qty: Math.round(ada.reduce((n, d) => n + d.qty, 0) * 100) / 100, rolls: ada.reduce((n, d) => n + d.rolls, 0),
    ...(Object.keys(per).length ? { grades: Object.values(per) } : {}) };
}

export default function PilihRoll({ data, satuan = "", awalan = "", className = "text-fs-12", testId = "pilih-roll" }) {
  const isi = kalimatPilihRoll(data, satuan);
  return isi ? <p data-testid={testId} className={`text-left text-kn-text-2 ${className}`}>{awalan}{isi}.</p> : null;
}
