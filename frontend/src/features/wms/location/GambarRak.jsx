/**
 * Tampak depan satu rak yang bertingkat: baris = tingkat dari bawah ke atas, tiap kotak dengan jumlah roll dan sisa tempatnya. Rak tanpa tingkat tidak
 * digambar di sini: rollnya langsung tampil. Petak lantai digambar berurutan.
 */
import { Fragment } from "react";
import { formatQty } from "../../../utils/formatters";
import { ARTI_WARNA, warnaIsi } from "./denah";
import { fmtUnits } from "./locUtils";
import { bagianDi, teksSisa } from "./susunan";

const urutGambar = (l) => (l.lantai ? l.rak : [...l.rak].reverse());
const SEJAJAR = 8;   // sampai sekian kotak digambar sebaris, seperti raknya; lebih dari itu turun baris
const nomorKotak = (kode) => String(kode || "").split("-").pop() || "?";   // "W01-L4-03" → "03"; kode lengkapnya di kepala rinciannya

/** Arti warnanya; hanya keadaan yang memang ada di denah. */
export function ArtiWarna({ ada, tanpaBatas = 0, onIsiBatas }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-12 text-kn-text-2" data-testid="lp-arti-warna">
      {ARTI_WARNA.filter(([k]) => ada.has(k)).map(([k, label]) => <li key={k} className="inline-flex items-center gap-1.5"><span className="kn-contoh-warna" data-isi={k} aria-hidden="true" />{label}</li>)}
      {tanpaBatas > 0 && onIsiBatas && <li><button type="button" className="link-button" data-testid="lp-isi-batas" onClick={onIsiBatas}>Isi batasnya</button></li>}
    </ul>
  );
}

function KotakBin({ b, sorot, aktif, onPilih }) {
  const redup = sorot && b.roll > 0 && !b.milik;
  return (
    <button type="button" className="kn-bin" data-testid={`lp-kotak-${b.id}`} data-isi={warnaIsi(b)} data-redup={redup ? "" : undefined} data-cocok={sorot && b.milik > 0 ? "" : undefined} aria-pressed={aktif}
      aria-label={bagianDi([b.kode, `${formatQty(b.roll)} roll`])} title={bagianDi([b.kode, `${formatQty(b.roll)} roll`, teksSisa(b), b.roll > 0 && fmtUnits(b.satuan), b.fungsi])} onClick={() => onPilih(b)}>
      <small className="block truncate font-mono">{nomorKotak(b.kode)}</small>
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        {b.roll > 0 ? <b className="tabular-nums">{sorot ? `${formatQty(b.milik)} dari ${formatQty(b.roll)}` : `${formatQty(b.roll)}${b.batas ? `/${formatQty(b.batas)}` : ""}`}</b> : <small>Kosong</small>}
        {b.roll > 0 && !b.batas && !sorot && <small>roll</small>}
      </span>
      {b.fungsi && <small className="block truncate">{b.fungsi}</small>}
    </button>
  );
}

export default function GambarRak({ lemari, sorot, binAktif, onPilih }) {
  const banyak = Math.max(1, ...lemari.rak.map((l) => l.bins.length));
  return (
    <div className="grid grid-cols-1 gap-y-2 p-3.5 sm:grid-cols-[auto_minmax(0,1fr)] sm:gap-x-3" data-testid="lp-gambar-lemari">
      {urutGambar(lemari).map((l) => (
        <Fragment key={l.id}>
          <span className="self-center text-fs-13 font-semibold text-kn-text-2 max-sm:mt-1 sm:max-w-[96px]">{l.nama}</span>
          <div className="grid gap-1.5 border-b-4 border-[color:var(--kn-line)] pb-1.5" style={{ gridTemplateColumns: banyak <= SEJAJAR ? `repeat(${banyak}, minmax(0, 1fr))` : "repeat(auto-fill, minmax(64px, 1fr))" }}>
            {l.bins.map((b) => <KotakBin key={b.id} b={b} sorot={sorot} aktif={b.id === binAktif} onPilih={onPilih} />)}
            {!l.bins.length && <span className="self-center text-fs-13 text-kn-text-2">Tanpa kotak</span>}
          </div>
        </Fragment>
      ))}
    </div>
  );
}
