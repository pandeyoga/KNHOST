/**
 * DateRangeFilter — saringan rentang tanggal untuk bilah daftar/laporan (docs/gelombang-besar/KOMPONEN.md §4):
 * dua `KNDatePicker` "Dari" – "Sampai" berdampingan; ujungnya saling membatasi.
 *
 *   <DateRangeFilter testId="gl-journal-tanggal" start={dari} end={sampai} onChange={({ start, end }) => …} />
 *
 * Nilai ISO `YYYY-MM-DD` ("" = tanpa batas). Testid isian `${testId}-dari` / `${testId}-sampai`, atau `startTestId` / `endTestId`.
 */
import KNDatePicker from "./KNDatePicker";

export default function DateRangeFilter({ start = "", end = "", onChange, testId, startTestId, endTestId, clearable = true }) {
  const ubah = (k) => (v) => onChange?.({ start, end, [k]: v || "" });
  return (
    <div className="flex items-center gap-1.5 max-sm:w-full" data-testid={testId} role="group" aria-label="Rentang tanggal">
      <KNDatePicker data-testid={startTestId || (testId ? `${testId}-dari` : undefined)} value={start} max={end || undefined}
        placeholder="Dari tanggal" onChange={ubah("start")} clearable={clearable} tanpaHari className="w-[164px] max-sm:w-auto max-sm:min-w-0 max-sm:flex-1" />
      <span className="text-kn-text-2" aria-hidden="true">–</span>
      <KNDatePicker data-testid={endTestId || (testId ? `${testId}-sampai` : undefined)} value={end} min={start || undefined}
        placeholder="Sampai tanggal" onChange={ubah("end")} clearable={clearable} tanpaHari className="w-[164px] max-sm:w-auto max-sm:min-w-0 max-sm:flex-1" />
    </div>
  );
}
