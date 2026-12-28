/** Semua antrean meja kosong: satu kabar baik, satu tombol utama, dan pekerjaan lain yang bisa dilakukan (rancangan T-08). */
import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, ChevronUp } from "lucide-react";
import Button from "../../../components/Button";
import { Kotak } from "../../../components/Kotak";

/** `utama` = { label, icon, onClick } · `lanjut` = [{ id, ikon, nama, ket, jumlah?, onClick }] · `queues` = semua antrean meja ini. */
export default function SemuaKosong({ judul, teks, utama, lanjut = [], queues = [], testPrefix: p }) {
  const [buka, setBuka] = useState(false);
  return (
    <Kotak tepi testId={`${p}-semua-kosong`} kelasIsi={lanjut.length > 0 ? "grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]" : "grid"}>
      <div className="grid content-center justify-items-start gap-2 px-6 py-5">
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-kn-success-soft text-kn-success-text"><CheckCircle2 size={24} aria-hidden="true" /></span>
        <h2 className="kn-modal-title">{judul}</h2>
        <p className="mb-1.5 max-w-[46ch] text-fs-13 text-kn-neutral">{teks}</p>
        <div className="flex flex-wrap items-center gap-2">
          {utama && <Button jenis="utama" icon={utama.icon} testId={`${p}-kosong-utama`} onClick={utama.onClick}>{utama.label}</Button>}
          <Button jenis="teks" testId={`${p}-kosong-buka`} aria-expanded={buka} onClick={() => setBuka((v) => !v)}>
            {buka ? "Tutup daftarnya" : `Lihat ${queues.length} antrean`}{buka ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
          </Button>
        </div>
      </div>
      {lanjut.length > 0 && (
        <div className="min-w-0 border-[color:var(--kn-line)] max-lg:border-t lg:border-l">
          <div className="section-head"><h2>Yang bisa dikerjakan sekarang</h2></div>
          {lanjut.map((x) => (
            <button key={x.id} type="button" data-testid={`${p}-lanjut-${x.id}`} onClick={x.onClick}
              className="flex min-h-14 w-full items-center gap-3 border-t border-kn-divider px-3.5 py-2 text-left text-fs-13 first-of-type:border-t-0 hover:bg-kn-action-soft">
              <span className="kn-modal-icon"><x.ikon size={16} aria-hidden="true" /></span>
              <span className="min-w-0 flex-1"><b className="block font-bold text-kn-text">{x.nama}</b><span className="block text-fs-12 text-kn-text-2">{x.ket}</span></span>
              {x.jumlah !== undefined && x.jumlah !== null && <b className="text-fs-16 tabular-nums">{x.jumlah}</b>}
              <ChevronRight size={16} className="shrink-0 text-kn-neutral" aria-hidden="true" />
            </button>
          ))}
        </div>
      )}
      {buka && (
        <ul data-testid={`${p}-kosong-nama`} className="col-span-full grid grid-cols-[repeat(auto-fill,minmax(290px,1fr))] gap-x-5 gap-y-1.5 border-t border-[color:var(--kn-line)] bg-[var(--kn-side)] px-6 pb-3.5 pt-3 text-fs-13">
          {queues.map((q) => <li key={q.id} title={q.hint || undefined} className="flex items-center gap-1.5"><CheckCircle2 size={14} className="shrink-0 text-kn-success-text" aria-hidden="true" />{q.label}</li>)}
        </ul>
      )}
    </Kotak>
  );
}
