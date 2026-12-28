/** Daftar semua antrean Meja Peran, dikelompokkan menurut akibatnya (U13; kelompok dan urutannya dari server). Yang kosong diringkas di bawah. */
import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronUp } from "lucide-react";
import { Kotak } from "../../../components/Kotak";
import { ageClass } from "../../sales_admin/DeskQueueCard";
import { queueMeta } from "../../sales_admin/workDeskApi";
import { ringkasAntrean, umurAntrean } from "./mejaTeks";

function BarisAntrean({ q, aktif, onPilih, p }) {
  const { icon: Ikon } = queueMeta(q.id);
  return (
    <button type="button" data-testid={`${p}-queue-${q.id}`} aria-current={aktif || undefined} title={q.label} onClick={() => onPilih(q.id)}
      className={`flex min-h-[46px] w-full items-center gap-2.5 border-b border-kn-divider px-3 py-1 text-left text-fs-13 hover:bg-kn-neutral-soft min-[1400px]:px-3.5 min-[1560px]:min-h-[50px] max-lg:min-h-[56px] ${aktif ? "row-focus" : ""}`}>
      <span className="kn-modal-icon"><Ikon size={16} aria-hidden="true" /></span>
      <span className="min-w-0 flex-1">
        <b className={`block font-bold leading-snug ${aktif ? "text-kn-action" : "text-kn-text"}`}>{q.nama_pendek || q.label}</b>
        <span data-testid={`${p}-total-${q.id}`} className="block truncate text-fs-12 tabular-nums text-kn-text-2">{ringkasAntrean(q)}</span>
      </span>
      <span className="shrink-0 text-right">
        <b data-testid={`${p}-count-${q.id}`} className="block text-fs-16 font-bold leading-5 tabular-nums text-kn-text">{q.count}</b>
        <span data-testid={`${p}-oldest-${q.id}`} className={`block text-fs-12 tabular-nums ${ageClass({ age_days: q.oldest_age_days })}`}>{umurAntrean(q)}</span>
      </span>
    </button>
  );
}

export default function DaftarAntrean({ berisi, kosong, kelompok, aktifId, onPilih, testPrefix: p }) {
  const [buka, setBuka] = useState(false);
  return (
    <Kotak tepi testId={`${p}-daftar-antrean`} aria-label="Daftar antrean" className="flex min-h-0 flex-col" kelasIsi="flex min-h-0 flex-1 flex-col">
      <div className="kn-kepala-baris flex min-h-[38px] shrink-0 items-center justify-between px-3.5"><span>Antrean</span><span>Menunggu</span></div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {kelompok.map((k) => {
          const isi = berisi.filter((q) => q.kelompok === k.id);
          if (!isi.length) return null;
          return (
            <section key={k.id} data-testid={`${p}-kelompok-${k.id}`} aria-label={k.nama}>
              <h3 className="flex justify-between border-b border-[color:var(--kn-line)] bg-[var(--kn-side)] px-3.5 py-1 text-fs-12 font-bold text-kn-neutral min-[1560px]:py-1.5">
                <span>{k.nama}</span><span className="tabular-nums">{isi.reduce((n, q) => n + (Number(q.count) || 0), 0)}</span>
              </h3>
              {isi.map((q) => <BarisAntrean key={q.id} q={q} aktif={q.id === aktifId} onPilih={onPilih} p={p} />)}
            </section>
          );
        })}
      </div>
      {kosong.length > 0 && (
        <div className="shrink-0 border-t border-[color:var(--kn-line)] bg-[var(--kn-side)]" data-testid={`${p}-kosong`}>
          <button type="button" className="kn-lipat-bagian !min-h-10 !px-3.5" aria-expanded={buka} data-testid={`${p}-kosong-buka`} onClick={() => setBuka((v) => !v)}>
            <CheckCircle2 size={16} className="text-kn-success-text" aria-hidden="true" />
            <span className="flex-1 font-semibold">{kosong.length} antrean kosong</span>
            {buka ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronUp size={14} aria-hidden="true" />}
          </button>
          {buka && (
            <ul className="max-h-[190px] overflow-y-auto pb-2.5 pl-[38px] pr-3.5 text-fs-13">
              {kosong.map((q) => <li key={q.id} data-testid={`${p}-queue-${q.id}`} title={q.hint || undefined}>{q.label}</li>)}
            </ul>
          )}
        </div>
      )}
    </Kotak>
  );
}
