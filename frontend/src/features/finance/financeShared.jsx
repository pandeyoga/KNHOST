/**
 * financeShared (FINANCE) — UI kit bersama untuk modul analitik keuangan baru
 * (Arus Kas, Profitabilitas, Proyeksi Kas, Anggaran, Control Tower).
 * Konsisten dgn gaya existing (section-card, #6B219A, recharts, formatCurrency).
 */
import { formatCurrency, formatCompactIDR, formatPct, isMasked, todayWib } from "../../utils/formatters";
import { ChevronRight } from "lucide-react";
import { isZeroMetric } from "../../components/ListPageParts";

export const FC = {
  revenue: "#1B7F4B", cogs: "#C77700", expense: "#C0392B", net: "#6B219A",
  margin: "#0F766E", cash: "#0058CC", inflow: "#1B7F4B", outflow: "#C0392B",
  purple: "#6B219A", purpleBg: "#F3EAFB", grid: "#EFF0F2", muted: "#8E8E93",
  ink: "#1C1C1E", amber: "#C77700", blue: "#0058CC", teal: "#0F766E",
};
export const PIE = ["#6B219A", "#0058CC", "#1B7F4B", "#C77700", "#0F766E", "#C0392B", "#8E44AD", "#2E86DE"];

// 15 Nov — tanggal acuan laporan = hari ini menurut WIB, dihitung SAAT DIPANGGIL (dipakai di penginisialisasi
// state, jadi saat layar dipasang). Dulu `NOW = new Date()` di tingkat modul (basi bila aplikasi terbuka melewati
// tengah malam) + `getFullYear/getMonth/getDate` zona perangkat: di perangkat berzona UTC pukul 00.00–07.00 WIB
// rentang bawaan berakhir KEMARIN, jurnal hari ini tidak ikut terhitung.
/** Pilihan tahun: tahun berjalan (WIB) mundur `n` tahun. */
export const yearOptions = (n = 6, today = todayWib()) => Array.from({ length: n }, (_, i) => {
  const y = String(Number(today.slice(0, 4)) - i);
  return { value: y, label: y };
});
/** Rentang bawaan "awal tahun s.d. hari ini" (WIB). */
export const ytdRangeWib = (today = todayWib()) => ({ start: `${today.slice(0, 4)}-01-01`, end: today });
/** Hari terakhir bulan lalu (WIB) — "YYYY-MM-DD". Aritmetika kalender murni (UTC), lepas dari zona perangkat. */
export const endOfPrevMonthWib = (today = todayWib()) => {
  const [y, m] = today.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 0)).toISOString().slice(0, 10);
};
export const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

// UAT 24 Okt (audit UI tahap 2) — G1-14: sumbu/ringkas & persen keuangan dulu "150.0 jt", "1.4 M", "32.4%".
// Kini satu sumber id-ID (utils/formatters G0-14): "150 jt", "1,4 M", "32,4%".
export const compactIDR = (v) => formatCompactIDR(isMasked(v) ? v : Number(v || 0));

export const entityParam = (se) => (se && se !== "all" ? { entity_id: se } : {});
export const fmtPct = (v, d = 1) => (v == null ? "—" : formatPct(Number(v), d));

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

export const chartTooltip = {
  contentStyle: { fontSize: 12, borderRadius: 10, border: "1px solid #EFF0F2", boxShadow: "0 4px 14px rgba(0,0,0,.06)" },
};

/**
 * KPI card: chip ikon + angka.
 * Fase 3 · P4 (L-08) — garis kiri warna-warni DIHAPUS (gaya baku = kartu berbingkai seperti `MetricRow`), dan nilai
 * nol tampil NETRAL abu (dulu "Rp 0" merah/hijau/ungu terbaca sebagai peringatan).
 * G7-L5 — rupanya sama persis dengan kartu `MetricRow` (`.metric-card`); taruh di dalam `<div className="kn-metrics">`.
 */
/** Pecah "Rp 1.234.567" menjadi awalan + angka utuh (tidak dipatah); nilai lain dikembalikan apa adanya. */
export function kpiValueParts(value) {
  if (typeof value !== "string") return value;
  const m = value.match(/^(-?\s*Rp)[\s\u00a0]+(.+)$/);
  if (!m) return <span className="whitespace-nowrap">{value}</span>;
  // Tanda minus + "Rp" dikunci satu baris (cek layar MN-T2: "-" sempat patah sendiri di saldo negatif); awalan positif
  // tetap teks biasa.
  const awal = m[1].startsWith("-") ? <span className="kpi-neg-prefix whitespace-nowrap">{m[1]}</span> : m[1];
  return (<>{awal}{" "}<span className="whitespace-nowrap">{m[2]}</span></>);
}

