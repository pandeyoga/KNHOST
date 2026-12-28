/** DatasetPicker — pilihan data yang bisa diunduh, satu kotak per bagian; yang di luar hak akses disebut di bawah beserta alasannya.
 *  Tidak punya gulir sendiri: halamannya yang bergulir (pemilik 26 Des, U-19). */
import { useMemo, useState } from "react";
import { ChevronRight, Lock } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import { Bagian } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import SearchInput from "../../components/SearchInput";
import EmptyState from "../../components/EmptyState";

export default function DatasetPicker({ datasets, unavailable, onChange }) {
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
    <div className="grid gap-3" data-testid="export-dataset-picker">
      <ListToolbar testId="export-dataset-bilah" count={`${datasets.length} data`}>
        <SearchInput testId="export-dataset-search" value={q} onChange={setQ} placeholder="Cari nama data" />
        <FilterSelect testId="export-dataset-group" ariaLabel="Bagian" value={bagian} onChange={setBagian} clearable allLabel="Semua bagian" options={semua} />
      </ListToolbar>
      <div className="grid items-start gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="export-dataset-list">
        {!groups.length && <div className="col-span-full"><EmptyState compact kind="filtered" title="Tidak ada data dengan nama itu." text="" /></div>}
        {groups.map(([g, list]) => (
          <Bagian key={g} judul={g}>
            <ul className="-mx-2 grid">
              {list.map((d) => (
                <li key={d.id}>
                  <button type="button" data-testid={`export-dataset-${d.id}`} onClick={() => onChange(d.id)}
                    className="flex min-h-[36px] w-full items-center gap-2 rounded-md px-2 text-left text-fs-13 font-medium text-kn-text hover:bg-kn-action-soft hover:text-kn-action max-sm:min-h-touch">
                    <span className="min-w-0 flex-1">{d.label}</span>
                    <ChevronRight size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </Bagian>
        ))}
      </div>
      {unavailable.length > 0 && (
        <details data-testid="export-dataset-unavailable" className="text-fs-13 text-kn-text-2">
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
