/**
 * HomeWaitingBoards — papan "menunggu keputusan" untuk SEMUA beranda (Control Tower, Dasbor Manajer, Beranda Sales).
 *
 * Fase 3 · P3 (D-07/D-28, keputusan pemilik 26 Okt): papan **PO Custom** dan **Barang ditahan QC** di beranda kini
 * TAUTAN (`mode="link"`): tanpa tombol Setujui/Lepas, klik baris membuka dokumennya di layar utama (Pesanan Khusus
 * terfokus · SPK Inspeksi) — keputusan hanya di sana dengan SATU dialog (`services/approvalDecisions.js`). Papan
 * lain (kontrabon, retur antar-PT, tagihan, …) tetap bisa ditindak seperti dulu. Daftar papan tautan =
 * `HOME_LINK_BOARDS` (config/waitingBoards.js) supaya tiga beranda (dan beranda HP, P7) tidak berselisih.
 *
 * Dulu tiap beranda menggambar papannya sendiri dengan salinan prop yang sama; kini satu komponen.
 * Props: `boards` (hasil `selectWaitingBoards`) · `loading` · `unreadable` · `onRetry` · `onActed` · `onNavigate(view)`
 *   · `onOpenDocument(link)` (bawaan `useAppNav().openDocument`) · `entityId` · `showEntity` · `testId` (pembungkus)
 *   · `ids(board)` → `{ testIdBase, rowTestIdBase, gotoTestId }` · `look(board, look)` → `{ title, emptyText }`
 *   (penimpa teks per beranda, mis. "· pelanggan Anda") · `className`.
 */
import { CheckCircle2 } from "lucide-react";
import WaitingQueueBoard from "../../components/WaitingQueueBoard";
import { useAppNav } from "../../context/AppNavContext";
import { boardLook, boardRowLink, isLinkBoard, LINK_BOARD_PRESET } from "../../config/waitingBoards";

export default function HomeWaitingBoards({
  boards = [], loading = false, unreadable = false, onRetry, onActed, onNavigate, onOpenDocument,
  entityId = "all", showEntity = false, testId, ids, look: lookOverride, className = "grid gap-3",
}) {
  const nav = useAppNav();
  const openDoc = onOpenDocument || nav.openDocument;
  // Papan kosong cukup namanya dalam satu baris; papan yang belum/tidak terbaca tetap digambar utuh (B5: bukan kabar baik).
  const terbaca = !loading && !unreadable;
  const berisi = terbaca ? boards.filter((b) => (b.count ?? (b.rows || []).length) > 0) : boards;
  const kosong = terbaca ? boards.filter((b) => !berisi.includes(b)) : [];
  const judulPapan = (b) => { const l = boardLook(b.key); return (lookOverride ? lookOverride(b, l).title : "") || l.title || b.label; };
  if (boards.length === 0) return null;
  return (
    <div className={className} data-testid={testId}>
      {berisi.map((b) => {
        const look = boardLook(b.key);
        const asLink = isLinkBoard(b.key);
        const own = ids ? ids(b) : {};
        const txt = lookOverride ? lookOverride(b, look) : {};
        // Tombol "Buka …" papan tautan membawa preset layar tujuan (Pesanan Khusus › Menunggu Persetujuan).
        const goto = (view) => {
          const preset = asLink ? LINK_BOARD_PRESET[b.key] : null;
          if (preset && nav.canOpen(view)) nav.go(view, { preset });
          else if (onNavigate) onNavigate(view);
        };
        return (
          <WaitingQueueBoard key={b.key} board={b} loading={loading}
            entityId={entityId} unreadable={unreadable} onRetry={onRetry} onActed={onActed}
            mode={asLink ? "link" : "act"}
            /* G6-B R3 (b) — di mode keputusan `onOpenRow` hanya dipakai baris bertautan sendiri dari server (`row.link`). */
            onOpenRow={(row) => openDoc?.(boardRowLink(b, row))}
            onNavigate={goto}
            showEntity={showEntity} icon={look.icon} accent={look.accent} gotoLabel={look.goto}
            title={txt.title || look.title} emptyText={txt.emptyText || look.empty}
            testIdBase={own.testIdBase} rowTestIdBase={own.rowTestIdBase} gotoTestId={own.gotoTestId} />
        );
      })}
      {kosong.length > 0 && (
        <p className="flex items-start gap-1.5 text-fs-13 text-kn-text-2" data-testid={testId ? `${testId}-kosong` : undefined}>
          <CheckCircle2 size={16} className="mt-px shrink-0 text-kn-success-text" aria-hidden="true" />
          <span>Tidak ada yang menunggu: {kosong.map(judulPapan).join(", ")}.</span>
        </p>
      )}
    </div>
  );
}
