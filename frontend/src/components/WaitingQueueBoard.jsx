/**
 * WaitingQueueBoard — papan "yang menunggu keputusan" beserta UMUR TUNGGU-nya.
 *
 * Lahir sebagai Papan PO Custom di Control Tower pemilik (2026-08-24), lalu dipakai
 * ULANG (2026-06) untuk antrean lain yang sama mahalnya bila menunggu: kontrabon
 * bersengketa & retur antar-PT — dan sekarang juga muncul di Dasbor Manajer, orang
 * yang tanda tangannya justru ditunggu.
 *
 * Semua angka datang dari SATU sumber (`approval_backlog_service.queue_detail`):
 * `count` (yang menunggu), `shown`/`hidden`/`truncated` (kejujuran saat daftar
 * dipotong), dan `days_waiting` per baris. Layar tidak menghitung ulang apa pun,
 * jadi mustahil berselisih dengan antrean di layar yang sama (INV-HOME-01).
 *
 * Fase 3 · P1 — `mode="link"` (D-07 PO Custom, D-28 Barang ditahan QC): papan TANPA tombol keputusan;
 * klik baris membuka dokumennya di layar utama (`onOpenRow(row)`, mis. lewat `boardRowLink()` di
 * `config/waitingBoards.js` + `openDocument`). Keputusan hanya di layar utama (satu dialog). Bawaan
 * `mode="act"` = perilaku lama (papan bisa ditindak).
 */
import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import SeeAllModal, { SeeAllFooter } from "./SeeAllModal";
import axios, { API } from "../services/apiClient";
import { askConfirm, askReason } from "../services/confirmService";
import { notifySuccess } from "../utils/feedback";
import { apiErrorText } from "../utils/apiError";
import Button from "./Button";
import EntityBadge from "./EntityBadge";
import { roleLabel } from "../config/roles";
import { tanpaKode } from "../utils/tanpaKode";

const tanpaPanah = (t) => String(t || "").replace(/\s*→$/, "");
const fmt = new Intl.NumberFormat("id-ID");
const fmtCur = (v) => `Rp ${fmt.format(Math.round(v || 0))}`;
const hasTitle = (r) => { const t = String(r?.title ?? "").trim(); return !!t && t !== "—" && t !== "-"; };

/** Umur tunggu diberi warna: "12 hari" dan "hari ini" bukan pekerjaan yang sama mendesaknya. */
function AgeBadge({ days, testId }) {
  const cls = days >= 7
    ? "bg-kn-danger-soft text-kn-danger-text"
    : days >= 3 ? "bg-kn-warning-soft text-kn-warning-text" : "bg-kn-neutral-soft text-kn-text-2";
  return (
    <span data-testid={testId}
      className={`shrink-0 rounded-full px-2 py-0.5 text-fs-12 font-bold tabular-nums ${cls}`}>
      {days === 0 ? "< 1 hari" : `${days} hari`}
    </span>
  );
}

