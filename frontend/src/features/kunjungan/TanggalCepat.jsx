/** Tanggal tindak lanjut: tiga pilihan cepat (Besok, 3 hari lagi, Minggu depan) + kalender. */
import KNDatePicker from "../../components/KNDatePicker";
import { geserHari, hariIni } from "./kunjunganApi";

const CEPAT = [[1, "Besok"], [3, "3 hari lagi"], [7, "Minggu depan"]];

export default function TanggalCepat({ value, onChange, testId, label = "Tanggal tindak lanjut", touch = false }) {
  const hi = hariIni();
  return (
    <div className="grid gap-1.5" role="group" aria-label={label}>
      <span className="field-label">{label}</span>
      <div className={touch ? "grid grid-cols-3 gap-1.5" : "filter-chips"}>
        {CEPAT.map(([n, nama]) => {
          const t = geserHari(hi, n);
          return (
            <button key={n} type="button" aria-pressed={value === t} className={touch ? "kn-chip-touch" : `filter-chip${value === t ? " active" : ""}`} data-testid={`${testId}-${n}`}
              onClick={() => onChange(value === t ? "" : t)}>{nama}</button>
          );
        })}
      </div>
      <KNDatePicker value={value} onChange={onChange} min={hi} placeholder="Atau pilih tanggal" data-testid={testId} />
    </div>
  );
}
