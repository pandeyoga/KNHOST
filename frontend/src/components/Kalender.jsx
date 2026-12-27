// Kalender — satu kalender untuk semua isian tanggal (KNDatePicker, KNDateTimePicker). Judulnya dua tombol: bulan dan tahun, jadi
// tahun lain cukup dua klik (pemilik 26 Des, U-16); panah bulan sebelum/sesudah tetap ada. Pilihannya menggantikan isi kalender di
// tempat yang sama, bukan daftar melayang di atas jendela lain, supaya sama rapinya di HP.
import { useEffect, useRef, useState } from "react";
import { format, isValid, setMonth, setYear } from "date-fns";
import { id as localeId } from "date-fns/locale";
import { ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { Calendar } from "./ui/calendar";

const BULAN = Array.from({ length: 12 }, (_, i) => format(new Date(2026, i, 1), "MMMM", { locale: localeId }));
/** Rentang tahun: mengikuti batas isian; tanpa batas = 80 tahun ke belakang (tanggal lahir) sampai 10 tahun ke depan. */
export const rentangTahun = (minD, maxD, kini = new Date().getFullYear(), dipakai = kini) => {
  const awal = Math.min(isValid(minD) && minD ? minD.getFullYear() : kini - 80, dipakai);
  const akhir = Math.max(isValid(maxD) && maxD ? maxD.getFullYear() : kini + 10, dipakai);
  return Array.from({ length: Math.max(akhir - awal, 0) + 1 }, (_, i) => awal + i);
};

const Sel = ({ aktif, children, ...rest }) => <button type="button" className="kn-kalender-sel" aria-pressed={aktif} {...rest}>{children}</button>;

export default function Kalender({ value, onSelect, minD = null, maxD = null, className = "", testId }) {
  const dipilih = isValid(value) ? value : undefined;
  const [bulan, setBulan] = useState(dipilih || (isValid(maxD) && maxD && maxD < new Date() ? maxD : new Date()));
  const [pilih, setPilih] = useState("");   // "" kalender | "bulan" | "tahun"
  const daftar = useRef(null);
  const thn = bulan.getFullYear(), bln = bulan.getMonth();
  useEffect(() => {   // buka daftar tepat di bulan/tahun yang sedang dilihat
    const el = daftar.current?.querySelector('[aria-pressed="true"]');
    el?.scrollIntoView?.({ block: "center" }); el?.focus?.({ preventScroll: true });
  }, [pilih]);
  const geser = (n) => setBulan(new Date(thn, bln + n, 1));
  const diLuar = (b) => Boolean((minD && new Date(thn, b + 1, 0) < minD) || (maxD && new Date(thn, b, 1) > maxD));
  const batas = [...(isValid(minD) && minD ? [{ before: minD }] : []), ...(isValid(maxD) && maxD ? [{ after: maxD }] : [])];
  const judul = (jenis, teks) => (
    <button type="button" className="kn-kalender-judul" aria-expanded={pilih === jenis} data-testid={testId && `${testId}-${jenis}`}
      aria-label={`Pilih ${jenis}, sekarang ${teks}`} onClick={() => setPilih(pilih === jenis ? "" : jenis)}>{teks}<ChevronDown size={14} aria-hidden="true" /></button>);
  return (
    <div className={`kn-kalender ${className}`}>
      <div className="kn-kalender-kepala">
        <button type="button" className="kn-kalender-panah" aria-label="Bulan sebelumnya" disabled={diLuar(bln - 1)} onClick={() => geser(-1)}><ChevronLeft size={16} /></button>
        <span className="flex items-center gap-0.5">{judul("bulan", BULAN[bln])}{judul("tahun", thn)}</span>
        <button type="button" className="kn-kalender-panah" aria-label="Bulan berikutnya" disabled={diLuar(bln + 1)} onClick={() => geser(1)}><ChevronRight size={16} /></button>
      </div>
      {pilih === "bulan" && <div ref={daftar} className="kn-kalender-daftar" role="group" aria-label="Bulan">
        {BULAN.map((nama, i) => <Sel key={nama} aktif={i === bln} disabled={diLuar(i)} onClick={() => { setBulan(setMonth(new Date(thn, 0, 1), i)); setPilih(""); }}>{nama}</Sel>)}</div>}
      {pilih === "tahun" && <div ref={daftar} className="kn-kalender-daftar" role="group" aria-label="Tahun">
        {rentangTahun(minD, maxD, undefined, thn).map((y) => <Sel key={y} aktif={y === thn} onClick={() => { setBulan(setYear(new Date(2000, bln, 1), y)); setPilih("bulan"); }}>{y}</Sel>)}</div>}
      {!pilih && <Calendar className="p-0" mode="single" locale={localeId} selected={dipilih} month={bulan} onMonthChange={setBulan} initialFocus
        classNames={{ caption: "sr-only", month: "space-y-1", head_cell: "w-9 text-fs-12 font-semibold text-kn-text-2", row: "flex w-full mt-0.5" }}
        disabled={batas.length ? batas : undefined} onSelect={onSelect} />}
    </div>
  );
}
