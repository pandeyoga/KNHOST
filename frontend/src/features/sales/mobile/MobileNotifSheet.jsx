/**
 * MobileNotifSheet — lonceng SEMUA aplikasi HP (fase 3 · P7, L-09): dikelompokkan (yang perlu diputus, lalu per hari), ketuk
 * satu baris = dokumennya terbuka. Teks tahap mentah dirapikan, kartu identik digabung (G5-57), penanda "Putuskan di HP" (G5-09).
 */
import { useMemo, useState } from "react";
import { AlertTriangle, ArrowUpCircle, Check, CheckCheck, CheckCircle2, ChevronRight, Info, Volume2, VolumeX, X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import FilterSelect from "../../../components/FilterSelect";
import { SEV_CHIPS, canActOn, timeAgo, typeLabel } from "../../../components/NotificationCenter";
import { roleLabel } from "../../../config/roles";
import { useEscapeClose } from "../../../utils/escapeLayers";
import { useZLapis } from "../../../utils/lapisan";
import JendelaPortal from "../../../components/JendelaPortal";
import { isSirenMuted, playSiren, setSirenMuted } from "../../../utils/sirenAlarm";
import { NoBreakNumbers, groupNotifications, humanizeNotif, kelompokNotif } from "../../mobile/notifText";
import { MobilePushBanner } from "./MobilePwa";

const NADA = {
  critical: { kelas: "bg-kn-danger-soft text-kn-danger-text", Icon: AlertTriangle, nama: "Penting" },
  warning: { kelas: "bg-kn-warning-soft text-kn-warning-text", Icon: AlertTriangle, nama: "Perhatian" },
  info: { kelas: "bg-kn-action-soft text-kn-action", Icon: Info, nama: "Info" },
};
const BISA_DISETUJUI = ["po_approve", "vendor_bill_approve"];

/** Untuk siapa notifikasi ini: Anda, satu peran, atau semua orang. */
function Penerima({ n }) {
  if (n.recipient_user) return <span className="font-semibold text-kn-success-text" data-testid={`mobile-notif-addr-me-${n.id}`}>Untuk Anda</span>;
  if (n.recipient_role && n.recipient_role !== "all") return <span data-testid={`mobile-notif-addr-role-${n.id}`}>Untuk {roleLabel(n.recipient_role)}</span>;
  return <span data-testid={`mobile-notif-addr-all-${n.id}`}>Untuk semua</span>;
}

function NotifRow({ n, ids = [n.id], decide = false, onOpen, onMarkRead, canApprove, approving, onApprove }) {
  const nada = NADA[n.severity] || NADA.info;
  const Icon = n.type === "escalation" ? ArrowUpCircle : nada.Icon;
  return (
    <div role="button" tabIndex={0} onClick={() => onOpen?.(n)} data-testid={`mobile-notif-${n.id}`}
      onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onOpen?.(n); }}
      className="flex min-h-touch gap-3 border-b border-kn-divider py-3 last:border-b-0">
      <span title={nada.nama} className={`mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full ${nada.kelas}`}><Icon size={16} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1">
        <p className={`break-words text-fs-14 text-kn-text ${n.read ? "" : "font-semibold"}`}>
          {n.title ? <NoBreakNumbers text={humanizeNotif(n.title)} /> : typeLabel(n.type)}
          {ids.length > 1 && <span className="ml-1 font-normal text-kn-text-2" data-testid={`mobile-notif-dup-${n.id}`}>×{ids.length}</span>}
        </p>
        {n.body && <p className="mt-0.5 break-words text-fs-14 text-kn-text-2"><NoBreakNumbers text={humanizeNotif(n.body)} /></p>}
        <p className="mt-0.5 flex flex-wrap gap-x-2 text-fs-14 text-kn-text-2">
          <span data-testid={`mobile-notif-meta-${n.id}`}>{timeAgo(n.created_at)}, {typeLabel(n.type)}</span>
          <Penerima n={n} />
          {n.type === "escalation" && <span className="font-semibold text-kn-danger-text" data-testid={`mobile-notif-escalation-${n.id}`}>Eskalasi</span>}
          {decide && <span className="font-semibold text-kn-warning-text" data-testid={`mo-notif-decide-${n.id}`}>Putuskan di HP</span>}
        </p>
        {canApprove && (
          <Button jenis="utama" className="mt-2" icon={CheckCircle2} sibuk={approving} testId={`mobile-notif-approve-${n.id}`}
            onClick={(e) => { e?.stopPropagation?.(); onApprove(n); }}>Setujui</Button>
        )}
      </div>
      <div className="flex shrink-0 flex-col items-center gap-1">
        {!n.read && <IconButton icon={Check} label="Tandai dibaca" testId={`mobile-notif-read-${n.id}`} onClick={(e) => { e?.stopPropagation?.(); ids.forEach((id) => onMarkRead?.(id)); }} />}
        {n.link && <ChevronRight size={18} className="text-kn-text-2" aria-hidden="true" />}
      </div>
    </div>
  );
}

/**
 * Lembar notifikasi HP — fitur setara lonceng desktop (saringan, penerima, setujui, muat lebih banyak).
 * `decideOf(n)` (opsional) → id dokumen yang bisa diputus di aplikasi HP ini → penanda "Putuskan di HP".
 * `onOpen(n)` menerima kartu pertama dari kelompok kartu identik; kartu kembarnya ikut ditandai dibaca.
 */
