/**
 * DetailPopup — cangkang pop-up "Lihat detail lengkap" (2026-06).
 * Panel samping daftar (PO, dsb.) kini hanya RINGKASAN tanpa scroll; seluruh isi
 * panjangnya pindah ke sini. Portal ke <body> + z-[120] (kartu produk/daftar bisa
 * punya stacking context sendiri — pelajaran dari bug modal filter POS).
 */
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";

export default function DetailPopup({
  open, onClose, title, subtitle = "", badges = null,
  testId = "detail-popup", maxWidth = "max-w-3xl", footer = null, children,
}) {
  useEscapeClose(open, onClose);
  if (!open) return null;
  return createPortal(
    <div className="modal-overlay kn-sheet-overlay fixed inset-0 z-[120] flex items-start justify-center overflow-y-auto bg-black/40 p-4 sm:items-center"
      style={{ zIndex: 120 }}
      data-testid={`${testId}-overlay`} {...overlayDismiss(onClose)}>
      <div role="dialog" aria-modal="true" aria-label={title} data-testid={testId}
        className={`kn-modal-card kn-sheet my-auto w-full ${maxWidth}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="kn-modal-head sticky top-0 z-10">
          <div className="min-w-0">
            <h3 className="kn-modal-title flex flex-wrap items-center gap-2" data-testid={`${testId}-title`}>
              <span className="min-w-0 truncate">{title}</span>{badges}
            </h3>
            {subtitle && <p className="kn-modal-subtitle">{subtitle}</p>}
          </div>
          <button type="button" className="icon-button btn-sm" aria-label="Tutup" title="Tutup (Esc)"
            data-testid={`${testId}-close`} onClick={onClose}><X size={16} /></button>
        </div>
        <div className="kn-sheet-body max-h-[calc(100dvh-9rem)] overflow-y-auto px-[18px] py-4" data-testid={`${testId}-body`}>
          {children}
        </div>
        {footer && <div className="kn-modal-foot sticky bottom-0"><div className="kn-modal-actions">{footer}</div></div>}
      </div>
    </div>,
    document.body
  );
}
