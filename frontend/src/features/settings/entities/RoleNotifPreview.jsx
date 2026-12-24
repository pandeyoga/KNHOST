/** RoleNotifPreview — pratinjau LANGSUNG notifikasi "giliran" yang akan diterima
 *  peran dengan tingkat akses yang sedang disunting (belum disimpan).
 *  PR-T6 — editor peran mengirim hasil SATU pratinjau bersama (`alerts`, `loading`); tanpa itu komponen memanggil
 *  pratinjau sendiri seperti dulu. */
import { useEffect, useState } from "react";
import { Bell, Loader2 } from "lucide-react";

import { previewAccessRole } from "./entityApi";

export default function RoleNotifPreview({ roleId, baseRole, permissions, saved = [], alerts: given, loading }) {
  const [own, setAlerts] = useState(null);
  const [ownBusy, setBusy] = useState(false);
  const shared = given !== undefined;
  const alerts = shared ? given : own;
  const busy = shared ? Boolean(loading) : ownBusy;

  useEffect(() => {
    if (shared) return undefined;
    let alive = true;
    setBusy(true);
    const t = setTimeout(() => {
      previewAccessRole({ role_id: roleId || "", base_role: roleId ? "" : (baseRole || ""), permissions })
        .then((r) => { if (alive) setAlerts(r.turn_alerts || []); })
        .catch(() => { if (alive) setAlerts([]); })
        .finally(() => { if (alive) setBusy(false); });
    }, 350);
    return () => { alive = false; clearTimeout(t); };
  }, [roleId, baseRole, permissions, shared]);

  const list = alerts ?? saved;
  const gained = alerts ? alerts.filter((t) => !saved.includes(t)) : [];
  const lost = alerts ? saved.filter((t) => !alerts.includes(t)) : [];
  const changed = gained.length + lost.length > 0;

  return (
    <details className="mt-1.5" data-testid="role-editor-turn-alerts" open={changed || undefined}>
      <summary className="inline-flex cursor-pointer items-center gap-1 text-fs-12 font-semibold text-kn-action">
        <Bell size={10} /> Notifikasi giliran yang diterima peran ini ({list.length})
        {busy && <Loader2 size={10} className="animate-spin text-kn-neutral" />}
        {changed && <span className="rounded-full bg-kn-warning-soft px-1.5 text-fs-12 font-semibold text-kn-warning-text" data-testid="role-editor-turn-alerts-changed">berubah</span>}
      </summary>
      {list.length === 0 && !lost.length && (
        <p className="mt-1 pl-3 text-fs-12 text-kn-neutral" data-testid="role-editor-turn-alerts-empty">
          Tidak ada notifikasi giliran — peran ini tidak memegang wewenang yang menunggu tindakannya.
        </p>
      )}
      <ul className="mt-1 space-y-0.5 pl-3 text-fs-12 text-kn-text-2">
        {list.map((t) => (
          <li key={t} data-testid="role-editor-turn-alert-item" className={gained.includes(t) ? "font-semibold text-kn-success-text" : ""}>
            • {t}{gained.includes(t) ? " (baru)" : ""}
          </li>
        ))}
        {lost.map((t) => (
          <li key={`lost-${t}`} data-testid="role-editor-turn-alert-lost" className="line-through text-kn-danger-text">• {t} (hilang)</li>
        ))}
      </ul>
      <p className="mt-1 pl-3 text-fs-12 text-kn-neutral">Pratinjau mengikuti tingkat yang sedang Anda atur — berlaku setelah disimpan.</p>
    </details>
  );
}
