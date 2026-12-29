import { useEffect } from "react";
import { X } from "lucide-react";
import ErrorNotice from "@/components/ErrorNotice";
import useGalatJendela from "@/hooks/useGalatJendela";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";
import { useZLapis } from "@/utils/lapisan";
import JendelaPortal from "@/components/JendelaPortal";

/**
 * DetailModal — **standar pop-up untuk PANEL RINCIAN** (klik baris → detail), FASE P7.
 *
 * MASALAH YANG DISELESAIKAN (keluhan pemilik, berulang)
 * =====================================================
 * FASE P4 sudah mewajibkan tombol **"Buat/Ubah"** memakai pop-up (`FormModal`), dengan
 * alasan yang ditulis di berkas itu: form yang diselipkan di tengah halaman mendorong
 * daftar data ke bawah lipatan, pengguna tak sadar formnya terbuka, lalu menyimpulkan
 * "tombolnya tidak berfungsi".
 *
 * Persoalan yang SAMA masih ada untuk **panel rincian**, dan tidak pernah tercakup:
 * pada 9 layar, mengklik satu baris tabel merender panel detail sebagai **saudara di
 * bawah tabelnya**. Diukur pada `ar-aging` (layar yang dilaporkan pemilik): tabel
 * "Piutang per Pelanggan" + tabel ringkasan + catatan kaki berada di antara baris yang
 * diklik dan panel yang muncul — jadi setelah mengklik, **tidak ada perubahan apa pun
 * yang terlihat di layar**; rinciannya ada, tetapi di luar pandangan. Semakin panjang
 * tabelnya, semakin jauh. Pengguna menyimpulkan kliknya tidak berfungsi, lalu mengklik
 * baris lain — dan panel di bawah diam-diam berganti isi.
 *
 * KEPALA JENDELA DIGAMBAR DI SINI (`framed`, pemilik 27 Des)
 * ---------------------------------------------------------
 * Dulu tiap isi menggambar judul dan tombol tutupnya sendiri, sehingga 35 jendela punya kepala yang berbeda-beda.
 * Sekarang bilah kepala (`judul`, bawaan = `label`; `ket` di bawahnya; `ikon`; tombol ×) sama dengan `FormModal`, dan isi
 * tidak menggambar judul jendela atau tombol tutup lagi. Tanpa `framed`, isi memakai kelas `kn-jendela-panel` dengan
 * kepala `kn-modal-head kn-kepala-panel`.
 *
 * Yang dibereskan di satu tempat (sama seperti `FormModal`, supaya perilaku pop-up di
 * aplikasi ini hanya ada SATU macam):
 *  · **Esc menutup**;
 *  · **backdrop pakai `overlayDismiss()`** — INV-UI-01: memilih opsi pada dropdown
 *    ber-portal Radix di dalam panel TIDAK boleh menutup pop-upnya;
 *  · **scroll halaman di belakang dikunci**, isi panjang di-scroll di dalam lapisan;
 *  · `role="dialog"` + `aria-modal` + nama yang terbacakan.
 *
 * Dijaga `scripts/guardrails/verify_detail_modal.py` (INV-UI-08).
 *
 * Fase 3 · P1 (L-03/L-04) — di layar ≤640 px pop-up ini LAYAR PENUH (100dvh, sudut lurus). `framed`: isi bergulir di bawah
 * bilah kepala yang tetap di tempat; tanpa `framed`: panel anak yang bergulir.
 * API tidak berubah; gaya di `styles/components.css` (`.kn-detail-*`).
 */
const SIZES = {
  md: "max-w-2xl",
  lg: "max-w-4xl",
  xl: "max-w-6xl",
  full: "max-w-[1400px]",
};

export default function DetailModal({
  open = true,
  onClose,
  size = "xl",
  label = "Rincian",
  testId = "detail-modal",
  // Sesi #087 — `framed`: panel yang TIDAK punya kartu sendiri (root `grid gap-3`) dibungkus
  // kartu putih di sini; tanpa itu isinya melayang transparan di atas halaman (laporan pemilik).
  framed = false,
  // Bilah kepala jendela `framed`: `judul` boleh berisi lencana; `tutupTestId` untuk jendela yang tombol tutupnya sudah punya nama uji.
  judul = null,
  ket = null,
  ikon: Ikon = null,
  tutupTestId = "",
  // Penolakan atas tombol di dalam jendela `framed`: menempel di bawah isinya, sama dengan `DetailPopup`.
  error = "",
  onDismissError,
  children,
}) {
  const galat = useGalatJendela(open, error);
  // Esc menutup lewat tumpukan lapisan (INV-UI-10): pemilih/dropdown di dalam panel
  // rincian menutup dirinya saja, panelnya tetap terbuka.
  useEscapeClose(open, onClose);
  const z = useZLapis(open);

  useEffect(() => {
    if (!open) return undefined;
    const sebelumnya = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = sebelumnya; };
  }, [open]);

  if (!open) return null;

  return (
    <JendelaPortal>
    <div
      className="modal-overlay kn-modal-overlay fixed inset-0 flex items-start justify-center overflow-y-auto p-4 sm:items-center" style={{ zIndex: z }}
      data-testid={`${testId}-overlay`}
      {...overlayDismiss(onClose)}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        data-testid={testId}
        className={`kn-detail-modal ${framed ? "kn-detail-framed" : ""} w-full ${SIZES[size] || SIZES.xl} my-auto`}
        onClick={(e) => e.stopPropagation()}
      >
        {framed ? (
          <div className="kn-detail-frame flex max-h-[calc(100dvh-2rem)] flex-col">
            <div className="kn-modal-head">
              <div className="kn-modal-titles">
                {Ikon && <span className="kn-modal-icon"><Ikon size={16} aria-hidden="true" /></span>}
                <div className="min-w-0">
                  <div className="kn-modal-title flex flex-wrap items-center gap-x-2 gap-y-1">{judul || label}</div>
                  {ket && <div className="text-fs-13 text-kn-text-2">{ket}</div>}
                </div>
              </div>
              {typeof onClose === "function" && (
                <button type="button" aria-label="Tutup" title="Tutup (Esc)" data-testid={tutupTestId || `${testId}-close-x`}
                  onClick={onClose} className="kn-detail-close icon-button shrink-0">
                  <X size={16} />
                </button>
              )}
            </div>
            <div className="kn-detail-isi min-h-0 flex-1 overflow-y-auto p-4">
              {children}
            </div>
            {galat && <div className="shrink-0 border-t border-kn-divider px-4 pb-[env(safe-area-inset-bottom)] pt-3 [&>.notice-bar]:!mb-3"><ErrorNotice message={galat} onDismiss={onDismissError} testId={`${testId}-error`} /></div>}
          </div>
        ) : children}
      </div>
    </div>
    </JendelaPortal>
  );
}
