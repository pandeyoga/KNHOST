/** DateQuickNav — navigasi cepat tanggal untuk daftar desain: pilih acuan (ACC / update), preset, lompat bulan, rentang bebas. */
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import KNSelect from "../../../components/KNSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import { DESIGN_DATE_FIELDS } from "../rndMeta";
import { todayWib } from "../../../utils/formatters";

const iso = (d) => d.toISOString().slice(0, 10);
const startOfMonth = (d) => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1));
const endOfMonth = (d) => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0));
const addDays = (d, n) => new Date(d.getTime() + n * 86400000);

export const DATE_PRESETS = [
  { key: "today", label: "Hari ini" }, { key: "7d", label: "7 hari" }, { key: "30d", label: "30 hari" },
  { key: "month", label: "Bulan ini" }, { key: "prev_month", label: "Bulan lalu" },
];

// 15 Nov — "hari ini" bawaan = tanggal WIB sebagai tengah malam UTC (aritmetika di bawah memakai UTC). Dulu tanggal
// UTC dari jam sekarang: preset "Hari ini" pukul 00.00–07.00 WIB menunjuk KEMARIN.
const wibMidnight = () => new Date(`${todayWib()}T00:00:00Z`);

export function presetRange(key, today = wibMidnight()) {
  const t = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()));
  if (key === "today") return { from: iso(t), to: iso(t) };
  if (key === "7d") return { from: iso(addDays(t, -6)), to: iso(t) };
  if (key === "30d") return { from: iso(addDays(t, -29)), to: iso(t) };
  if (key === "month") return { from: iso(startOfMonth(t)), to: iso(endOfMonth(t)) };
  if (key === "prev_month") { const p = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() - 1, 1)); return { from: iso(p), to: iso(endOfMonth(p)) }; }
  return { from: "", to: "" };
}

/** Apakah tanggal `value` (ISO) berada di rentang [from, to] (inklusif, per hari). */
export const inDateRange = (value, from, to) => {
  if (!from && !to) return true;
  const d = String(value || "").slice(0, 10);
  if (!d) return false;
  return (!from || d >= from) && (!to || d <= to);
};

const monthLabel = (isoDate) => new Date(isoDate).toLocaleDateString("id-ID", { month: "long", year: "numeric", timeZone: "UTC" });   // tanggal murni → baca di UTC

export default function DateQuickNav({ value, onChange, testId = "design-date-nav" }) {
  const { field = "approved_at", from = "", to = "", preset = "" } = value || {};
  const set = (patch) => onChange({ field, from, to, preset, ...patch });
  const shiftMonth = (n) => {
    const base = from ? new Date(from) : wibMidnight();
    const m = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth() + n, 1));
    set({ from: iso(m), to: iso(endOfMonth(m)), preset: "month_nav" });
  };
  const active = !!(from || to);
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-kn-divider bg-kn-neutral-soft px-2 py-1.5" data-testid={testId}>
      <CalendarDays size={13} className="text-kn-action" />
      <KNSelect data-testid={`${testId}-field`} className="field !w-40 !py-1 text-fs-12" value={field} options={DESIGN_DATE_FIELDS}
        onValueChange={(v) => set({ field: v })} />
      {DATE_PRESETS.map((p) => (
        <button key={p.key} type="button" data-testid={`${testId}-preset-${p.key}`} onClick={() => set({ ...presetRange(p.key), preset: p.key })}
          className={`rounded-full border px-2 py-0.5 text-fs-12 font-semibold ${preset === p.key ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider bg-white text-kn-neutral hover:border-kn-action"}`}>
          {p.label}
        </button>
      ))}
      <span className="mx-1 inline-flex items-center gap-0.5">
        <button type="button" className="rounded border border-kn-divider bg-white p-0.5 hover:border-kn-action" onClick={() => shiftMonth(-1)} data-testid={`${testId}-prev-month`} title="Bulan sebelumnya"><ChevronLeft size={12} /></button>
        <span className="min-w-[110px] text-center text-fs-12 font-semibold text-kn-neutral" data-testid={`${testId}-month-label`}>{from ? monthLabel(from) : "semua tanggal"}</span>
        <button type="button" className="rounded border border-kn-divider bg-white p-0.5 hover:border-kn-action" onClick={() => shiftMonth(1)} data-testid={`${testId}-next-month`} title="Bulan berikutnya"><ChevronRight size={12} /></button>
      </span>
      {/* UAT 24 Okt (audit UI tahap 2) — G5-41: rentang bebas memakai KNDatePicker (dulu <input type=date> bawaan
          "dd/mm/yyyy" 10,5px yang patah 4 baris di HP); dua isian satu kelompok yang tidak terpecah. */}
      <span className="flex w-full items-center gap-1.5 sm:w-auto" data-testid={`${testId}-range`}>
        <KNDatePicker className="min-w-0 flex-1 sm:w-[150px] sm:flex-none" value={from} max={to || undefined} placeholder="Dari tanggal"
          onChange={(v) => set({ from: v, preset: "custom" })} data-testid={`${testId}-from`} />
        <span className="shrink-0 text-fs-12 text-kn-text-2">s/d</span>
        <KNDatePicker className="min-w-0 flex-1 sm:w-[150px] sm:flex-none" value={to} min={from || undefined} placeholder="Sampai tanggal"
          onChange={(v) => set({ to: v, preset: "custom" })} data-testid={`${testId}-to`} />
      </span>
      {active && (
        <button type="button" className="text-fs-12 text-kn-action underline" onClick={() => set({ from: "", to: "", preset: "" })} data-testid={`${testId}-clear`}>hapus tanggal</button>
      )}
    </div>
  );
}
