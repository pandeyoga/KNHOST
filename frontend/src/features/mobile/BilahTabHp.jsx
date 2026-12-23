/**
 * BilahTabHp — bilah tab bawah aplikasi HP (ikon + tulisan, angka merah). Dipakai kerangka aplikasi HP (`MobileShell`) dan
 * layar bersama yang dibuka dari HP (`App.js`), supaya bilahnya tidak pernah hilang. Daftar tabnya dari `mobileTabs.js`.
 */
import { Menu } from "lucide-react";

export const TAB_LAINNYA = { id: "more", label: "Lainnya", icon: Menu };
export const angkaLencana = (n) => (n > 99 ? "99+" : String(n));
const IDS = { tab: "mobile-tab-btn-", tabbar: "mobile-tabbar" };

export default function BilahTabHp({ tabs, aktif, onPilih, ids = IDS }) {
  return (
    <nav className="m-tabbar no-print" data-testid={ids.tabbar} aria-label="Menu utama">
      {tabs.map((t) => {
        const Icon = t.icon; const on = t.id === aktif;
        return (
          <button type="button" key={t.id} data-testid={`${ids.tab}${t.id}`} className={`m-tab ${on ? "active" : ""}`} onClick={() => onPilih(t)}
            aria-current={on ? "page" : undefined}>
            <span className="m-tab-ico">
              <Icon size={22} strokeWidth={on ? 2.4 : 2} aria-hidden="true" />
              {Number(t.badge) > 0 && <span className="m-tab-badge" data-testid={t.badgeTestId || `${ids.tab}${t.id}-badge`}>{angkaLencana(Number(t.badge))}</span>}
            </span>
            {t.label}
          </button>
        );
      })}
    </nav>
  );
}
