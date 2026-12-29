/**
 * MetricRow — baris kartu angka (docs/gelombang-besar/KOMPONEN.md §3): tinggi sama, angka utama tebal, paling banyak
 * EMPAT kartu, dan kartu yang bisa diklik = saringan cepat (kartu aktif bergaris biru).
 *
 *   <MetricRow testId="so-angka" items={[
 *     { label: "Menunggu disahkan", value: 12, hint: "Rp 340 jt", icon: Clock, onClick: () => setTahap("reserved"), active: tahap === "reserved" },
 *   ]} />
 *
 * Butir: label · value · hint? · title? (arti kartunya, tampil saat ditunjuk) · icon? · tone? (warna angka, hanya untuk angka yang ADA) · onClick? · active? · testId?.
 */

/** Nilai nol ("0", "Rp 0", "0,00", "0 roll") — L-08: angka nol tampil NETRAL, bukan merah/hijau. */
export function isZeroMetric(value) {
  if (value === 0) return true;
  if (typeof value !== "string") return false;
  return /^(Rp\s?)?0([.,]0+)?\s*(%|[A-Za-z]\w*)?$/.test(value.trim());
}

/** Satu angka tidak pernah dipatah di tengah ("Rp 4.627.821.0 / 21" terbaca seperti dua angka, P1-E T-3); kata boleh turun baris. */
export function angkaUtuh(value) {
  if (typeof value !== "string") return value;
  return value.split(/(-\s*Rp|\d[\d.,]*)/).map((p, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{p}</span> : p));
}

// Banyak kolom diatur `.kn-metrics[data-jumlah]` (styles/components.css): lima/enam kartu (layar lama) dibagi 3+2 / 3+3 di layar
// sedang supaya label & rupiah tidak terpotong.
export default function MetricRow({ items = [], testId }) {
  const list = (items || []).filter(Boolean);
  if (list.length === 0) return null;
  return (
    <div data-testid={testId} data-jumlah={list.length} className="kn-metrics">
      {list.map(({ label, value, icon: Icon, hint, title, tone, testId: tid, onClick, active }, i) => {
        const Tag = onClick ? "button" : "div";
        const nol = isZeroMetric(value);
        return (
          <Tag key={label} type={onClick ? "button" : undefined} onClick={onClick} title={title}
            aria-pressed={onClick ? Boolean(active) : undefined} className="metric-card"
            data-testid={tid || (testId ? `${testId}-${i}` : undefined)}>
            {Icon && <div className="metric-icon"><Icon size={15} aria-hidden="true" /></div>}
            <div className="metric-body">
              <div className="metric-label">{label}</div>
              <div className={`metric-value tabular-nums${nol ? " metric-zero" : ""}`}
                style={tone && !nol ? { color: tone } : undefined}>{angkaUtuh(value)}</div>
              {hint && <div className="metric-hint">{hint}</div>}
            </div>
          </Tag>
        );
      })}
    </div>
  );
}
export { MetricRow };
