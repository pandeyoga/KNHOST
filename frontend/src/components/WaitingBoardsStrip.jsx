/**
 * WaitingBoardsStrip — papan "menunggu keputusan" yang bisa ditempel di layar KERJA,
 * bukan hanya di beranda.
 *
 * KENAPA ADA (2026-06): keputusan yang menahan BARANG (tugas transfer, stock opname,
 * barang ditahan QC) hanya terlihat kalau petugas kebetulan membuka tab yang tepat di
 * layar Operasi. Barang bisa berhenti berhari-hari tanpa satu layar pun menyebutnya —
 * kelas cacat "salah tetapi tenang" yang sama seperti B5.
 *
 * Semua angka & umur tunggu datang dari backend (`approval_backlog_service` lewat
 * `/api/home/*`), jadi papan ini tidak boleh punya pendapat sendiri (INV-HOME-01).
 * Keadaan gagal-baca memakai perilaku yang sama dengan beranda: papan utama TETAP
 * digambar dengan pesan "tidak bisa dibaca" + tombol Coba lagi (regresi B5).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";
import WaitingQueueBoard from "./WaitingQueueBoard";
import { boardLook, boardRowLink, selectWaitingBoards } from "../config/waitingBoards";

/**
 * Fase 3 · P1 — `linkKeys` (mis. `["inspection_hold"]`, D-28): papan dengan kunci ini digambar `mode="link"`
 * (tanpa tombol keputusan; klik baris → `onOpenDocument(boardRowLink(board, row))` membuka dokumennya di
 * layar utama). Papan lain tetap bisa ditindak seperti dulu; G6-B (R2 b) — barisnya yang membawa tautan sendiri dari
 * server (`row.link`, mis. selisih faktur jasa makloon → Order Makloon) juga membuka dokumennya.
 */
export default function WaitingBoardsStrip({
  endpoint, entityId = "all", primaryKey, testIdPrefix, onNavigate, onActed, scopeNote = "",
  linkKeys = [], onOpenDocument,
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  // PK-17 (IA-03) — 403 = peran ini memang tidak berhak atas papan (bukan "gagal memuat"): papan tidak digambar.
  const [denied, setDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = entityId && entityId !== "all" ? { entity_id: entityId } : {};
      const res = await axios.get(`${API}${endpoint}`, { params });
      setData(res.data || null);
      setFailed(false);
      setDenied(false);
    } catch (e) {
      if (e?.response?.status === 403) { setDenied(true); setFailed(false); }
      else setFailed(true);
    } finally { setLoading(false); }
  }, [endpoint, entityId]);
  useEffect(() => { load(); }, [load]);

  if (denied) return null;

  const unreadable = !loading && (failed || !data);
  const boards = selectWaitingBoards(data, unreadable, primaryKey);
  const showEntity = !entityId || entityId === "all";

  return (
    <div className="mb-3 grid gap-2" data-testid={`${testIdPrefix}-boards`}>
      {scopeNote && <p data-testid={`${testIdPrefix}-boards-scope`} className="text-[10.5px] font-semibold uppercase tracking-wide text-[#8E8E93]">{scopeNote}</p>}
      {boards.map((b) => {
        const look = boardLook(b.key);
        const asLink = linkKeys.includes(b.key);
        return (
          <WaitingQueueBoard key={b.key} board={b} loading={loading && !data}
            mode={asLink ? "link" : "act"}
            onOpenRow={onOpenDocument ? (row) => onOpenDocument(boardRowLink(b, row)) : undefined}
            entityId={entityId}
            unreadable={unreadable} onRetry={load}
            /* T6 DIBAYAR (2026-06c): sesudah keputusan, BUKAN hanya papan ini yang
               harus segar — daftar di bawahnya (tab Transfer, antrean Meja Finance)
               memakai data yang sama. Dua angka berbeda di satu layar = INV-HOME-01. */
            onActed={async () => { await load(); if (onActed) await onActed(); }}
            onNavigate={(view) => onNavigate && onNavigate(view, b.key)}
            showEntity={showEntity} icon={look.icon} accent={look.accent}
            gotoLabel={look.goto} emptyText={look.empty} title={look.title}
            testIdBase={`${testIdPrefix}-board-${b.key}`}
            rowTestIdBase={`${testIdPrefix}-board-${b.key}-row`} />
        );
      })}
    </div>
  );
}
