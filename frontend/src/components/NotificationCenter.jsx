import { Bell, Check, CheckCheck, RefreshCw, AlertTriangle, Info, X, CheckCircle2, Loader2, ArrowUpCircle, Filter, UserCheck, Volume2, VolumeX } from "lucide-react";
import { useState, useRef, useEffect, useMemo } from "react";
import KNSelect from "./KNSelect";
import { can, roleLabel } from "../config/roles";
import { isSirenMuted, setSirenMuted, playSiren } from "../utils/sirenAlarm";

const SEVERITY_ICON = { warning: AlertTriangle, critical: AlertTriangle, info: Info };
// G2-C1 Fase 0 (audit 06 P7) — "Setujui" langsung dari lonceng = izin pintu endpoint-nya (server tetap menilai jenjang
// Aturan Persetujuan & kontrol dua orang, lalu menolak berkalimat). Dulu peringkat nama peran / daftar nama peran.
const APPROVE_PERMS = { po_approve: ["purchase_order", "approve"], vendor_bill_approve: ["vendor_bill", "approve"], izin_muat: ["wms", "approve"] };
/** Aksi yang bisa diputus langsung dari lonceng, beserta tulisan tombolnya. */
export const AKSI_LONCENG = { po_approve: "Setujui", vendor_bill_approve: "Setujui", izin_muat: "Beri izin" };
const KETERANGAN_AKSI = { po_approve: "Setujui PO langsung", vendor_bill_approve: "Setujui tagihan langsung", izin_muat: "Izinkan roll yang disebut dikirim tanpa cek muat" };
export const canActOn = (perms, actionType = "") => {
  const p = APPROVE_PERMS[actionType];
  return !!p && can(perms, p[0], p[1]);
};

// R6.6 — label ramah-manusia per tipe notifikasi (untuk filter jenis).
export const TYPE_LABEL = {
  campaign_bill_approval: "Tagihan kampanye",
  // BTP-7 — audit notifikasi U-04: pembatalan pesanan lewat persetujuan.
  permintaan_batal_pesanan: "Permintaan batal pesanan",
  permintaan_batal_diputus: "Keputusan batal pesanan",
  titipan_pesanan_batal: "Uang muka jadi titipan",
  faktur_perlu_diganti: "Faktur pajak perlu diganti",
  titipan_pesanan_batal_gagal: "Uang muka gagal jadi titipan",
  kwitansi_batal_tercatat: "Pembayaran batal tercatat",
  escalation: "Eskalasi",
  ar_overdue: "Piutang jatuh tempo",
  ap_due: "Hutang supplier",
  depreciation_due: "Penyusutan aset",
  budget_alert: "Anggaran",
  production_stalled: "Produksi tertunda",
  ops_stalled: "Tugas gudang",
  low_stock: "Stok menipis",
  reservation_expiring: "Reservasi kedaluwarsa",
  order_approval: "Approval order",
  po_approval: "Approval PO",
  amendment_approval: "Amandemen dokumen",
  order_split: "Order split",
  // PS-21 — notifikasi operasional baru
  po_arrival: "Barang PO datang",
  backorder_ready: "Barang Pending siap",
  barang_siap_dikirim: "Barang siap, belum ada truknya",   // PP-03
  izin_muat: "Izin kirim diminta",
  izin_muat_diberikan: "Izin kirim diberikan",
  roll_ditolak: "Roll pesanan ditolak",   // G3-C — roll yang dipesan atau disisihkan ditolak MD Quality/QC
  pasokan_gugur: "Pasokan pesanan berkurang",   // G5-B — kedatangan yang dijanjikan ke pesanan ini tidak jadi memenuhinya
  ar_due_soon: "Piutang mendekati jatuh tempo",
  restock_request: "Permintaan repeat/restock",
  // 2026-08-15 — pengingat harian antrean persetujuan (services/approval_reminder.py)
  approval_backlog: "Keputusan menunggu",
  // FASE N — peristiwa yang alamatnya diturunkan dari WEWENANG (bukan nama peran).
  special_order_approval: "PO custom menunggu keputusan",
  inspection_assigned: "SPK inspeksi untuk Anda",
  po_stage_stuck: "Tahap PO macet",
  internal_request_decided: "Permintaan internal diputuskan",
  internal_request_submitted: "Permintaan internal diajukan",
  internal_request: "Permintaan internal",
  // 2026-08-30 — alarm gate MERAH bersirine (sirenAlarm.js)
  rfid_gate_alarm: "Alarm gate MERAH",
  // 2026-09 — giliran Anda: dokumen berpindah tahap → peran berikutnya diberi tahu
  turn: "Giliran Anda",
  so_qc_requested: "Permintaan QC pesanan",
  so_qc_lulus: "QC pesanan lulus",
  // 2026-11 — Lapor Bayar CBD & DP (LB-T3..T5): laporan masuk → Finance; putusan → pelapor; batas bayar → sales & admin.
  lapor_bayar_masuk: "Lapor bayar masuk",
  lapor_bayar_diterima: "Lapor bayar diterima",
  lapor_bayar_ditolak: "Lapor bayar ditolak",
  lapor_bayar_lewat_batas: "Lapor bayar menunggu melewati batas",
  pay_due_soon: "Batas bayar pesanan segera habis",
  // 2026-11 — F1 kwitansi otomatis dari mutasi bank: pesanan tertahan dibayar lewat mutasi → sales; ringkasan impor → Finance.
  bayar_masuk_mutasi: "Pembayaran masuk (mutasi bank)",
  ringkasan_mutasi_otomatis: "Kwitansi otomatis dari mutasi",
  // 2026-11 — Kas & Bank 3 (opname kas): selisih menunggu orang kedua → penyetuju kas; putusan → penghitung.
  opname_kas_menunggu: "Selisih opname kas menunggu", setoran_dibatalkan: "Penerimaan setoran dibatalkan",
  opname_kas_diputus: "Opname kas diputus",
  // 2026-11 — Kas & Bank 4 (C7): LPJ uang muka jatuh tempo besok / lewat tenggat → pembuat PD.
  lpj_uang_muka_tenggat: "Tenggat LPJ uang muka",
};
export const typeLabel = (t) => TYPE_LABEL[t] || (t || "lainnya").replace(/_/g, " ");

