/**
 * PanelPekerjaan — rincian satu pekerjaan di kanan Meja Peran (T-08): kepala (nomor, status, umur, urutan), isinya, lalu tombol kerjanya.
 *
 * `onKembali` = tombol Kembali di layar sempit yang kepalanya tidak menyediakannya.
 * `form` = dialog kerja yang sama dengan layar lain (`FormModal`), digambar di tempat lewat `FormDiPanelContext`; tombol dan galatnya
 * tampil di kaki panel. Tanpa `form`: rincian baris (`IsiRincian`) dan tombol aksi mejanya.
 * `aksi.selalu` = tombol meja tetap digambar walau ada `form` (unduh semua dokumen: isinya panel dokumen, bukan form bertombol).
 * `terkunci` = kalimat simpanan yang baru berhasil: isinya dilepas sampai data barunya tiba. `hilang` = barisnya sudah tidak ada di antrean karena
 * sebab lain: isinya tetap terbaca, tombolnya mati (satu `fieldset` untuk tombol form mana pun), dan tombol utamanya "Lanjut".
 * `kunci` = satu kali pekerjaan dibuka. Penolakan terakhir selama itu tetap terbaca walau form-nya berganti (`titipGalat`).
 * `jeda` = pekerjaan ini terbuka sendiri sesudah yang sebelumnya selesai: tombolnya berada di titik yang sama dengan yang baru ditekan, jadi
 * seluruh kaki panel diam sampai 1 detik tanpa ketukan.
 * Orang yang tidak berhak tetap melihat isinya; tombolnya mati dan `berhak` menyebut siapa yang bisa mengerjakannya.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, ChevronLeft, ChevronRight, ExternalLink, Info, Loader2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import { FormDiPanelContext } from "../../../context/FormDiPanelContext";
import { ageClass } from "../../sales_admin/DeskQueueCard";
import { ageText, badgeGroup, badgeLabel } from "../../sales_admin/workDeskApi";
import { NADA } from "../../sales/mobile/mdMobileParts";
import { IsiRincian } from "../DeskRowDetail";
import { tanggalBiasa } from "../deskText";
import { Blok } from "./bagianKerja";

/** Kaki panel menempel tepat di atas bilah menu bawah: di aplikasi HP isinya digulir di dalam kerangkanya (jarak bawah 100 px), di layar lain
 *  halamannya sendiri yang digulir dan bilah menunya (61 px) hanya ada di layar sempit. */
const KAKI_HP = { aplikasi: "sticky -bottom-10 z-10", halaman: "sticky bottom-[61px] z-10 md:bottom-0" };

/** Pasangan nama dan nilai dari panel dokumen bersama disejajarkan di panel ini: kolom namanya sama lebar, seperti `Pasangan` di form kerjanya. */
const SEJAJAR = "[&_dl:not([data-testid$=totals])>div]:!grid [&_dl:not([data-testid$=totals])>div]:!grid-cols-[124px_minmax(0,1fr)] [&_dl:not([data-testid$=totals])>div]:!gap-2 [&_dl:not([data-testid$=totals])>div]:!items-start [&_dl:not([data-testid$=totals])]:!gap-y-2 [&_dl:not([data-testid$=totals])]:!grid-cols-[repeat(auto-fit,minmax(min(100%,19rem),1fr))] [&_dd_.link-button]:!px-0 [&_dt]:!text-fs-13 [&_dd]:font-medium";

const TANPA_TOLAK = { form: "", teks: "", lepas: false };

/** Lama tombol kerja diam sesudah pindah sendiri; dihitung ulang tiap kali masih ditekan. */
export const JEDA_PINDAH_MS = 1000;

