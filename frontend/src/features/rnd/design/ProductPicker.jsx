/** ProductPicker — peruntukan barang sebuah desain (boleh kosong, boleh lebih dari satu). */
import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import Button from "../../../components/Button";
import { listProductsLite } from "../rndApi";

export default function ProductPicker({ value = [], onChange, testId = "design-products" }) {
  const [all, setAll] = useState([]);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);

  useEffect(() => { listProductsLite().then(setAll).catch(() => setAll([])); }, []);

  const chosen = new Set(value.map((p) => p.id));
  const options = useMemo(() => {
    const s = q.trim().toLowerCase();
    return all.filter((p) => !chosen.has(p.id) && (!s || `${p.sku} ${p.name}`.toLowerCase().includes(s))).slice(0, 30);
  }, [all, q, value]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div data-testid={testId} className="grid gap-2">
      {value.length > 0 && (
        <ul className="divide-y divide-kn-row text-fs-14">
          {value.map((p) => (
            <li key={p.id} data-testid={`${testId}-chip-${p.sku}`} className="flex items-center justify-between gap-2 py-1">
              <span className="min-w-0 truncate"><b>{p.sku}</b> {p.name}</span>
              <button type="button" className="icon-button btn-sm shrink-0" aria-label={`Hapus ${p.sku}`} title="Hapus" onClick={() => onChange(value.filter((x) => x.id !== p.id))}><X size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      {!open ? <div><Button kecil testId={`${testId}-add`} onClick={() => setOpen(true)}>{value.length ? "Tambah barang" : "Pilih barang"}</Button></div> : (
        <div className="grid gap-1">
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} data-testid={`${testId}-search`} className="field" aria-label="Cari barang" placeholder="Cari kode atau nama barang" />
          <div className="max-h-44 overflow-auto rounded-md border border-kn-divider">
            {options.map((p) => (
              <button key={p.id} type="button" data-testid={`${testId}-option-${p.sku}`}
                onClick={() => { onChange([...value, { id: p.id, sku: p.sku, name: p.name }]); setQ(""); setOpen(false); }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-fs-14 hover:bg-kn-neutral-soft max-sm:min-h-touch">
                <b className="shrink-0">{p.sku}</b><span className="truncate text-kn-text-2">{p.name}</span>
              </button>
            ))}
            {options.length === 0 && <p className="px-3 py-2 text-fs-14 text-kn-text-2">Tidak ada barang yang cocok.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
