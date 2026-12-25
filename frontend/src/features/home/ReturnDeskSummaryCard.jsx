import { useEffect, useState } from "react";
import { AlarmClock } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { Kotak } from "../../components/Kotak";
import { formatDate } from "../../utils/formatters";

const entityParam = (sel) => (sel && sel !== "all" ? (sel.id || sel) : "");

/** Kartu tampil (ada isi) — aturan yang SAMA dengan penyembunyian kartu ini. */
export const returnSummaryHasContent = (d) => Boolean(d && (d.incoming || d.rolls || d.due_soon));

/**
 * Ringkasan retur internal (`GET /return-dispositions/summary`). `undefined` = sedang dimuat; `null` = tidak dimuat
 * (`enabled` false) atau gagal. Meja gelombang 1 — meja memakai hook ini supaya tab Pantau tahu apakah kartu benar-benar
 * tampil (kartu kosong menyembunyikan diri) sebelum memutuskan "Tidak ada pantauan".
 */
export function useReturnDeskSummary(selectedEntity, { enabled = true, refreshKey = 0 } = {}) {
  const [d, setD] = useState(enabled ? undefined : null);
  const ent = entityParam(selectedEntity);
  useEffect(() => {
    if (!enabled) { setD(null); return undefined; }
    let live = true;
    setD(undefined);
    axios.get(`${API}/return-dispositions/summary`, { params: ent ? { entity_id: ent } : {} })
      .then((r) => { if (live) setD(r.data); }).catch(() => { if (live) setD(null); });
    return () => { live = false; };
  }, [ent, enabled, refreshKey]);
  return d;
}

// LN-093 — kartu Beranda tim PT pemasok (mis. CST): retur internal masuk, roll menunggu keputusan,
// dan roll yang batas retur suppliernya tinggal ≤ N hari. Tersembunyi bila semuanya nol.
// `summary` (opsional) = data yang sudah dimuat pemanggil (`useReturnDeskSummary`); tanpa itu kartu memuat sendiri.
export default function ReturnDeskSummaryCard({ selectedEntity, onNavigate, summary, className = "" }) {
  const own = useReturnDeskSummary(selectedEntity, { enabled: summary === undefined });
  const d = summary === undefined ? own : summary;
  if (!returnSummaryHasContent(d)) return null;
  const open = () => { sessionStorage.setItem("interco_tab", "return-inbox"); onNavigate?.("interco-transactions"); };
  const stat = (n, label, testid, warn) => (
    <div className="min-w-[120px]" data-testid={testid}>
      <p className={`text-fs-16 font-semibold tabular-nums ${warn && n ? "text-kn-danger-text" : "text-kn-text"}`}>{n}</p>
      <p className="text-fs-12 text-kn-text-2">{label}</p>
    </div>
  );
  return (
    <Kotak judul="Meja retur internal" className={className} testId="return-desk-summary"
      bantuan="Retur dari PT grup yang wajib diterima dan roll yang menunggu keputusan."
      buka={{ label: "Buka retur masuk", testId: "return-desk-open", onClick: open }}>
      <div className="flex flex-wrap items-center gap-6">
        {stat(d.incoming, "retur internal masuk", "return-desk-incoming")}
        {stat(d.rolls, "roll menunggu keputusan", "return-desk-rolls")}
        {stat(d.due_soon, "mendekati batas retur pemasok", "return-desk-due", true)}
      </div>
      {d.due_items?.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-fs-12 text-kn-warning-text" data-testid="return-desk-due-list">
          {d.due_items.map((x) => (
            <li key={`${x.roll_no}-${x.deadline}`} className="inline-flex items-center gap-1.5 pr-4">
              <AlarmClock size={12} aria-hidden="true" /> {x.roll_no}, retur {x.return_number}, batas {formatDate(x.deadline)} ({x.days_left === 0 ? "hari ini" : `${x.days_left} hari lagi`})
            </li>
          ))}
        </ul>
      )}
    </Kotak>
  );
}