export const SEV_CHIPS = [
  { key: "", label: "Semua" },
  { key: "critical", label: "Penting" },
  { key: "warning", label: "Perhatian" },
  { key: "info", label: "Info" },
];

export function timeAgo(iso) {
  if (!iso) return "";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "baru saja";
  if (diff < 3600) return `${Math.floor(diff / 60)} mnt lalu`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} jam lalu`;
  return `${Math.floor(diff / 86400)} hari lalu`;
}

/**
 * Notification Center (Fase 0) — bell + dropdown daftar notifikasi in-app.
 * Depth #3 — aksi inline "Setujui" untuk notifikasi PO approval (po_approve).
 * R6.6 — filter tingkat kepentingan + jenis + "belum dibaca", serta penanda ESKALASI
 *        agar alert yang dinaikkan atasan langsung terlihat.
 */
export default function NotificationCenter({
  notifications = [], unreadCount = 0, canGenerate = false, currentUserPermissions = {},
  total = 0, hasMore = false, onLoadMore,
  onMarkRead, onMarkAll, onGenerate, onNavigate, onApprove,
}) {
  const [open, setOpen] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [approving, setApproving] = useState(null);
  const [sev, setSev] = useState("");
  const [type, setType] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [sirenMuted, setSirenMutedState] = useState(isSirenMuted());
  const ref = useRef(null);

  const toggleSiren = () => {
    const next = !sirenMuted;
    setSirenMuted(next);
    setSirenMutedState(next);
    if (!next) playSiren(1);
  };

  useEffect(() => {
    const onClick = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  // Jenis yang tersedia (hanya yang benar-benar ada di daftar) + jumlahnya.
  const types = useMemo(() => {
    const counts = {};
    notifications.forEach((n) => { counts[n.type] = (counts[n.type] || 0) + 1; });
    return Object.entries(counts)
      .map(([k, v]) => ({ value: k, label: `${typeLabel(k)} (${v})` }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [notifications]);

  const filtered = useMemo(() => notifications.filter((n) => {
    if (sev && (n.severity || "info") !== sev) return false;
    if (type && n.type !== type) return false;
    if (unreadOnly && n.read) return false;
    return true;
  }), [notifications, sev, type, unreadOnly]);

  const hasFilter = Boolean(sev || type || unreadOnly);
  const resetFilters = () => { setSev(""); setType(""); setUnreadOnly(false); };

  async function handleApprove(e, n) {
    e.stopPropagation();
    setApproving(n.id);
    try { await onApprove?.(n); } finally { setApproving(null); }
  }

  return (
    <div className="notif-center" ref={ref}>
      <button
        type="button"
        data-testid="notif-bell"
        className="icon-button notif-bell"
        onClick={() => setOpen((v) => !v)}
        aria-label="Notifikasi"
        title="Notifikasi"
      >
        <Bell size={15} />
        {unreadCount > 0 && (
          <span data-testid="notif-badge" className="notif-badge">{unreadCount > 99 ? "99+" : unreadCount}</span>
        )}
      </button>
      {open && (
        <div className="notif-panel" data-testid="notif-panel">
          <div className="notif-panel-head">
            <span className="notif-panel-title">Notifikasi</span>
            <div className="flex items-center gap-1">
              <button data-testid="notif-siren-toggle" className="notif-mini-button"
                title={sirenMuted ? "Sirine alarm gate MERAH dimatikan" : "Sirine menyala saat alarm gate MERAH masuk"}
                onClick={toggleSiren}>
                {sirenMuted ? <VolumeX size={12} /> : <Volume2 size={12} />} Sirine
              </button>
              {canGenerate && (
                <button data-testid="notif-generate-button" className="notif-mini-button" title="Pindai event sistem" onClick={() => onGenerate?.()}>
                  <RefreshCw size={12} /> Scan
                </button>
              )}
              <button data-testid="notif-mark-all-button" className="notif-mini-button" title="Tandai semua dibaca" onClick={() => onMarkAll?.()}>
                <CheckCheck size={12} /> Semua
              </button>
              <button className="icon-button" aria-label="Tutup" onClick={() => setOpen(false)}><X size={14} /></button>
            </div>
          </div>

          {/* R6.6 — filter cepat: tingkat kepentingan, jenis, belum dibaca */}
          <div className="notif-filters" data-testid="notif-filters">
            {SEV_CHIPS.map((c) => (
              <button
                key={c.key || "all"}
                type="button"
                data-testid={`notif-filter-sev-${c.key || "all"}`}
                className={`notif-chip ${sev === c.key ? `active sev-${c.key || "all"}` : ""}`}
                onClick={() => setSev(c.key)}
              >
                {c.label}
              </button>
            ))}
            <button
              type="button"
              data-testid="notif-filter-unread"
              className={`notif-chip ${unreadOnly ? "active" : ""}`}
              onClick={() => setUnreadOnly((v) => !v)}
              title="Tampilkan hanya yang belum dibaca"
            >
              Belum dibaca
            </button>
            <KNSelect
              data-testid="notif-filter-type"
              className="notif-type-select"
              value={type}
              onValueChange={setType}
              aria-label="Filter jenis notifikasi"
              placeholder="Semua jenis"
              options={[{ value: "", label: "Semua jenis" }, ...types]}
            />
            <span className="notif-filter-count" data-testid="notif-filter-count">
              <Filter size={9} style={{ display: "inline", marginRight: 3, verticalAlign: "-1px" }} />
              Menampilkan {filtered.length} dari {notifications.length} notifikasi
              {total > notifications.length && (
                <span data-testid="notif-total-hint">
                  {" "}(dari {total} total)
                </span>
              )}
              {hasFilter && (
                <button type="button" data-testid="notif-filter-reset"
                        onClick={resetFilters}
                        style={{ marginLeft: 6, color: "#0058CC", fontWeight: 700, cursor: "pointer" }}>
                  Reset filter
                </button>
              )}
            </span>
          </div>

          <div className="notif-list" data-testid="notif-list">
            {notifications.length === 0 && (
              <div data-testid="notif-empty" className="notif-empty">Tidak ada notifikasi. Sistem dalam kondisi baik.</div>
            )}
            {notifications.length > 0 && filtered.length === 0 && (
              <div data-testid="notif-empty-filter" className="notif-empty">
                Tidak ada notifikasi yang cocok dengan filter ini.
              </div>
            )}
            {filtered.map((n) => {
              const Icon = n.type === "escalation" ? ArrowUpCircle : (SEVERITY_ICON[n.severity] || Info);
              const canApprove = Boolean(AKSI_LONCENG[n.action_type]) && !n.read &&
                onApprove && canActOn(currentUserPermissions, n.action_type);
              return (
                <div
                  key={n.id}
                  data-testid={`notif-item-${n.id}`}
                  className={`notif-item sev-${n.severity || "info"} ${n.read ? "read" : "unread"}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => { if (!n.read) onMarkRead?.(n.id); if (n.link) onNavigate?.(n.link, n); setOpen(false); }}
                >
                  <div className="notif-item-icon"><Icon size={15} /></div>
                  <div className="notif-item-body">
                    <div className="notif-item-title">
                      {n.title}
                      {n.type === "escalation" && (
                        <span className="notif-escal-tag" data-testid={`notif-escalation-tag-${n.id}`}>
                          <ArrowUpCircle size={9} /> Eskalasi
                        </span>
                      )}
                      {/* FASE N — ALAMAT ikut terlihat. Sebelum ini kotak notifikasi
                          tidak pernah memberi tahu MENGAPA sebuah pesan sampai ke
                          kita, padahal 11 pesan dikirim ke "semua orang" sehingga
                          Finance menerima 9 pesan stok kain. Sesudah alamatnya
                          diturunkan dari wewenang, pita ini yang membuat perbaikannya
                          bisa DILIHAT pengguna (dan salah alamat bisa dilaporkan). */}
                      {n.recipient_user ? (
                        <span className="notif-addr-tag notif-addr-me"
                              data-testid={`notif-addr-me-${n.id}`}
                              title="Ditujukan khusus kepada Anda, bukan siaran ke semua peran">
                          <UserCheck size={9} /> Untuk Anda
                        </span>
                      ) : (n.recipient_role && n.recipient_role !== "all") ? (
                        <span className="notif-addr-tag notif-addr-role"
                              data-testid={`notif-addr-role-${n.id}`}
                              title={`Ditujukan ke peran ${roleLabel(n.recipient_role)}`}>
                          {roleLabel(n.recipient_role)}
                        </span>
                      ) : (
                        <span className="notif-addr-tag notif-addr-all"
                              data-testid={`notif-addr-all-${n.id}`}
                              title="Pengumuman umum, dikirim ke semua peran">
                          Umum
                        </span>
                      )}
                    </div>
                    <div className="notif-item-text">{n.body}</div>
                    <div className="notif-item-foot">
                      <span className="notif-item-time">
                        {timeAgo(n.created_at)} · {typeLabel(n.type)}
                      </span>
                      {canApprove && (
                        <button
                          data-testid={`notif-approve-${n.id}`}
                          className="notif-approve-button"
                          title={KETERANGAN_AKSI[n.action_type]}
                          disabled={approving === n.id}
                          onClick={(e) => handleApprove(e, n)}
                        >
                          {approving === n.id ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
                          {approving === n.id ? "Memproses..." : AKSI_LONCENG[n.action_type]}
                        </button>
                      )}
                    </div>
                  </div>
                  {!n.read && (
                    <button
                      data-testid={`notif-read-${n.id}`}
                      className="notif-read-dot"
                      title="Tandai dibaca"
                      onClick={(e) => { e.stopPropagation(); onMarkRead?.(n.id); }}
                    >
                      <Check size={12} />
                    </button>
                  )}
                </div>
              );
            })}
            {/* LONCENG BERHALAMAN (2026-06) — daftar bisa ditelusuri sampai baris
                terakhir, jadi angka lencana selalu bisa dibuktikan dari layar. */}
            {hasMore && (
              <button type="button" data-testid="notif-load-more"
                className="notif-load-more"
                disabled={loadingMore}
                onClick={async () => {
                  setLoadingMore(true);
                  try { await onLoadMore?.(); } finally { setLoadingMore(false); }
                }}>
                {loadingMore ? "Memuat…"
                  : `Muat lebih banyak (${Math.max(0, total - notifications.length)} lagi)`}
              </button>
            )}
            {!hasMore && notifications.length > 0 && total > 0 && (
              <p className="notif-list-end" data-testid="notif-list-end">
                Sudah sampai baris terakhir · {notifications.length} dari {total} notifikasi
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
