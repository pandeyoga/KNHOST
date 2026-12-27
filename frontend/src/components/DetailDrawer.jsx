import { XCircle } from "lucide-react";
import { useEscapeClose } from "@/utils/escapeLayers";

export default function DetailDrawer({ detail, onClose, onNavigate }) {
  useEscapeClose(!!detail, onClose, false);   // Esc menutup drawer agar tidak menghalangi baris di belakangnya
  if (!detail) return null;
  return (
    // M18 (pemilik 16 Nov) — dulu kartu melayang di atas tabel. Kini PANEL TETAP setinggi layar di kanan (di layar lebar
    // konten utama diberi ruang — App `xl:pr-[404px]`), bergulir sendiri; di layar sempit tetap lembar kanan.
    <aside data-testid="interactive-detail-drawer"
      className="fixed bottom-0 right-0 top-[var(--topbar-h)] z-40 w-[min(388px,100vw)] overflow-y-auto border-l border-kn-divider bg-white px-4 pb-4 no-print"
      role="complementary" aria-label="Rincian">
      <div className="kn-modal-head kn-kepala-panel -mx-4 mb-3">
        <div className="min-w-0">
          <p data-testid="detail-drawer-kicker" className="text-fs-12 font-semibold text-kn-action">Rincian</p>
          <h3 data-testid="detail-drawer-title" className="mt-0.5 text-fs-16 font-bold tracking-tight">{detail.title}</h3>
        </div>
        <button data-testid="detail-drawer-close-button" className="icon-button" onClick={onClose} aria-label="Tutup"><XCircle size={14} /></button>
      </div>
      <p data-testid="detail-drawer-body" className="mt-2 text-fs-12 text-kn-neutral">{detail.body}</p>
      <div className="mt-3 grid gap-1.5">
        {(detail.facts || []).map((fact, index) => <div data-testid={`detail-drawer-fact-${index}`} key={fact.label} className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2"><p className="text-fs-12 font-semibold text-kn-text-2">{fact.label}</p><p className="text-fs-13 font-semibold">{fact.value}</p></div>)}
      </div>
      {detail.target && <button data-testid="detail-drawer-navigate-button" className="primary-button mt-3 w-full" onClick={() => onNavigate(detail.target)}>{detail.cta || "Buka halaman terkait"}</button>}
    </aside>
  );
}
