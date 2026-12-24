/**
 * PeriodUnlockCard (FASE G-5 · Dashboard) — kartu RINGKAS periode yang sedang DIBUKA
 * (jendela unlock aktif) + sisa waktunya, dengan tautan cepat ke layar kelola.
 * Sumber: GET /api/finance/period-unlocks/active. Tampil di Beranda Admin.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";
import { Kotak, Pesan } from "./Kotak";

function fmtLeft(secs) {
  if (!secs || secs <= 0) return "berakhir";
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  if (h >= 1) return `${h}j ${m}m lagi`;
  return `${m}m ${secs % 60}d lagi`;
}
function fmtWhen(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  } catch { return iso; }
}

export default function PeriodUnlockCard({ onNavigate }) {
  const [active, setActive] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [, setDetik] = useState(0);   // sisa waktunya ditulis ulang tiap detik

  const load = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/finance/period-unlocks/active`);
      setActive(Array.isArray(res.data) ? res.data : []);
    } catch {
      setActive([]);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => { load(); const t = setInterval(load, 45000); return () => clearInterval(t); }, [load]);
  useEffect(() => { const t = setInterval(() => setDetik((x) => x + 1), 1000); return () => clearInterval(t); }, []);

  const hasActive = active.length > 0;
  return (
    <Kotak judul="Buka periode" jumlah={hasActive ? active.length : undefined} testId="dashboard-unlock-card"
      buka={onNavigate ? { label: "Kelola", testId: "dashboard-unlock-card-link", onClick: () => onNavigate("period-unlock") } : undefined}>
      {!loaded ? <Pesan testId="dashboard-unlock-card-loading">Memuat izin yang sedang terbuka…</Pesan>
        : !hasActive ? <Pesan testId="dashboard-unlock-none">Semua periode terkunci. Tidak ada izin mencatat mundur yang sedang terbuka.</Pesan> : (
          <ul className="divide-y divide-kn-divider" data-testid="dashboard-unlock-list">
            {active.map((u) => (
              <li key={u.id} data-testid={`dashboard-unlock-item-${u.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-fs-13">
                <span className="min-w-[120px] font-semibold text-kn-text">{u.period_label}</span>
                <span className="font-semibold text-kn-danger-text">{fmtLeft(u.window_seconds_left)}</span>
                <span className="text-kn-text-2 sm:ml-auto">sampai {fmtWhen(u.window_until)}{u.approved_by ? `, disetujui ${u.approved_by}` : ""}</span>
              </li>
            ))}
          </ul>
        )}
    </Kotak>
  );
}
