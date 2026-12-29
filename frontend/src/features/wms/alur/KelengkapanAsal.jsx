/**
 * KelengkapanAsal — barang satu kiriman yang sudah tiba di tempat muat, per gudang asal: "Dari Gedung Woven 10 dari 10 roll, Dari Gedung Knitting
 * 4 dari 6 roll", lalu yang masih ditunggu. Dipakai Siap dimuat di komputer dan HP. `asal` dari `GET /logistics/siap-dimuat`,
 * `di` = nama tempat muatnya: lokasi yang sama tidak diulang.
 */
import { Clock } from "lucide-react";
import { BilahMaju } from "../../../components/Kotak";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";

export default function KelengkapanAsal({ asal = [], ditunggu = "", di = "", hp = false, testId = "asal" }) {
  if (!asal.length) return null;
  const kurang = asal.filter((a) => a.tiba < a.total).map((a) => `${a.total - a.tiba} roll dari ${gudangDekat(a.gudang, di)}`).join(" dan ");
  return (
    <div className={`grid gap-2 ${hp ? "kn-hp-info" : "text-fs-13"}`} data-testid={testId}>
      {asal.map((a) => (
        <div key={a.warehouse_id} data-testid={`${testId}-${a.warehouse_id}`} data-lengkap={a.tiba >= a.total}>
          <p className="flex items-baseline justify-between gap-3"><span className="min-w-0 break-words font-medium">Dari {gudangDekat(a.gudang, di)}</span>
            <span className={`shrink-0 whitespace-nowrap font-semibold tabular-nums ${a.tiba >= a.total ? "text-kn-success-text" : "text-kn-warning-text"}`}>{a.tiba} dari {a.total} roll</span></p>
          <BilahMaju persen={a.total ? (a.tiba / a.total) * 100 : 0} jalan className="mt-1 h-1.5" />
          {a.dibawa > 0 && <p className={hp ? "kn-hp-support" : "text-fs-12 text-kn-text-2"}>{a.dibawa} roll sedang dibawa ke sini</p>}
        </div>))}
      {ditunggu && <p className="flex items-start gap-1.5 text-kn-warning-text" data-testid={`${testId}-ditunggu`}><Clock size={15} className="mt-0.5 shrink-0" aria-hidden="true" />Menunggu {kurang || ditunggu}</p>}
    </div>
  );
}
