/**
 * Gambar rak (T-40). `GambarZona` = semua rak satu zona dalam ukuran kecil, tiap titik satu kotak; `GambarLemari` = tampak depan satu rak:
 * baris = tingkat, tiap kotak dengan jumlah roll dan sisa tempatnya. Tingkat paling atas digambar paling atas, seperti raknya; petak lantai digambar berurutan.
 */
import { Fragment } from "react";
import KNPager from "../../../components/KNPager";
import usePagedRows from "../../../hooks/usePagedRows";
import { formatQty } from "../../../utils/formatters";
import { fmtUnits } from "./locUtils";
import { bagianDi, KEADAAN_BIN, keadaanBin, teksSisa } from "./susunan";

const urutGambar = (l) => (l.lantai ? l.rak : [...l.rak].reverse());
const ketBin = (b, sorot) => bagianDi([b.kode, `${formatQty(b.roll)} roll`, teksSisa(b), KEADAAN_BIN[keadaanBin(b)].label, sorot && `${formatQty(b.milik)} ${sorot}`]);

/** Arti warnanya; hanya keadaan yang memang ada di gambar. */
export function ArtiWarna({ jumlah, onIsiBatas }) {
  const ada = [["kosong", jumlah.bin > jumlah.terisi], ["terisi", jumlah.terisi > jumlah.penuh], ["penuh", jumlah.penuh > 0]].filter(([, x]) => x);
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-12 text-kn-text-2" data-testid="lp-arti-warna">
      {ada.map(([k]) => <li key={k} className="inline-flex items-center gap-1.5"><span className="kn-bin-kecil !w-4" data-isi={k} aria-hidden="true" />{KEADAAN_BIN[k].label}</li>)}
      {jumlah.tanpaBatas > 0 && <li>{jumlah.tanpaBatas === jumlah.bin ? "Batas isi kotak belum diatur, jadi sisa tempatnya belum terhitung." : `${formatQty(jumlah.tanpaBatas)} kotak belum punya batas isi.`}
        {onIsiBatas && <button type="button" className="link-button ml-1.5" data-testid="lp-isi-batas" onClick={onIsiBatas}>Isi batasnya</button>}</li>}
    </ul>
  );
}

function KotakLemari({ lemari: r, sorot, onPilih }) {
  const j = r.jumlah;
  return (
    <button type="button" className="kn-lemari" data-testid={`lp-lemari-${r.id}`} onClick={() => onPilih(r)}>
      <span className="flex items-baseline justify-between gap-2">
        <b className="min-w-0 truncate" title={r.nama}>{r.nama}</b>
        <span className="shrink-0 tabular-nums text-kn-text-2">{formatQty(sorot ? j.milik : j.roll)} roll</span>
      </span>
      <span className="grid gap-1" aria-hidden="true">
        {urutGambar(r).map((l) => (
          <span key={l.id} className="grid auto-cols-fr grid-flow-col gap-1">
            {l.bins.map((b) => <span key={b.id} className="kn-bin-kecil" data-isi={keadaanBin(b)} data-redup={sorot && b.roll && !b.milik ? "" : undefined} title={ketBin(b, sorot)} />)}
          </span>
        ))}
      </span>
      <span className="text-fs-12 text-kn-text-2">{j.bin === 0 ? "Tanpa kotak" : bagianDi([`${formatQty(j.bin - j.terisi)} kotak kosong`, j.batas > 0 && `sisa ${formatQty(j.sisa)} tempat`])}</span>
    </button>
  );
}

export function GambarZona({ zona, sorot, onPilih }) {
  const { pageRows, pager } = usePagedRows(zona.lemari, { pageSize: 48, testId: "lp-lemari-pager", label: "rak" });
  return (
    <>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(168px,1fr))] gap-2.5 p-3.5" data-testid="lp-gambar-zona">
        {pageRows.map((r) => <KotakLemari key={r.id} lemari={r} sorot={sorot} onPilih={onPilih} />)}
      </div>
      {pager}
    </>
  );
}

function KotakBin({ b, sorot, aktif, onPilih }) {
  const redup = sorot && b.roll > 0 && !b.milik;
  return (
    <button type="button" className="kn-bin" data-testid={`lp-kotak-${b.id}`} data-isi={keadaanBin(b)} data-redup={redup ? "" : undefined} aria-pressed={aktif}
      title={bagianDi([ketBin(b, sorot), b.roll > 0 && fmtUnits(b.satuan), b.fungsi])} onClick={() => onPilih(b)}>
      <small className="block truncate font-mono">{b.kode}</small>
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        {b.roll > 0 ? <b className="tabular-nums">{sorot ? `${formatQty(b.milik)} dari ${formatQty(b.roll)}` : formatQty(b.roll)}</b> : <small>Kosong</small>}
        {(b.roll > 0 || b.batas) && <small>{bagianDi([b.roll > 0 && !sorot && "roll", teksSisa(b)])}</small>}
      </span>
      {b.fungsi && <small className="block truncate">{b.fungsi}</small>}
    </button>
  );
}

export function GambarLemari({ lemari, sorot, binAktif, onPilih }) {
  return (
    <div className="grid gap-y-2 p-3.5 sm:grid-cols-[auto_minmax(0,1fr)] sm:gap-x-3" data-testid="lp-gambar-lemari">
      {urutGambar(lemari).map((l) => (
        <Fragment key={l.id}>
          <span className="self-center text-fs-13 font-semibold text-kn-text-2 max-sm:mt-1 sm:max-w-[96px]">{l.nama}</span>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(88px,1fr))] gap-1.5">
            {l.bins.map((b) => <KotakBin key={b.id} b={b} sorot={sorot} aktif={b.id === binAktif} onPilih={onPilih} />)}
            {!l.bins.length && <span className="self-center text-fs-13 text-kn-text-2">Tanpa kotak</span>}
          </div>
        </Fragment>
      ))}
    </div>
  );
}
