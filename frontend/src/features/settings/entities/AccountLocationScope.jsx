import { useEffect, useState } from "react";
import { MapPin } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { categoryOf } from "../../../config/roles";

const chip = (on) => `rounded-md border px-2 py-1 text-fs-13 font-semibold ${on
  ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-field-border bg-white text-kn-text-2"}`;

const toggle = (list, id) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

/** P01 IMP-20 — penugasan lokasi kerja: site (semua gudangnya) lalu opsional dipersempit per gudang. */
export function AccountLocationScope({ role, siteIds, warehouseIds, onChange }) {
  const [sites, setSites] = useState([]);
  const [whs, setWhs] = useState([]);
  useEffect(() => {
    axios.get(`${API}/warehouse-sites`).then((r) => setSites(Array.isArray(r.data) ? r.data : r.data?.sites || r.data?.items || [])).catch(() => setSites([]));
    axios.get(`${API}/warehouses`).then((r) => setWhs(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => setWhs([]));
  }, []);
  const inSite = whs.filter((w) => siteIds.includes(w.site_id));
  return (
    <div className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5" data-testid="account-form-locations">
      <p className="kicker mb-1 flex items-center gap-1"><MapPin size={12} />Lokasi kerja gudang</p>
      <div className="flex flex-wrap gap-1.5">
        {sites.map((s) => (
          <button key={s.id} type="button" data-testid={`account-form-site-${s.id}`} className={chip(siteIds.includes(s.id))}
                  onClick={() => { const next = toggle(siteIds, s.id); onChange({ location_site_ids: next,
                    location_warehouse_ids: warehouseIds.filter((w) => next.includes(whs.find((x) => x.id === w)?.site_id)) }); }}>
            {s.name}
          </button>
        ))}
      </div>
      {inSite.length > 0 && (
        <div className="mt-2" data-testid="account-form-warehouses">
          <p className="text-fs-12 text-kn-text-2">Persempit ke gudang (kosong = semua gudang di site terpilih):</p>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {inSite.map((w) => (
              <button key={w.id} type="button" data-testid={`account-form-wh-${w.code || w.id}`} className={chip(warehouseIds.includes(w.id))}
                      onClick={() => onChange({ location_warehouse_ids: toggle(warehouseIds, w.id) })}>
                {w.code || w.name}
              </button>
            ))}
          </div>
        </div>
      )}
      <p className="mt-1 text-fs-12 text-kn-neutral" data-testid="account-form-locations-help">
        {categoryOf(role) === "gudang"
          ? "Saat pembatasan lokasi aktif, petugas ini hanya melihat dan mengerjakan tugas, stok, putaway, dan transfer di lokasi terpilih. Tanpa lokasi = tidak melihat pekerjaan gudang mana pun."
          : "Lokasi kerja = saringan bawaan daftar tugas, stok & roll gudang untuk akun ini (bilah \"Lokasi\" di atas layar). Peran ini tidak dibatasi: ia boleh memilih \"Semua lokasi\" atau lokasi lain dengan sengaja. Tanpa lokasi kerja, layar menampilkan semua lokasi beserta anjuran mengisinya."}
      </p>
    </div>
  );
}
