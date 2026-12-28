/**
 * MobileAccountMenu — isi baku tab "Lainnya" di SEMUA aplikasi HP (fase 3 · P7, L-09 + D-26; urutan Des 2026).
 *
 *   [isi khusus aplikasi] → menu kerja lengkap + kotak cari (`MenuHp`) → profil → notifikasi & pasang aplikasi → SATU
 *   "Tampilan desktop" (D-26) → Ganti kata sandi → Keluar.
 * Ganti PT ada di kepala layar (`MobileShell`), tidak diulang di sini.
 *
 * Props: `user` · `onOpenFull` · `onForceDesktop` · `onLogout` · `header` (paling atas, mis. antrean offline Sales)
 *   · `children` (menu khusus aplikasi) · `menuHp`/`kecuali`/`kembar`/`akhir`/`testPrefix` (lihat `MenuHp`) · `footer`.
 * Testid baku: `mobile-account-menu`, `mobile-account-profile`, `mobile-force-desktop`, `mobile-ganti-sandi`, `mobile-logout`.
 */
import { useState } from "react";
import { ChevronRight, KeyRound, LogOut, Monitor, UserCircle } from "lucide-react";
import { JendelaSandi } from "../../components/GantiSandi";
import { roleLabel } from "../../config/roles";
import { tinggalkan } from "../../utils/penjagaIsian";
import MenuHp from "./MenuHp";
import { MobileInstallCard, MobilePushCard, dropPushSubscription } from "../sales/mobile/MobilePwa";

function ProfileCard({ user }) {
  const display = user?.name || "Pengguna";
  return (
    <div className="m-card flex items-center gap-3 p-4" data-testid="mobile-account-profile">
      <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-kn-action text-fs-16 font-bold text-white">
        {display.slice(0, 1).toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate kn-hp-title">{display}</p>
        <p className="truncate kn-hp-support">{user?.email}</p>
        {/* FASE E-8 — label peran dari registry (id mentah `sales_admin` tampil buruk). */}
        <p className="text-fs-14 font-semibold text-kn-action">{user?.role_label || roleLabel(user?.role)}</p>
      </div>
      <UserCircle size={22} className="text-kn-field-border" />
    </div>
  );
}

export default function MobileAccountMenu({
  user, onOpenFull, onForceDesktop, onLogout, header = null, children = null, menuHp, kecuali, kembar, testPrefix, akhir = null, footer = "",
}) {
  const [sandi, setSandi] = useState(false);
  return (
    <div className="space-y-3" data-testid="mobile-account-menu">
      {header}
      <MenuHp user={user} onOpenFull={onOpenFull} menuHp={menuHp} kecuali={kecuali} kembar={kembar} testPrefix={testPrefix} akhir={akhir}>{children}</MenuHp>
      <ProfileCard user={user} />
      <MobilePushCard />
      <MobileInstallCard />
      <div className="m-card px-4" data-testid="mobile-account-actions">
        {/* D-26 — SATU pintu ke tampilan desktop untuk semua aplikasi HP (dulu ikon app bar, panel Ringkas & baris MD). */}
        {onForceDesktop && (
          <button type="button" data-testid="mobile-force-desktop" onClick={onForceDesktop} className="m-list-row m-press min-h-touch w-full text-left">
            <span className="inline-flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-kn-neutral-soft"><Monitor size={17} className="text-kn-neutral" /></span>
            <div className="min-w-0 flex-1">
              <p className="kn-hp-info font-semibold">Tampilan desktop</p>
              <p className="truncate kn-hp-support">Beralih ke antarmuka penuh; kembali lewat tombol "Kembali ke aplikasi HP"</p>
            </div>
            <ChevronRight size={16} className="text-kn-field-border" />
          </button>
        )}
        <button type="button" data-testid="mobile-ganti-sandi" onClick={() => setSandi(true)} className="m-list-row m-press min-h-touch w-full text-left">
          <span className="inline-flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-kn-neutral-soft"><KeyRound size={17} className="text-kn-neutral" /></span>
          <div className="min-w-0 flex-1"><p className="kn-hp-info font-semibold">Ganti kata sandi</p></div>
          <ChevronRight size={16} className="text-kn-field-border" />
        </button>
        <button type="button" data-testid="mobile-logout" onClick={() => tinggalkan(async () => { await dropPushSubscription(); onLogout?.(); })} className="m-list-row m-press min-h-touch w-full text-left">
          <span className="inline-flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-kn-danger-soft"><LogOut size={17} className="text-kn-danger-text" /></span>
          <div className="min-w-0 flex-1"><p className="kn-hp-info font-semibold text-kn-danger-text">Keluar</p></div>
        </button>
      </div>
      <JendelaSandi open={sandi} onClose={() => setSandi(false)} user={user} />
      {footer && <p className="pt-1 text-center kn-hp-support" data-testid="mobile-account-footer">{footer}</p>}
    </div>
  );
}
