/**
 * MetricRow — baris kartu angka (docs/gelombang-besar/KOMPONEN.md §3): tinggi sama, angka utama tebal, paling banyak
 * EMPAT kartu, dan kartu yang bisa diklik = saringan cepat (kartu aktif bergaris biru).
 *
 *   <MetricRow testId="so-angka" items={[
 *     { label: "Menunggu disahkan", value: 12, hint: "Rp 340 jt", icon: Clock, onClick: () => setTahap("reserved"), active: tahap === "reserved" },
 *   ]} />
 *
 * Butir: label · value · hint? · icon? · tone? (warna angka, hanya untuk angka yang ADA) · onClick? · active? · testId?.
 */

/** Nilai nol ("0", "Rp 0", "0,00", "0 roll") — L-08: angka nol tampil NETRAL, bukan merah/hijau. */
export function isZeroMetric(value) {
  if (value === 0) return true;
  if (typeof value !== "string") return false;
  return /^(Rp\s?)?0([.,]0+)?\s*(%|[A-Za-z]\w*)?$/.test(value.trim());
}

/** "-Rp 236.048.300": tanda minus dan "Rp" dikunci satu baris; isi teks tidak berubah. */
function metricText(value) {
  if (typeof value !== "string" || !/^-\s*Rp/.test(value)) return value;
  const m = value.match(/^(-\s*Rp)(.*)$/s);
  return <><span className="whitespace-nowrap">{m[1]}</span>{m[2]}</>;
}

// Lima/enam kartu (layar lama) dibagi 3+2 / 3+3 di layar sedang supaya label & rupiah tidak terpotong.
const KOLOM = { 1: "sm:grid-cols-4", 2: "sm:grid-cols-4", 3: "sm:grid-cols-3", 4: "sm:grid-cols-4",
  5: "sm:grid-cols-3 xl:grid-cols-5", 6: "sm:grid-cols-3 2xl:grid-cols-6" };

export default function MetricRow({ items = [], testId }) {
  const list = (items || []).filter(Boolean);
  if (list.length === 0) return null;
  return (
    <div data-testid={testId} className={`kn-metrics ${KOLOM[list.length] || "sm:grid-cols-4"}`}>
      {list.map(({ label, value, icon: Icon, hint, tone, testId: tid, onClick, active }, i) => {
        const Tag = onClick ? "button" : "div";
        const nol = isZeroMetric(value);
        return (
          <Tag key={label} type={onClick ? "button" : undefined} onClick={onClick}
            aria-pressed={onClick ? Boolean(active) : undefined} className="metric-card"
            data-testid={tid || (testId ? `${testId}-${i}` : undefined)}>
            {Icon && <div className="metric-icon"><Icon size={15} aria-hidden="true" /></div>}
            <div className="metric-body">
              <div className="metric-label">{label}</div>
              <div className={`metric-value tabular-nums${nol ? " metric-zero" : ""}`}
                style={tone && !nol ? { color: tone } : undefined}>{metricText(value)}</div>
              {hint && <div className="metric-hint">{hint}</div>}
            </div>
          </Tag>
        );
      })}
    </div>
  );
}
export { MetricRow };