/** PK-41 — sub-teks kartu: angka rupiah ("Rp 1.234.567", "Rp 1,2 jt") utuh satu baris; teks lain boleh turun baris. */
export function kpiSubParts(sub) {
  if (typeof sub !== "string") return sub;
  const parts = sub.split(/(-?Rp[\s\u00a0]+[\d.,]+(?:[\s\u00a0](?:rb|jt|M|T)\b)?)/);
  return parts.map((p, i) => (i % 2 === 1 ? <span key={i} className="whitespace-nowrap">{p}</span> : p));
}

export function KpiCard({ label, value, icon: Icon, tone, sub, testId, onClick, actionLabel = "Lihat rincian" }) {
  const zero = isZeroMetric(value);
  const warna = !zero && /^text-(kn-[a-z0-9-]+)$/.exec(tone || "");   // kelas token → warna yang menang atas `.metric-value`
  return (
    <div className="metric-card" data-testid={testId}>
      {Icon && <div className="metric-icon"><Icon size={15} aria-hidden="true" /></div>}
      <div className="metric-body">
        <div className="metric-label">{label}</div>
        {/* Cek layar 14 Nov — angka tidak pernah dipatah di tengah ("Rp 155.000.0|00"): hanya awalan "Rp" yang boleh
            turun baris; angkanya utuh satu baris. */}
        <div className={`metric-value tabular-nums ${zero ? "metric-zero" : (tone || "")}`.trim()} style={warna ? { color: `var(--${warna[1]})` } : undefined}
          data-testid={testId ? `${testId}-value` : undefined}>{kpiValueParts(value)}</div>
        {(sub || onClick) && (
          <div className="metric-hint">
            {/* PK-41 — sub-teks tidak dipotong "…": angka rupiah di dalamnya utuh (kpiSubParts), teks lain turun baris. */}
            {sub && <span data-testid={testId ? `${testId}-sub` : undefined}>{kpiSubParts(sub)}</span>}
            {/* PK-44 (IA-11) — kartu bertujuan: tombol tautan baku (bukan seluruh kartu sebagai tombol buatan sendiri). */}
            {onClick && (
              <button type="button" className={`link-button${sub ? " ml-1.5" : ""}`} onClick={onClick}
                data-testid={testId ? `${testId}-open` : undefined}>
                {actionLabel} <ChevronRight size={12} aria-hidden="true" />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function Panel({ title, icon: Icon, actions, children, testId, className = "" }) {
  return (
    <div className={`rounded-xl border border-kn-divider bg-white ${className}`} data-testid={testId}>
      <div className="flex items-center gap-2 px-3.5 py-2.5 border-b border-kn-divider">
        {Icon && <Icon size={14} className="text-kn-action" />}
        <h4 className="text-fs-14 font-bold text-kn-text">{title}</h4>
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </div>
      <div className="p-3.5">{children}</div>
    </div>
  );
}

export function EmptyState({ icon: Icon, title, hint, testId }) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-10" data-testid={testId}>
      {Icon && <Icon size={22} className="text-kn-text-2 mb-2" />}
      <p className="text-fs-14 font-semibold text-kn-text">{title}</p>
      {hint && <p className="text-fs-13 text-kn-text-2 mt-1 max-w-sm">{hint}</p>}
    </div>
  );
}

export function Progress({ pct, color = "#6B219A" }) {
  const w = Math.max(0, Math.min(100, Number(pct || 0)));
  return (
    <div className="h-1.5 rounded-full bg-kn-neutral-soft overflow-hidden">
      <div className="h-full rounded-full" style={{ width: `${w}%`, background: color }} />
    </div>
  );
}

export function Badge({ tone = "neutral", children, testId }) {
  const map = {
    ok: "bg-kn-success-soft text-kn-success-text", warning: "bg-kn-warning-soft text-kn-warning-text",
    over: "bg-kn-danger-soft text-kn-danger-text", neutral: "bg-kn-neutral-soft text-kn-text-2",
    purple: "bg-kn-action-soft text-kn-action",
  };
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-fs-12 font-bold ${map[tone] || map.neutral}`}
          data-testid={testId}>{children}</span>
  );
}

export { formatCurrency };