export function NotifSheet({ notifications = [], unreadCount, onClose, onMarkAll, onOpen, onMarkRead, total = 0, hasMore = false, onLoadMore, onApprove, currentUserPermissions = {}, decideOf = null }) {
  const [sev, setSev] = useState("");
  const [type, setType] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [approving, setApproving] = useState(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [muted, setMuted] = useState(isSirenMuted());

  const types = useMemo(() => {
    const c = {};
    notifications.forEach((n) => { c[n.type] = (c[n.type] || 0) + 1; });
    return Object.entries(c).map(([key, count]) => ({ key, label: typeLabel(key), count })).sort((a, b) => a.label.localeCompare(b.label));
  }, [notifications]);
  const filtered = useMemo(() => notifications.filter((n) => (!sev || (n.severity || "info") === sev) && (!type || n.type === type) && (!unreadOnly || !n.read)), [notifications, sev, type, unreadOnly]);
  const bisaSetuju = (n) => BISA_DISETUJUI.includes(n.action_type) && !n.read && !!onApprove && canActOn(currentUserPermissions, n.action_type);
  const kelompok = kelompokNotif(groupNotifications(filtered), (n) => bisaSetuju(n) || !!decideOf?.(n));
  const unread = unreadCount ?? notifications.filter((n) => !n.read).length;
  const hasFilter = Boolean(sev || type || unreadOnly);
  const lepasSaringan = () => { setSev(""); setType(""); setUnreadOnly(false); };

  const approve = async (n) => { setApproving(n.id); try { await onApprove?.(n); } finally { setApproving(null); } };
  const toggleSiren = () => { const next = !muted; setSirenMuted(next); setMuted(next); if (!next) playSiren(1); };
  const loadMore = async () => { setLoadingMore(true); try { await onLoadMore?.(); } finally { setLoadingMore(false); } };

  useEscapeClose(true, onClose);   // Esc / tombol Kembali HP menutup lembar ini, bukan aplikasinya
  const z = useZLapis();
  return (
    <JendelaPortal>
    <div className="m-sheet-wrap" style={{ zIndex: z }} data-testid="mobile-notif-sheet">
      <div className="m-sheet-backdrop" onClick={onClose} />
      <div className="m-sheet">
        <div className="m-sheet-grip" />
        <div className="flex items-center justify-between gap-2 px-4 pb-2">
          <div className="min-w-0">
            <h3 className="m-section-title">Notifikasi</h3>
            <p className="kn-hp-support" data-testid="mobile-notif-unread-count">{unread} belum dibaca</p>
          </div>
          <div className="flex items-center gap-1">
            <IconButton icon={muted ? VolumeX : Volume2} label={muted ? "Nyalakan sirine" : "Matikan sirine"} testId="mobile-notif-siren" onClick={toggleSiren} />
            {onMarkAll && unread > 0 && <IconButton icon={CheckCheck} label="Tandai semua dibaca" testId="mobile-notif-markall" onClick={onMarkAll} />}
            <IconButton icon={X} label="Tutup" testId="mobile-notif-close" onClick={onClose} />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 border-b border-kn-divider px-4 pb-3" data-testid="mobile-notif-filters">
          <FilterSelect className="!w-full !min-w-0" testId="mobile-notif-filter-sev" ariaLabel="Saring menurut pentingnya" value={unreadOnly ? "belum" : sev}
            onChange={(v) => { setUnreadOnly(v === "belum"); setSev(v === "belum" ? "" : v); }}
            options={[...SEV_CHIPS.map((c) => ({ key: c.key, label: c.key ? c.label : "Semua notifikasi" })), { key: "belum", label: "Belum dibaca" }]} />
          <FilterSelect className="!w-full !min-w-0" testId="mobile-notif-filter-type" ariaLabel="Saring menurut jenis" value={type} onChange={setType}
            options={[{ key: "", label: "Semua jenis" }, ...types]} />
        </div>
        <div className="m-sheet-scroll px-4" data-testid="mobile-notif-list">
          <MobilePushBanner />
          {notifications.length === 0 && <EmptyState title="Belum ada notifikasi." text="Pemberitahuan baru muncul di sini." testId="mobile-notif-empty" />}
          {notifications.length > 0 && filtered.length === 0 && (
            <EmptyState title="Tidak ada notifikasi yang cocok." actionLabel="Tampilkan semua" onAction={lepasSaringan} testId="mobile-notif-empty-filter" />
          )}
          {kelompok.map((k) => (
            <section key={k.id} data-testid={`mobile-notif-kelompok-${k.id}`}>
              <h4 className="pt-3 text-fs-14 font-semibold text-kn-text-2">{k.judul}</h4>
              {k.isi.map(({ n, ids }) => (
                <NotifRow key={n.id} n={n} ids={ids} decide={!!decideOf?.(n)} onMarkRead={onMarkRead} onApprove={approve} approving={approving === n.id}
                  onOpen={(x) => { if (!x.read) ids.slice(1).forEach((id) => onMarkRead?.(id)); onOpen?.(x); }} canApprove={bisaSetuju(n)} />
              ))}
            </section>
          ))}
          {hasMore && (
            <div className="py-3"><Button className="w-full" sibuk={loadingMore} testId="mobile-notif-load-more" onClick={loadMore}>
              Muat lebih banyak ({Math.max(0, total - notifications.length)} lagi)</Button></div>
          )}
          {notifications.length > 0 && total > 0 && (
            <p className="py-3 text-center kn-hp-support" data-testid={hasFilter ? "mobile-notif-filter-count" : "mobile-notif-list-end"}>
              {hasFilter ? `${filtered.length} dari ${notifications.length} notifikasi` : `${notifications.length} dari ${total} notifikasi`}</p>
          )}
        </div>
      </div>
    </div>
    </JendelaPortal>
  );
}
