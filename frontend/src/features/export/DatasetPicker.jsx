/** DatasetPicker — pilihan data yang bisa diunduh, dikelompokkan per bagian; yang di luar hak akses disebut di bawah beserta alasannya. */
import { useMemo, useState } from "react";
import { Check, Lock } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import SearchInput from "../../components/SearchInput";

export default function DatasetPicker({ datasets, unavailable, value, onChange }) {
  const [q, setQ] = useState("");
  const [bagian, setBagian] = useState(null);
  const semua = useMemo(() => {
    const n = {};
    datasets.forEach((d) => { n[d.group] = (n[d.group] || 0) + 1; });
    return Object.entries(n).map(([key, count]) => ({ key, label: key, count }));
  }, [datasets]);
  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const out = {};
    datasets
      .filter((d) => (!bagian || d.group === bagian) && (!term || `${d.label} ${d.group}`.toLowerCase().includes(term)))
      .forEach((d) => { (out[d.group] = out[d.group] || []).push(d); });
    return Object.entries(out);
  }, [datasets, q, bagian]);

  return (
    <div data-testid="export-dataset-picker">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <SearchInput testId="export-dataset-search" value={q} onChange={setQ} placeholder="Cari nama data" />
        <FilterSelect testId="export-dataset-group" ariaLabel="Bagian" value={bagian} onChange={setBagian} clearable allLabel="Semua bagian" options={semua} />
      </div>
      <div className="max-h-[300px] overflow-y-auto rounded-lg border border-kn-divider px-3 py-2" data-testid="export-dataset-list">
        {!groups.length && <p className="py-6 text-center text-fs-13 text-kn-text-2">Tidak ada data dengan nama itu.</p>}
        {groups.map(([g, list]) => (
          <div key={g} className="mb-2">
            <p className="mb-1 text-fs-12 font-semibold text-kn-text-2">{g}</p>
            <div className="grid gap-x-3 sm:grid-cols-2 lg:grid-cols-3">
              {list.map((d) => {
                const aktif = value === d.id;
                return (
                  <button key={d.id} type="button" data-testid={`export-dataset-${d.id}`} onClick={() => onChange(d.id)} aria-pressed={aktif}
                    className={`flex min-h-[34px] items-center gap-2 rounded-md px-2 text-left text-fs-13 max-sm:min-h-touch ${aktif ? "bg-kn-action-soft font-semibold text-kn-action" : "text-kn-text hover:bg-kn-neutral-soft"}`}>
                    <span className="min-w-0 flex-1">{d.label}</span>
                    {aktif && <Check size={14} className="shrink-0" aria-hidden="true" />}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      {unavailable.length > 0 && (
        <details data-testid="export-dataset-unavailable" className="mt-2 text-fs-13 text-kn-text-2">
          <summary className="cursor-pointer">{unavailable.length} data lain tidak tersedia untuk hak akses Anda</summary>
          <ul className="mt-1 grid gap-1 sm:grid-cols-2">
            {unavailable.map((d) => (
              <li key={d.id} className="flex items-center gap-1.5"><Lock size={12} className="shrink-0" aria-hidden="true" /> {d.label}{d.reason ? `: ${d.reason}` : ""}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