/** `kunci` kosong = tidak ada jeda. → [masih diam, ulangi hitungannya] */
function useJeda(kunci) {
  const [lewat, setLewat] = useState("");
  const jam = useRef(null);
  const mulai = useCallback(() => { clearTimeout(jam.current); jam.current = setTimeout(() => setLewat(kunci), JEDA_PINDAH_MS); }, [kunci]);
  useEffect(() => { if (kunci) mulai(); return () => clearTimeout(jam.current); }, [kunci, mulai]);
  return [!!kunci && lewat !== kunci, mulai];
}

export const LencanaBaris = ({ badge, testId }) => (badge ? <StatusBadge status={badge} tone={NADA[badgeGroup(badge)]} label={badgeLabel(badge)} testId={testId} /> : null);

export default function PanelPekerjaan({
  row, queue, kunci = "", jeda = false, urutan = "", bisaMundur, bisaMaju, onGeser, kabar, hilang = false, terkunci = "", form, rapat = false, aksi, lain = [], berhak = "", onBukaPenuh,
  labelPenuh = "Buka layar penuh", currentUser, onAction, onOpenFull, hp = false, onKembali, testPrefix: p,
}) {
  const [kaki, setKaki] = useState(null);
  const [galat, setGalat] = useState(null);
  const [tolak, setTolak] = useState(TANPA_TOLAK);   // `lepas` = form yang menitipkannya sudah tidak tampil
  const titipGalat = useCallback((form, teks, tampil) => setTolak((x) => (teks ? { form, teks, lepas: !tampil } : x.form === form ? TANPA_TOLAK : x)), []);
  useEffect(() => { setTolak(TANPA_TOLAK); }, [kunci]);
  const nilai = useMemo(() => ({ kaki, galat, rapat, titipGalat }), [kaki, galat, rapat, titipGalat]);
  const [diam, ulangJeda] = useJeda(jeda ? kunci : "");
  const mati = hilang || !!terkunci;
  const adaUmur = (row.age_days !== undefined && row.age_days !== null && row.age_days !== "") || row.age_kind === "overdue";
  const pihak = tanggalBiasa(row.number ? (row._judulUtuh || row.title) : row.subtitle);
  return (
    <div data-testid={`${p}-kerja`} className={`flex min-h-0 min-w-0 flex-col ${hp ? "" : "border-l border-[color:var(--kn-line)]"}`}>
      <header className="section-head min-h-[58px] shrink-0 !py-2">
        {onKembali && <IconButton icon={ArrowLeft} label="Kembali ke daftar pekerjaan" testId={`${p}-kerja-kembali`} onClick={onKembali} />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 className="kn-modal-title" data-testid={`${p}-kerja-nomor`}>{row.number || row.title || "Rincian"}</h3>
            <LencanaBaris badge={row.badge} testId={`${p}-kerja-status`} />
            {adaUmur && <span className={`text-fs-13 font-medium ${ageClass(row)}`}>{ageText(row)}</span>}
          </div>
          <p className="kn-modal-subtitle truncate" data-testid={`${p}-kerja-pihak`} title={typeof pihak === "string" ? pihak : undefined}>{pihak}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className={`kn-pager-info max-[1399px]:hidden ${onKembali ? "sm:max-lg:!inline" : "max-lg:!inline"}`} data-testid={`${p}-kerja-urutan`}>{urutan}</span>
          <IconButton icon={ChevronLeft} kecil={!hp} label="Sebelumnya" testId={`${p}-kerja-sebelum`} disabled={!bisaMundur} onClick={() => onGeser(-1)} />
          <IconButton icon={ChevronRight} kecil={!hp} label="Berikutnya" testId={`${p}-kerja-sesudah`} disabled={!bisaMaju} onClick={() => onGeser(1)} />
        </div>
      </header>
      <div className={hp ? "" : "min-h-0 flex-1 overflow-y-auto"} data-testid={`${p}-kerja-isi`}>
        {terkunci ? (
          <div className="notice-bar success !mx-3.5 !mb-3 mt-3" role="status" data-testid={`${p}-terkunci`}>
            <Loader2 size={16} className="animate-spin" aria-hidden="true" /><span>{terkunci} Memuat keadaan terbaru…</span>
          </div>
        ) : kabar && (
          <div className={`notice-bar ${kabar.nada || "success"} !mx-3.5 !mb-0 mt-3`} role="status" data-testid={`${p}-kabar`}>
            {kabar.nada === "info" ? <Info size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}<span>{kabar.teks}</span>
          </div>
        )}
        {berhak && (
          <div className="notice-bar info !mx-3.5 !mb-0 mt-3" data-testid={`${p}-berhak`}><Info size={16} aria-hidden="true" /><span>{berhak}</span></div>
        )}
        {!terkunci && <div>
          {form
            ? <FormDiPanelContext.Provider value={nilai}>{form}</FormDiPanelContext.Provider>
            : <Blok className={SEJAJAR}><IsiRincian diPanel row={row} queue={queue} testPrefix={p} currentUser={currentUser} onAction={onAction} onClose={() => {}} onOpenFull={onOpenFull} /></Blok>}
        </div>}
      </div>
      <footer aria-busy={diam || undefined} className={`rt-foot shrink-0 ${hp ? KAKI_HP[onKembali ? "halaman" : "aplikasi"] : "relative"}`}>
        {diam && (
          <div className="absolute inset-0 z-10 cursor-wait" role="status" data-testid={`${p}-jeda`} onPointerDown={ulangJeda}>
            <span className="sr-only">Pekerjaan berikutnya terbuka. Tombolnya aktif sebentar lagi.</span>
            <span className="absolute inset-x-0 top-0 h-[3px] animate-pulse bg-kn-action motion-reduce:animate-none" aria-hidden="true" />
          </div>
        )}
        <div ref={setGalat} className="empty:hidden" />
        {tolak.teks && tolak.lepas && <p data-testid={`${p}-penolakan`} role="alert" className="kn-modal-error">{tolak.teks}</p>}
        <div className={`flex flex-wrap items-center justify-end gap-2 ${diam ? "opacity-60" : ""}`}>
          {onBukaPenuh && (
            <Button jenis="teks" icon={ExternalLink} className="mr-auto" title={labelPenuh} aria-label={labelPenuh} testId={`${p}-detail-open-full`} onClick={onBukaPenuh}>
              <span className="max-[1399px]:hidden">{labelPenuh}</span>
            </Button>
          )}
          <span className="flex min-w-0 flex-wrap items-center justify-end gap-2 max-sm:flex-1">
            {!terkunci && lain.map((a, n) => (
              <Button key={a.label} testId={`${p}-detail-action-${n}`} disabled={a.mati || hilang || diam}
                className={a.bahaya ? "!text-kn-danger-text" : ""} onClick={a.onClick}>{a.label}</Button>
            ))}
            {!mati && !hp && (bisaMundur || bisaMaju) && <Button testId={`${p}-lewati`} disabled={!bisaMaju} onClick={() => onGeser(1)}>Lewati dulu</Button>}
            {/* Tombol form mana pun mati bersama-sama begitu barisnya hilang dari antrean. */}
            <fieldset ref={setKaki} disabled={mati || diam} className="contents" data-testid={`${p}-kaki-form`} />
            {hilang && <Button jenis="utama" data-kerja-utama testId={`${p}-lanjut-berikutnya`} onClick={() => onGeser(1)}>Lanjut</Button>}
            {!mati && (!form || aksi?.selalu) && aksi && (
              <Button jenis="utama" data-kerja-utama sibuk={aksi.sibuk} disabled={aksi.mati || diam} testId={`${p}-detail-action`} onClick={aksi.onClick}>
                {aksi.label}{aksi.pindah && <ArrowRight size={14} aria-hidden="true" data-testid={`${p}-detail-action-nav`} />}
              </Button>
            )}
          </span>
        </div>
      </footer>
    </div>
  );
}
