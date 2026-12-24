/** Beranda HP: kunjungan hari ini dan tindak lanjut yang harus dikerjakan. Kosong atau gagal dimuat = tidak ditampilkan. */
import { useEffect, useState } from "react";
import { ChevronRight, MapPin } from "lucide-react";
import { ambilMinggu, ambilTindakLanjut, hariIni, seninDari } from "./kunjunganApi";

async function ringkas() {
  const hi = hariIni();
  const [m, f] = await Promise.all([ambilMinggu(seninDari(hi)), ambilTindakLanjut()]);
  const rows = (m?.rows || []).filter((r) => r.date === hi);
  return { sisa: rows.filter((r) => r.status === "rencana"), selesai: rows.filter((r) => r.status === "selesai").length,
    lanjut: (f?.counts?.terlambat || 0) + (f?.counts?.hari_ini || 0) };
}

export default function KartuHariIni({ onBuka }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    let hidup = true;
    ringkas().then((x) => { if (hidup) setD(x); }).catch(() => {});
    return () => { hidup = false; };
  }, []);
  if (!d || !(d.sisa.length || d.selesai || d.lanjut)) return null;
  const kunjungan = d.sisa.length ? `${d.sisa.length} toko lagi: ${d.sisa.slice(0, 2).map((r) => r.customer_name).join(", ")}${d.sisa.length > 2 ? ", dan lainnya" : ""}`
    : d.selesai ? `${d.selesai} kunjungan hari ini sudah selesai` : "Belum ada rencana untuk hari ini";
  return (
    <button type="button" className="m-card m-press flex min-h-[44px] w-full items-center gap-3 p-3 text-left" onClick={onBuka} data-testid="m-home-kunjungan">
      <MapPin size={20} className="shrink-0 text-kn-action" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="block text-fs-14 font-semibold">Kunjungan hari ini</span>
        <span className="block text-fs-13 text-kn-text-2">{kunjungan}</span>
        {d.lanjut > 0 && <span className="block text-fs-13">{d.lanjut} tindak lanjut harus dikerjakan</span>}
      </span>
      <ChevronRight size={16} className="shrink-0 text-kn-text-2" aria-hidden="true" />
    </button>
  );
}
