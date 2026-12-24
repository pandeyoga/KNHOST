/** Beranda HP: barang retur yang belum tiba di gudang, padahal uangnya bisa sudah keluar (G6-C). Kosong atau gagal dimuat =
 *  tidak ditampilkan. Barisnya sama dengan antrean "Barang retur belum kembali" di Meja Saya. */
import { useEffect, useState } from "react";
import { ChevronRight, Truck } from "lucide-react";
import axios, { API } from "../../../../services/apiClient";

const TAMPIL = 3;

export default function KartuReturBelumKembali({ onBuka }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/penjualan-saya/retur-belum-kembali`).then((r) => { if (hidup) setRows(r.data?.items || []); }).catch(() => {});
    return () => { hidup = false; };
  }, []);
  if (!rows.length) return null;
  return (
    <div className="m-card divide-y divide-kn-divider" data-testid="m-home-retur-belum-kembali">
      <p className="flex items-center gap-2 px-3 py-2.5 text-fs-14 font-semibold">
        <Truck size={18} className="text-kn-action" aria-hidden="true" /> Barang retur belum kembali ({rows.length})
      </p>
      {rows.slice(0, TAMPIL).map((r) => (
        <button key={r.ref_id} type="button" className="m-press flex min-h-[44px] w-full items-center gap-2 px-3 py-2 text-left" onClick={() => onBuka({ id: r.ref_id })} data-testid={`m-home-retur-${r.ref_id}`}>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-fs-13 font-semibold">{r.title}</span>
            <span className="block text-fs-12 text-kn-text-2">{r.subtitle}</span>
          </span>
          {r.badge === "terlambat" && <span className="shrink-0 text-fs-12 font-semibold text-kn-danger-text">Terlambat {r.age_days} hari</span>}
          <ChevronRight size={16} className="shrink-0 text-kn-text-2" aria-hidden="true" />
        </button>))}
      {rows.length > TAMPIL && <button type="button" className="min-h-[44px] w-full px-3 text-left text-fs-13 font-semibold text-kn-action" onClick={() => onBuka(null)}>Lihat semua retur</button>}
    </div>
  );
}
