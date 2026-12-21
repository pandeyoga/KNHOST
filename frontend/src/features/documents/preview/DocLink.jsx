/**
 * DocLink (Meja gelombang 2) — nomor dokumen sebagai tautan pembuka pratinjau pop-up.
 * Tanpa id dokumen, tanpa izin baca jenisnya, atau di luar penyedia navigasi → teks biasa (bukan tombol mati / 403).
 * `link` (opsional) — tautan layar dari peta dokumen server; dipakai bila jenisnya tidak punya pratinjau pop-up.
 * Pola sama dengan `CardLink` (`features/finance/cards/partyCards.jsx`): izin dari `perms` (= `currentUser.permissions`).
 */
import { useAppNav } from "../../../context/AppNavContext";
import { canPreview } from "./docPreviewRegistry";

export default function DocLink({ docType, docId, number, entityId, perms, testId, className = "", children, link }) {
  const nav = useAppNav();
  const label = children || number || "—";
  if (!docId || !nav.previewsEnabled || !canPreview(perms, docType)) {
    // ADAPTASI (tinjauan akhir I2) — opt-in: jenis tanpa pratinjau pop-up tetapi bertautan layar dari peta dokumen
    // server (`link` = `doc_refs_service.link_of`: view/tab/focus) → tombol yang membuka layarnya (rincian dibuka
    // pembaca fokus layar itu). Layar yang tidak boleh dibuka peran ini → teks biasa.
    if (docId && link?.view && nav.canOpen(link.view)) {
      return (
        <button type="button" className={`link-button text-left ${className}`.trim()} data-testid={testId}
          title="Buka dokumen" onClick={(e) => { e.stopPropagation(); nav.openDocument({ ...link, number: number || link.number }); }}>
          {label}
        </button>
      );
    }
    return <span className={className} data-testid={testId ? `${testId}-text` : undefined}>{label}</span>;
  }
  return (
    <button type="button" className={`link-button text-left ${className}`.trim()} data-testid={testId}
      title="Lihat ringkasan dokumen"
      onClick={(e) => {
        e.stopPropagation();
        nav.openDocPreview({ docType, docId, ...(number ? { number } : {}), ...(entityId ? { entityId } : {}) });
      }}>
      {label}
    </button>
  );
}
