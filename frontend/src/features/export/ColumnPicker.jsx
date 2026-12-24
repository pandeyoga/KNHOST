/** ColumnPicker — kolom yang ikut di berkas, dikelompokkan: kolom utama data itu, lalu kolom dari data terkait. */
import { EyeOff } from "lucide-react";
import Button from "../../components/Button";
import FilterChips from "../../components/FilterChips";

export default function ColumnPicker({ dataset, selected, onChange }) {
  const groups = {};
  dataset.columns.forEach((c) => {
    const g = c.source === "base" ? dataset.label : `Dari ${c.source_label}`;
    (groups[g] = groups[g] || []).push(c);
  });
  const toggle = (k) => onChange(selected.includes(k) ? selected.filter((x) => x !== k) : [...selected, k]);

  return (
    <div data-testid="export-column-picker" className="space-y-4">
      <div className="flex flex-wrap items-center gap-1">
        <span className="mr-2 text-fs-13 font-semibold" data-testid="export-columns-count">{selected.length} kolom dipilih</span>
        <Button jenis="teks" kecil testId="export-columns-all" onClick={() => onChange(dataset.columns.map((c) => c.key))}>Pilih semua</Button>
        <Button jenis="teks" kecil testId="export-columns-base" onClick={() => onChange(dataset.columns.filter((c) => c.source === "base").map((c) => c.key))}>Hanya kolom utama</Button>
        <Button jenis="teks" kecil testId="export-columns-none" onClick={() => onChange([])}>Kosongkan</Button>
      </div>
      {Object.entries(groups).map(([g, cols]) => {
        const terpilih = selected.filter((k) => cols.some((c) => c.key === k));
        return (
          <div key={g}>
            <p className="mb-1 text-fs-12 font-semibold text-kn-text-2">{g}</p>
            {/* Urutan kolom di berkas = urutan dicentang: chip yang berubah di-toggle satu per satu. */}
            <FilterChips multiple className="!flex-wrap max-sm:[&_button]:min-h-touch max-sm:[&_button]:text-fs-14" ariaLabel={`Kolom ${g}`} value={terpilih}
              onChange={(next) => {
                const k = next.find((x) => !terpilih.includes(x)) || terpilih.find((x) => !next.includes(x));
                if (k) toggle(k);
              }}
              options={cols.map((c) => ({ key: c.key, label: c.label, testId: `export-col-${c.key}` }))} />
          </div>
        );
      })}
      {dataset.hidden_columns.length > 0 && (
        <p data-testid="export-hidden-columns" className="flex items-start gap-1.5 text-fs-13 text-kn-text-2">
          <EyeOff size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          Tidak tersedia untuk hak akses Anda: {dataset.hidden_columns.map((h) => h.label).join(", ")}
        </p>
      )}
    </div>
  );
}
