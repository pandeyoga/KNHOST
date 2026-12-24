/** DateQuickNav — saringan tanggal daftar desain: tanggal yang mana, rentang siap pakai, lompat bulan, atau rentang bebas. */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "../../../components/Button";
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

export default function DateQuickNav({ value, onChange, testId = "design-date-nav" }) {
  const { field = "approved_at", from = "", to = "", preset = "" } = value || {};
  const set = (patch) => onChange({ field, from, to, preset, ...patch });
  const shiftMonth = (n) => {
    const base = from ? new Date(from) : wibMidnight();
    const m = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth() + n, 1));
    set({ from: iso(m), to: iso(endOfMonth(m)), preset: "month_nav" });
  };
  const siap = DATE_PRESETS.some((p) => p.key === preset) ? preset : from || to ? "custom" : "";
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-4" data-testid={testId}>
      <KNSelect data-testid={`${testId}-field`} className="field" value={field} options={DESIGN_DATE_FIELDS} onValueChange={(v) => set({ field: v })} />
      <KNSelect data-testid={`${testId}-preset`} className="field" value={siap}
        options={[{ value: "", label: "Semua tanggal" }, ...DATE_PRESETS.map((p) => ({ value: p.key, label: p.label })), ...(siap === "custom" ? [{ value: "custom", label: "Rentang sendiri" }] : [])]}
        onValueChange={(v) => { if (v !== "custom") set({ ...presetRange(v), preset: v }); }} />
      {/* UAT 24 Okt (audit UI tahap 2) — G5-41: rentang bebas memakai KNDatePicker (tidak patah di HP). */}
      <div className="flex items-center gap-2 sm:col-span-2" data-testid={`${testId}-range`}>
        <KNDatePicker className="min-w-0 flex-1" value={from} max={to || undefined} placeholder="Dari" onChange={(v) => set({ from: v, preset: "custom" })} data-testid={`${testId}-from`} />
        <KNDatePicker className="min-w-0 flex-1" value={to} min={from || undefined} placeholder="Sampai" onChange={(v) => set({ to: v, preset: "custom" })} data-testid={`${testId}-to`} />
        <IconButton icon={ChevronLeft} label="Bulan sebelumnya" testId={`${testId}-prev-month`} onClick={() => shiftMonth(-1)} />
        <IconButton icon={ChevronRight} label="Bulan berikutnya" testId={`${testId}-next-month`} onClick={() => shiftMonth(1)} />
      </div>
    </div>
  );
}
