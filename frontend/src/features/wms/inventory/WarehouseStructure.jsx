/** WarehouseStructure — daftar rak per gudang, bisa dilipat. */
import { MapPin } from "lucide-react";

export default function WarehouseStructure({ warehouses = [], loading = false }) {
  if (loading) {
    return (
      <div data-testid="warehouse-structure-loading" className="rounded-xl border border-kn-divider bg-white p-3 text-fs-12 text-kn-text-2">
        Memuat daftar rak…
      </div>
    );
  }
  if (warehouses.length === 0) return null;
  return (
    <details data-testid="warehouse-structure" className="rounded-xl border border-kn-divider bg-white overflow-hidden">
      <summary className="px-3 py-2 text-fs-12 font-bold text-kn-text-2 cursor-pointer select-none hover:bg-kn-neutral-soft flex items-center gap-2">
        <MapPin size={12} /> Daftar rak per gudang
      </summary>
      <div className="border-t border-kn-divider p-3 grid gap-3 lg:grid-cols-3">
        {warehouses.map(wh => {
          // Dukung 2 skema: rack.bins (lama) & rack.levels[].bins (baru, Fase B)
          const bins = (wh.zones || []).flatMap(z =>
            (z.racks || []).flatMap(r =>
              (Array.isArray(r.levels) && r.levels.length)
                ? r.levels.flatMap(l => l.bins || [])
                : (r.bins || [])
            )
          );
          return (
            <div key={wh.id} className="rounded-md border border-kn-divider p-2.5">
              <p className="text-fs-12 font-bold text-kn-action mb-1">{wh.name || wh.code}</p>
              {bins.length === 0 ? (
                <p className="text-fs-12 text-kn-text-2">Belum ada rak.</p>
              ) : (
                <div className="grid grid-cols-3 gap-1">
                  {bins.map(bin => (
                    <div key={bin.id} className="rounded border border-kn-divider bg-kn-neutral-soft px-1.5 py-1">
                      <p className="text-fs-12 font-semibold">{bin.code || "Tanpa kode"}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </details>
  );
}
