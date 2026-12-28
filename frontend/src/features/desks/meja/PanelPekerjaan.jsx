/**
 * PanelPekerjaan — rincian satu pekerjaan di kanan Meja Peran (T-08): kepala (nomor, status, umur, urutan), isinya, lalu tombol kerjanya.
 *
 * `form` = dialog kerja yang sama dengan layar lain (`FormModal`), digambar di tempat lewat `FormDiPanelContext`; tombol dan galatnya
 * tampil di kaki panel. Tanpa `form`: rincian baris (`IsiRincian`) dan tombol aksi mejanya.
 * Orang yang tidak berhak tetap melihat isinya; tombolnya mati dan `berhak` menyebut siapa yang bisa mengerjakannya.
 */
import { useCallback, useMemo, useRef, useState } from "react";
import { ArrowRight, CheckCircle2, ChevronLeft, ChevronRight, ExternalLink, Info } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import { FormDiPanelContext } from "../../../context/FormDiPanelContext";
import { ageClass } from "../../sales_admin/DeskQueueCard";
import { ageText, badgeGroup, badgeLabel } from "../../sales_admin/workDeskApi";
import { NADA } from "../../sales/mobile/mdMobileParts";
import { IsiRincian } from "../DeskRowDetail";
import { Blok } from "./bagianKerja";

export const LencanaBaris = ({ badge, testId }) => (badge ? <StatusBadge status={badge} tone={NADA[badgeGroup(badge)]} label={badgeLabel(badge)} testId={testId} /> : null);

export default function PanelPekerjaan({
  row, queue, ke, dari, onGeser, kabar, form, rapat = false, aksi, lain = [], berhak = "", onBukaPenuh, labelPenuh = "Buka layar penuh", jagaRef,
  currentUser, onAction, onOpenFull, hp = false, testPrefix: p,
}) {
  const [kaki, setKaki] = useState(null);
  const [galat, setGalat] = useState(null);
  const badan = useRef(null);
  const jaga = useCallback((f) => { jagaRef.current = f; return () => { if (jagaRef.current === f) jagaRef.current = null; }; }, [jagaRef]);
  const nilai = useMemo(() => ({ kaki, galat, jaga, rapat }), [kaki, galat, jaga, rapat]);
  const adaUmur = (row.age_days !== undefined && row.age_days !== null && row.age_days !== "") || row.age_kind === "overdue";
  const pihak = row.number ? (row._judulUtuh || row.title) : row.subtitle;
  return (
    <div data-testid={`${p}-kerja`} className={`flex min-h-0 min-w-0 flex-col ${hp ? "" : "border-l border-[color:var(--kn-line)]"}`}>
      <header className="section-head min-h-[58px] shrink-0 !py-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 className="kn-modal-title" data-testid={`${p}-kerja-nomor`}>{row.number || row.title || "Rincian"}</h3>
            <LencanaBaris badge={row.badge} testId={`${p}-kerja-status`} />
            {adaUmur && <span className={`text-fs-13 font-medium ${ageClass(row)}`}>{ageText(row)}</span>}
          </div>
          <p className="kn-modal-subtitle truncate" data-testid={`${p}-kerja-pihak`} title={typeof pihak === "string" ? pihak : undefined}>{pihak}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="kn-pager-info max-[1399px]:hidden max-lg:!inline" data-testid={`${p}-kerja-urutan`}>{ke} dari {dari}</span>
          <IconButton icon={ChevronLeft} kecil={!hp} label="Sebelumnya" testId={`${p}-kerja-sebelum`} disabled={ke <= 1} onClick={() => onGeser(-1)} />
          <IconButton icon={ChevronRight} kecil={!hp} label="Berikutnya" testId={`${p}-kerja-sesudah`} disabled={ke >= dari} onClick={() => onGeser(1)} />
        </div>
      </header>
      <div ref={badan} className={hp ? "" : "min-h-0 flex-1 overflow-y-auto"} data-testid={`${p}-kerja-isi`}>
        {kabar && (
          <div className={`notice-bar ${kabar.nada || "success"} !mx-3.5 !mb-0 mt-3`} role="status" data-testid={`${p}-kabar`}>
            {kabar.nada === "info" ? <Info size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}<span>{kabar.teks}</span>
          </div>
        )}
        {berhak && (
          <div className="notice-bar info !mx-3.5 !mb-0 mt-3" data-testid={`${p}-berhak`}><Info size={16} aria-hidden="true" /><span>{berhak}</span></div>
        )}
        {form
          ? <FormDiPanelContext.Provider value={nilai}>{form}</FormDiPanelContext.Provider>
          : <Blok><IsiRincian row={row} queue={queue} testPrefix={p} currentUser={currentUser} onAction={onAction} onClose={() => {}} onOpenFull={onOpenFull} /></Blok>}
      </div>
      <footer className={`rt-foot shrink-0 ${hp ? "sticky bottom-0 z-10" : ""}`}>
        <div ref={setGalat} className="empty:hidden" />
        <div className="flex items-center gap-2">
          {onBukaPenuh && (
            <Button jenis="teks" icon={ExternalLink} title={labelPenuh} aria-label={labelPenuh} testId={`${p}-detail-open-full`} onClick={onBukaPenuh}>
              <span className="max-[1399px]:hidden">{labelPenuh}</span>
            </Button>
          )}
          <span className="ml-auto flex min-w-0 items-center gap-2 max-sm:flex-1 max-sm:justify-end">
            {lain.map((a) => (
              <Button key={a.label} testId={`${p}-detail-action-${a.kunci || a.label.toLowerCase().replace(/\W+/g, "-")}`} disabled={a.mati}
                className={a.bahaya ? "!text-kn-danger-text" : ""} onClick={a.onClick}>{a.label}</Button>
            ))}
            {dari > 1 && !hp && <Button testId={`${p}-lewati`} disabled={ke >= dari} onClick={() => onGeser(1)}>Lewati dulu</Button>}
            <span ref={setKaki} className="contents" />
            {!form && aksi && (
              <Button jenis="utama" data-kerja-utama sibuk={aksi.sibuk} disabled={aksi.mati} testId={`${p}-detail-action`} onClick={aksi.onClick}>
                {aksi.label}{aksi.pindah && <ArrowRight size={14} aria-hidden="true" data-testid={`${p}-detail-action-nav`} />}
              </Button>
            )}
          </span>
        </div>
      </footer>
    </div>
  );
}
