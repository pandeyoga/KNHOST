/**
 * Kiri layar Susunan gudang: roll yang belum punya rak di paling atas (kerja pertama orang gudang), lalu zona beserta raknya, dan jumlah seluruh gudang di
 * bawah. Satu tempat untuk angkanya: tidak diulang di kartu atau tab lain.
 */
import { ChevronDown, ChevronRight, MapPinOff, PackageOpen } from "lucide-react";
import { BilahMaju, Kotak } from "../../../components/Kotak";
import { formatQty } from "../../../utils/formatters";
import { bagianDi } from "./susunan";

export const BELUM = "belum";   // pilihan "belum punya rak"
export const YATIM = "yatim";   // pilihan "alamat tak terdaftar"

/** Roll di luar rak: belum ditaruh, atau raknya sudah tidak ada. `angka` = { rolls, ket }. */
function BarisLuar({ kunci, testId, ikon: Ikon, nama, angka, aktif, onPilih }) {
  return (
    <button type="button" data-testid={testId} aria-current={aktif || undefined} onClick={() => onPilih({ zona: kunci })}
      data-luar="" className={`kn-baris-peta ${aktif ? "row-focus" : ""}`}>
      <Ikon size={15} className={`shrink-0 ${angka.rolls ? "text-kn-warning-text" : "text-kn-text-2"}`} aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <b className={`block leading-snug ${aktif ? "text-kn-action" : ""}`}>{nama}</b>
        {angka.ket && <span className="block text-fs-12 text-kn-text-2">{angka.ket}</span>}
      </span>
      <span className="shrink-0 font-semibold tabular-nums">{formatQty(angka.rolls)} roll</span>
    </button>
  );
}

function BarisZona({ zona: z, terbuka, aktif, sorot, onPilih }) {
  const Panah = terbuka ? ChevronDown : ChevronRight;
  return (
    <button type="button" data-testid={`lp-zona-${z.id}`} aria-expanded={terbuka} aria-current={aktif || undefined} onClick={() => onPilih({ zona: z.id })}
      className={`kn-baris-peta ${aktif ? "row-focus" : ""}`}>
      <Panah size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <b className={`block leading-snug ${aktif ? "text-kn-action" : "text-kn-text"}`}>{z.nama || "Zona tanpa nama"}</b>
        <span className="block text-fs-12 text-kn-text-2">{formatQty(z.lemari.length)} rak, {formatQty(z.jumlah.bin - z.jumlah.terisi)} kotak kosong</span>
      </span>
      <span className="shrink-0 text-right text-fs-13 font-semibold tabular-nums">{formatQty(sorot ? z.jumlah.milik : z.jumlah.roll)} roll</span>
    </button>
  );
}

function BarisLemari({ lemari: r, aktif, sorot, onPilih }) {
  const j = r.jumlah, persen = j.batas ? (j.roll / j.batas) * 100 : j.bin ? (j.terisi / j.bin) * 100 : 0;
  return (
    <button type="button" data-testid={`lp-baris-${r.id}`} aria-current={aktif || undefined} onClick={() => onPilih({ zona: r.zona, lemari: r.id })}
      title={j.batas ? `${formatQty(j.roll)} dari ${formatQty(j.batas)} tempat` : `${formatQty(j.terisi)} dari ${formatQty(j.bin)} kotak terisi`}
      data-anak="" className={`kn-baris-peta ${aktif ? "row-focus" : ""}`}>
      <span className={`min-w-0 flex-1 truncate ${aktif ? "font-bold text-kn-action" : "text-kn-text"}`}>{r.nama || "Rak tanpa nama"}</span>
      <BilahMaju persen={persen} baik={!j.penuh} className="h-1.5 !w-12 shrink-0" />
      <span className="w-14 shrink-0 text-right tabular-nums text-kn-text-2">{formatQty(sorot ? j.milik : j.roll)}</span>
    </button>
  );
}

export default function DaftarZona({ pohon, pilih, sorot, belum, yatim, diRak, onPilih }) {
  const j = pohon.reduce((t, z) => ({ bin: t.bin + z.jumlah.bin, terisi: t.terisi + z.jumlah.terisi, sisa: t.sisa + z.jumlah.sisa, batas: t.batas + z.jumlah.batas }), { bin: 0, terisi: 0, sisa: 0, batas: 0 });
  return (
    <Kotak tepi testId="lp-daftar-zona" aria-label="Zona dan rak" className="flex min-h-0 flex-1 flex-col" kelasIsi="flex min-h-0 flex-1 flex-col">
      <div className="kn-kepala-baris flex min-h-[38px] shrink-0 items-center justify-between px-3"><span>Zona dan rak</span><span>Isi</span></div>
      <BarisLuar kunci={BELUM} testId="lp-pilih-belum" ikon={PackageOpen} nama="Belum punya rak" angka={belum} aktif={pilih.zona === BELUM} onPilih={onPilih} />
      {(yatim.rolls > 0 || pilih.zona === YATIM) && <BarisLuar kunci={YATIM} testId="lp-pilih-yatim" ikon={MapPinOff} nama="Alamat tak terdaftar" angka={yatim} aktif={pilih.zona === YATIM} onPilih={onPilih} />}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {pohon.map((z) => {
          const terbuka = pilih.zona === z.id;
          return (
            <section key={z.id} aria-label={z.nama}>
              <BarisZona zona={z} terbuka={terbuka} aktif={terbuka && !pilih.lemari} sorot={sorot} onPilih={onPilih} />
              {terbuka && z.lemari.map((r) => <BarisLemari key={r.id} lemari={r} aktif={pilih.lemari === r.id} sorot={sorot} onPilih={onPilih} />)}
            </section>
          );
        })}
      </div>
      <div className="flex shrink-0 items-center gap-2 border-t border-kn-divider bg-[var(--kn-side)] px-3 py-2 text-fs-13" data-testid="lp-seluruh">
        <span className="min-w-0 flex-1">
          <b className="block leading-snug">Seluruh rak</b>
          <span className="block text-fs-12 text-kn-text-2">{bagianDi([`${formatQty(j.terisi)} dari ${formatQty(j.bin)} kotak terisi`, j.batas > 0 && `sisa ${formatQty(j.sisa)} tempat`])}{diRak.ket && <span className="block">{diRak.ket}</span>}</span>
        </span>
        <span className="shrink-0 font-semibold tabular-nums">{formatQty(diRak.rolls)} roll</span>
      </div>
    </Kotak>
  );
}