export default function WaitingQueueBoard({
  board = {}, loading = false, unreadable = false, onRetry, onNavigate,
  showEntity = false, icon: Icon, accent, title,
  testIdBase, rowTestIdBase, gotoLabel = "Buka layarnya →", emptyText, gotoTestId,
  onActed, entityId = "all", mode = "act", onOpenRow,
}) {
  const rows = board.rows || [];
  const go = () => { if (board.view && onNavigate) onNavigate(board.view); };
  const linkMode = mode === "link";
  // Mode tautan: baris membuka DOKUMENNYA (terfokus) bila pemanggil memberi `onOpenRow`; selain itu layarnya.
  // G6-B (R2 b) — baris bertautan sendiri dari server (`row.link`) membuka dokumennya juga di mode keputusan.
  const openRow = (r) => {
    if (typeof onOpenRow === "function" && (linkMode || r.link)) onOpenRow(r); else go();
  };
  const judul = title || (board.label || "Menunggu keputusan");
  const [busyId, setBusyId] = useState("");
  const [actError, setActError] = useState("");
  // UI/UX 2026-06 — papan hanya menampilkan CUPLIKAN 5 teratas (paling lama dulu);
  // selebihnya lewat pop-up "Lihat semua" supaya papan tidak memanjang ke bawah.
  const [showAll, setShowAll] = useState(false);
  const visible = rows.slice(0, 5);
  /**
   * MUAT SISA BARIS (2026-06) — papan hanya membawa cuplikan dari server
   * (`truncated`). Saat pop-up dibuka, sisa dokumen diambil sendiri dari
   * `GET /approvals/queue-board/{key}` (definisi antrean yang SAMA, INV-HOME-01)
   * supaya "Lihat semua" benar-benar berarti semuanya — lengkap dengan tombol
   * keputusan per baris sesuai izin peran.
   */
  const [fullRows, setFullRows] = useState(null);
  const [fullLoading, setFullLoading] = useState(false);
  const [fullError, setFullError] = useState("");
  useEffect(() => { setFullRows(null); }, [board]);

  async function fetchAllRows() {
    setFullLoading(true); setFullError("");
    try {
      const params = { limit: 300 };
      if (entityId && entityId !== "all") params.entity_id = entityId;
      const res = await axios.get(`${API}/approvals/queue-board/${board.key}`, { params });
      setFullRows(res.data?.rows || []);
    } catch (e) {
      setFullError("Gagal memuat baris lainnya — menampilkan yang sudah dimuat.");
    } finally { setFullLoading(false); }
  }

  function openSeeAll() {
    setShowAll(true);
    if (board.truncated && board.key && !fullRows && !fullLoading) fetchAllRows();
  }

  /**
   * PAPAN BISA DITINDAK (2026-06) — keputusan selesai TANPA pindah layar.
   *
   * Sebelum ini setiap baris hanya bisa "dibuka": orang yang tanda tangannya ditunggu
   * melihat dokumennya di papan, lalu harus berpindah layar, mencari barisnya lagi,
   * baru bisa menekan Setujui. Yang paling sering terjadi bukan salah klik, melainkan
   * TIDAK diklik sama sekali.
   *
   * Yang TIDAK dipindahkan ke sini: aturannya. Path & wewenangnya datang dari server
   * (`approval_backlog_service.ACTION_META`) dan endpoint tujuannya tetap endpoint
   * persetujuan yang sudah ada — lengkap dengan pemisahan tugas, ambang nilai, dan
   * pemeriksaan status. Papan tidak boleh punya jalur tulis sendiri.
   */
  async function act(row) {
    const a = row.action;
    if (!a) return;
    // T5: server bisa menyatakan keputusan ini PASTI ditolak untuk dokumen ini
    // (pemisahan tugas / ambang Direksi). Tombolnya tampil mati beserta alasannya.
    if (a.blocked_reason) { setActError(a.blocked_reason); return; }
    const title = `${a.label} ${row.number}?`;
    const message = `${row.title || ""}${row.amount > 0 ? ` · ${fmtCur(row.amount)}` : ""}`;
    let note = "";
    if (a.note_field) {
      // T3 DIBAYAR: isian catatan hanya diminta bila endpointnya PUNYA tempat
      // menyimpannya (`note_field`).
      const res = await askReason({
        title, message, confirmLabel: a.label,
        reasonLabel: "Catatan (opsional)",
        reasonRequired: false,
        reasonPlaceholder: "Boleh dikosongkan",
        testId: `${rowTestIdBase}-confirm`,
      });
      if (res === null) return;                   // dibatalkan
      note = res;
    } else {
      // T2 DIBAYAR: dulu dialognya SELALU meminta catatan padahal endpoint tujuannya
      // tidak punya field catatan — apa yang diketik orang dibuang diam-diam.
      const ok = await askConfirm({
        title, message, confirmLabel: a.label,
        testId: `${rowTestIdBase}-confirm`,
      });
      if (!ok) return;
    }
    setBusyId(row.id); setActError("");
    try {
      const body = { ...(a.body || {}) };
      // T3 DIBAYAR: catatan KOSONG jangan dikirim — nilai "" menimpa default server
      // yang berarti (mis. alasan bawaan persetujuan stock opname) sehingga
      // penyesuaian stok tercatat tanpa alasan apa pun.
      if (a.note_field && note) body[a.note_field] = note;
      await axios.post(`${API}${a.path}`, body);
      notifySuccess(`${a.label}: ${row.number}`, "Papan diperbarui.");
      if (fullRows) fetchAllRows();          // pop-up "Lihat semua" ikut segar
      if (onActed) await onActed();
      else if (onRetry) await onRetry();
    } catch (e) {
      // G0-03: penolakan izin/teks server lewat apiErrorText (bukan detail mentah "Permission ditolak: …").
      setActError(e?.response?.data?.detail
        ? apiErrorText(e) : `Gagal ${a.label.toLowerCase()} ${row.number}.`);
    } finally { setBusyId(""); }
  }

  // Satu penggambar baris untuk kartu DAN pop-up "Lihat semua" (testid dibedakan
  // lewat `base` supaya tidak ganda saat pop-up terbuka).
  // UAT 24 Okt (audit UI tahap 2) — G0-01: di HP (< 640px) nomor dokumen dulu terpotong ("SORD-26(") karena
  // satu baris berbagi tempat dengan nominal, umur & tombol. Kini nomor utuh di baris sendiri, judul maks 2 baris,
  // dan nominal/umur/tombol turun ke baris berikutnya; di desktop susunannya tetap satu baris.
  const renderRow = (r, base) => (
    <div key={r.id || r.number}
      className="flex flex-wrap items-center gap-x-2 gap-y-1.5 rounded-lg border border-kn-divider bg-white px-3 py-2 hover:bg-kn-neutral-soft sm:flex-nowrap">
      <button type="button" data-testid={`${base}-${r.id}`}
        onClick={() => openRow(r)} title={linkMode ? `Buka ${r.number || "dokumen"}` : undefined}
        className="min-w-0 basis-full text-left sm:basis-auto sm:flex-1">
        <p className="flex flex-col text-fs-12 font-semibold text-kn-text sm:flex-row sm:items-center sm:gap-1.5">
          <span className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
            {r.number}
            {hasTitle(r) && <span className="hidden sm:inline" aria-hidden="true">·</span>}
          </span>
          {/* Audit UI tahap 2 (G3-31) — judul kosong/"—" tidak lagi dirakit menjadi "· —". */}
          {hasTitle(r) && <span className="min-w-0 line-clamp-2 sm:line-clamp-1">{r.title}</span>}
          {showEntity && r.entity_id ? <span className="shrink-0"><EntityBadge entityId={r.entity_id} /></span> : null}
        </p>
        <p className="line-clamp-2 text-fs-12 text-kn-text-2 sm:line-clamp-1">
          {/* Label peran dari registry (`Manajer`), bukan kode mentah (C1). */}
          {tanpaKode(r.note) || judul}{r.role ? ` · perlu ${roleLabel(r.role)}` : ""}
        </p>
      </button>
      {r.amount > 0 && (
        <span className="shrink-0 text-fs-12 font-bold tabular-nums text-kn-text">{fmtCur(r.amount)}</span>
      )}
      <AgeBadge days={r.days_waiting} testId={`${base}-age-${r.id}`} />
      {/* Tombol keputusan hanya ada bila SERVER memberi `action`: itu berarti
          pintunya nyata DAN peran ini memang berwenang. G0-01: tombol biru baku (.primary-button) di semua papan —
          warna aksen papan hanya untuk ikon & bingkai. */}
      {r.action && !linkMode && (
        <Button kecil className="ml-auto shrink-0 sm:ml-0" testId={`${base}-act-${r.id}`} sibuk={busyId === r.id}
          disabled={busyId === r.id || !!r.action.blocked_reason} onClick={() => act(r)}
          title={r.action.blocked_reason || `${r.action.label} langsung dari papan ini`}>{r.action.label}</Button>
      )}
    </div>
  );

  return (
    <div className="section-card min-w-0 p-4"
      data-testid={testIdBase} data-board-mode={mode}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {Icon ? <Icon size={15} className="shrink-0 text-kn-action" aria-hidden="true" /> : null}
          <h3 className="line-clamp-2 text-fs-14 font-bold sm:line-clamp-1">
            {judul} {unreadable ? "(—)" : `(${board.count ?? 0})`}
          </h3>
        </div>
        <Button jenis="teks" kecil className="shrink-0" onClick={go} disabled={!board.view}
          title={board.view ? undefined : "Layar tujuan belum dikirim server"} testId={gotoTestId || `${testIdBase}-goto`}>{tanpaPanah(gotoLabel)}</Button>
      </div>

      {loading ? (
        <div className="h-16 animate-pulse rounded-lg bg-white/70" />
      ) : unreadable ? (
        /* Kegagalan pemuatan TIDAK boleh tampil sebagai kabar baik (B5). */
        <div className="flex flex-col items-center justify-center gap-2 py-4 text-center"
          data-testid={`${testIdBase}-unreadable`}>
          <p className="text-fs-13 font-semibold text-kn-danger-text">
            {judul} tidak bisa dibaca
          </p>
          <p className="text-fs-12 text-kn-text-2">
            Data gagal dimuat — ini BUKAN berarti tidak ada yang menunggu keputusan.
          </p>
          {onRetry && (
            <Button kecil icon={RefreshCw} onClick={onRetry} testId={`${testIdBase}-retry`}>Coba lagi</Button>
          )}
        </div>
      ) : rows.length === 0 ? (
        <div className="flex h-16 items-center justify-center text-fs-13 text-kn-text-2"
          data-testid={`${testIdBase}-empty`}>
          {emptyText || "Tidak ada dokumen yang menunggu keputusan"}
        </div>
      ) : (
        <div className="grid gap-1.5" data-testid={`${testIdBase}-list`}>
          {actError && (
            <div className="notice-bar danger" data-testid={`${testIdBase}-act-error`}>
              <span>{actError}</span>
              <button onClick={() => setActError("")}>×</button>
            </div>
          )}
          {visible.map((r) => renderRow(r, rowTestIdBase))}
          {/* Angka di judul tidak boleh lebih besar dari daftar di layar yang sama
              TANPA satu pun tanda (B2): kartu = cuplikan 5 teratas, pop-up = semuanya. */}
          <SeeAllFooter shown={visible.length} total={board.count ?? rows.length}
            label="dokumen" onClick={openSeeAll}
            testId={`${testIdBase}-see-all`}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-kn-divider bg-white px-3 py-2 text-fs-12 font-semibold text-kn-action hover:bg-kn-neutral-soft" />
        </div>
      )}

      <SeeAllModal open={showAll} onClose={() => setShowAll(false)}
        title={judul} icon={Icon} accent={accent} rows={fullRows ?? rows}
        subtitle="Terurut dari yang paling lama menunggu"
        rowText={(r) => `${r.number || ""} ${r.title || ""} ${r.note || ""}`}
        renderRow={(r) => renderRow(r, `${rowTestIdBase}-modal`)}
        listClassName="grid gap-1.5 p-3"
        testId={`${testIdBase}-see-all-modal`}
        footerNote={fullLoading ? (
          <p className="mb-1.5 flex items-center justify-center gap-1.5 text-fs-12 text-kn-text-2"
            data-testid={`${testIdBase}-fetching-all`}>
            <RefreshCw size={11} className="animate-spin" />
            Memuat {board.hidden ?? ""} dokumen lainnya…
          </p>
        ) : (board.truncated && !fullRows) ? (
          /* Pengambilan penuh gagal / belum jalan — kejujuran pemotongan SERVER tetap
             tampil beserta jalan keluarnya (layar penuh). */
          <button type="button" data-testid={`${testIdBase}-truncated`}
            onClick={go} disabled={!board.view}
            className="mb-2 w-full rounded-lg border border-dashed border-kn-divider bg-white px-3 py-1.5 text-fs-12 font-semibold text-kn-action disabled:opacity-40">
            {fullError ? `${fullError} · ` : ""}Server memuat {board.shown ?? rows.length} dari {board.count} —
            {" "}{board.hidden ?? (board.count - rows.length)} lainnya belum tampil ·
            {" "}{gotoLabel}
          </button>
        ) : null} />
    </div>
  );
}
