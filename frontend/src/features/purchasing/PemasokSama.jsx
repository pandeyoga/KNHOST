import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";

/**
 * VP-2 (U01) — perusahaan yang sama di buku beberapa PT memakai satu identitas dan satu kode singkat; tanpa itu barangnya menjadi dua
 * varian berkode berbeda. Server menawarkan pemasok bernama atau ber-NPWP sama di PT lain (kosong selama PT ini belum memakai
 * artikel dengan beberapa pemasok); orang yang memastikan perusahaannya memang sama.
 */
export default function PemasokSama({ nama, npwp, pt, nilai, onPilih }) {
  const [kembar, setKembar] = useState([]);
  useEffect(() => {
    if (String(nama || "").trim().length < 3) { setKembar([]); return undefined; }
    let hidup = true;
    const t = setTimeout(() => {
      axios.get(`${API}/suppliers/kembar`, { params: { nama, npwp, pt: pt === "all" ? "" : pt } })
        .then((r) => { if (hidup) setKembar(r.data?.kembar || []); }).catch(() => { if (hidup) setKembar([]); });
    }, 400);
    return () => { hidup = false; clearTimeout(t); };
  }, [nama, npwp, pt]);
  useEffect(() => { if (nilai && !kembar.some((k) => k.id === nilai)) onPilih(null); }, [kembar, nilai, onPilih]);
  if (!kembar.length) return null;
  return (
    <div className="notice-bar info sm:col-span-2" data-testid="supplier-kembar">
      <div className="space-y-1.5">
        <p>Pemasok ini sudah ada di buku PT lain. Bila perusahaannya sama, pakai kode yang sama supaya barangnya tidak tercatat dari dua pemasok.</p>
        {kembar.map((k) => (
          <label key={k.id} className="flex items-center gap-2 font-semibold">
            <input type="checkbox" data-testid={`supplier-kembar-${k.id}`} checked={nilai === k.id} onChange={(e) => onPilih(e.target.checked ? k : null)} />
            Sama dengan {k.name} di {k.pt}{k.kode_singkat ? ` (${k.kode_singkat})` : ""}
          </label>
        ))}
      </div>
    </div>
  );
}
