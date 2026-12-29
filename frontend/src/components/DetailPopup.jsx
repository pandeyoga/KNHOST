/**
 * DetailPopup — cangkang pop-up "Lihat detail lengkap" (2026-06).
 * Panel samping daftar (PO, dsb.) kini hanya RINGKASAN tanpa scroll; seluruh isi
 * panjangnya pindah ke sini. Portal ke <body> (kartu produk/daftar bisa punya stacking context sendiri — pelajaran
 * dari bug modal filter POS); urutan tumpukannya dari `utils/lapisan.js`.
 * Di panel Meja Peran (`context/FormDiPanelContext`) isinya digambar di tempat dan `footer`-nya pindah ke kaki panel; `busy` (sedang
 * menyimpan) dan `dirty` (pilihannya sudah diubah) menahan orangnya pindah sebelum ditanya (`utils/penjagaIsian`).
 * `error` (PP-12) = penolakan atas tombol yang ditekan di jendela ini: menempel di atas kakinya, selalu terlihat walau isinya digulir. Bilah galat
 * halaman di belakang tertutup jendela ini, jadi tidak terbaca; dijaga `__tests__/galatDiJendela.test.js`. Cukup `error={galat}` dan
 * `onDismissError={() => setGalat("")}`: hanya galat yang datang selagi jendelanya terbuka yang tampil (`useGalatJendela`), dan menutupnya ikut mengosongkannya.
 */
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import ErrorNotice from "@/components/ErrorNotice";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";
import useGalatJendela from "@/hooks/useGalatJendela";
import { useZLapis } from "@/utils/lapisan";
import { daftarPenjaga } from "@/utils/penjagaIsian";
import useSimpanLama, { TEKS_BELUM_DIJAWAB } from "@/hooks/useSimpanLama";
import { JendelaBiasa, useFormDiPanel } from "@/context/FormDiPanelContext";

export default function DetailPopup({
  open, onClose: onTutup, title, subtitle = "", badges = null,
  testId = "detail-popup", maxWidth = "max-w-3xl", footer = null, actions = null, busy = false, dirty = false, error = "", onDismissError, children,
}) {
  const panel = useFormDiPanel();
  const teksGalat = useGalatJendela(open, error);
  const onClose = teksGalat && onDismissError && onTutup ? () => { onDismissError(); onTutup(); } : onTutup;
  const lama = useSimpanLama(open && !!panel && busy);
  const isi = useRef({});
  isi.current = { busy, dirty, lama };
  const diPanel = open && !!panel;
  useEffect(() => (diPanel ? daftarPenjaga({ berisi: () => isi.current.dirty, sibuk: () => isi.current.busy && !isi.current.lama, belumDijawab: () => isi.current.lama }) : undefined), [diPanel]);
  useEscapeClose(open && !panel, onClose);
  const z = useZLapis(open && !panel);
  if (!open) return null;
  const galat = teksGalat ? <ErrorNotice message={teksGalat} onDismiss={onDismissError} testId={`${testId}-error`} /> : null;
  if (panel) {
    return (
      <div data-testid={testId} role="group" aria-label={typeof title === "string" ? title : undefined} className={panel.rapat ? undefined : "px-3.5 py-3"}>
        <JendelaBiasa>{children}</JendelaBiasa>
        {lama && panel.galat && createPortal(<p data-testid={`${testId}-belum-dijawab`} role="alert" className="notice-bar warning !mb-2">{TEKS_BELUM_DIJAWAB}</p>, panel.galat)}
        {galat && (panel.galat ? createPortal(galat, panel.galat) : galat)}
        {footer && panel.kaki && createPortal(footer, panel.kaki)}
      </div>
    );
  }
  return createPortal(
    <div className="modal-overlay kn-sheet-overlay fixed inset-0 flex items-start justify-center overflow-y-auto p-4 sm:items-center"
      style={{ zIndex: z }}
      data-testid={`${testId}-overlay`} {...overlayDismiss(onClose)}>
      <div role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined}
        aria-labelledby={typeof title === "string" ? undefined : `${testId}-title`} data-testid={testId}
        className={`kn-modal-card kn-sheet my-auto flex max-h-[calc(100dvh-2rem)] w-full flex-col ${maxWidth}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="kn-modal-head z-10 shrink-0 max-sm:flex-wrap">
          <div className="min-w-0 max-sm:flex-1">
            <h3 id={`${testId}-title`} className="kn-modal-title flex flex-wrap items-center gap-2" data-testid={`${testId}-title`}>
              <span className="min-w-0 truncate max-sm:whitespace-normal">{title}</span>{badges}
            </h3>
            {subtitle && <p className="kn-modal-subtitle">{subtitle}</p>}
          </div>
          {/* `actions` = tombol dokumen di kepala jendela (Cetak, Bagikan, satu tombol utama); tombol tutup selalu paling kanan.
              Di HP tombolnya turun ke baris kedua, supaya judul dan nama pelanggan tidak terjepit. */}
          <div className="flex shrink-0 items-center gap-2 max-sm:contents">
            {actions && <div className="flex items-center gap-2 max-sm:order-last max-sm:w-full max-sm:flex-wrap">{actions}</div>}
            <button type="button" className="icon-button btn-sm" aria-label="Tutup" title="Tutup (Esc)"
              data-testid={`${testId}-close`} onClick={onClose}><X size={16} /></button>
          </div>
        </div>
        <div className="kn-sheet-body min-h-0 flex-1 overflow-y-auto px-[18px] py-4" data-testid={`${testId}-body`}>
          {children}
        </div>
        {galat && <div className={`shrink-0 border-t border-kn-divider px-[18px] pt-3 [&>.notice-bar]:!mb-3 ${footer ? "" : "pb-[env(safe-area-inset-bottom)]"}`}>{galat}</div>}
        {footer && <div className="kn-modal-foot shrink-0"><div className="kn-modal-actions">{footer}</div></div>}
      </div>
    </div>,
    document.body
  );
}
