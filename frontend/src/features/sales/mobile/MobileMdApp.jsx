/**
 * MobileMdApp — aplikasi HP untuk MD / Merchandiser (dulu jatuh ke inbox generik MobileOpsApp).
 * Tab: Meja · Sample · Desain · Produk · Lainnya. Fitur tanpa layar HP khusus dibuka "tampilan penuh" + tombol
 * kembali ke aplikasi HP.
 *
 * Fase 3 · P7 (L-09) — kerangka bersama `MobileShell` v2 (dulu app bar/tab bar sendiri, judul "· MD"): app bar,
 * lonceng, tab bar & tab "Lainnya" identik dengan aplikasi HP lain; bagian akun = `MobileAccountMenu` (SATU
 * "Tampilan desktop" — D-26; baris desktop kedua MD dicabut). Testid lama `m-md-tab-*`, `m-md-notif-btn`,
 * `m-md-tabbar`, `m-md-view-*` dipertahankan lewat `ids`.
 * D-28 HP — "Status Stok" kini `MobileStockAtp` (Stok Barang, definisi "Tersedia" K-04), bukan `/inventory/balances`.
 */
import { useState } from "react";
import { ChevronRight, FileStack, ShoppingBag, Tags, BadgeCheck, Boxes } from "lucide-react";
import { can } from "../../../config/roles";
import { susunTab } from "../../mobile/mobileTabs";
import { useSubhalaman } from "./subpageBack";
import MobileShell from "../../mobile/MobileShell";
import MobileAccountMenu from "../../mobile/MobileAccountMenu";
import { notifLink, bukaDokumenNotif } from "../../mobile/notifText";
import { MobileDesignRequests, MobileMdDesk, MobileMdProducts, MobilePoWatch, MobilePurchaseRequisitions, MobileRndSamples, mdRowTarget } from "./MobileMdViews";
import { MobilePricelist } from "./MobileSalesNative";
import { MobilePriceStatus } from "./MobileExtraViews";
import MobileStockAtp from "./MobileStockAtp";

const SUBS = [
  { id: "pr", label: "Permintaan pembelian", desc: "Ajukan bahan untuk sample dan produksi", icon: FileStack },
  { id: "po", label: "Pantau PO bahan", desc: "PO dari permintaan Anda", icon: ShoppingBag },
  { id: "pricelist", label: "Daftar Harga", desc: "Harga efektif per pelanggan", icon: Tags },
  { id: "price-status", label: "Pengajuan Harga Khusus", desc: "Status harga khusus yang diajukan", icon: BadgeCheck },
  // D-28 — satu layar stok HP (sama dengan Sales): judul mengikuti menu utama "Stok Barang".
  { id: "stock", label: "Stok Barang", desc: "Siap janji, akan datang, peluang antar-PT per gudang", icon: Boxes },
];
// Layar komputer yang sudah punya layar HP di aplikasi ini (tab atau SUBS) → tidak diulang di menu lengkap.
const HP_EQUIV = new Set(["md-desk", "design-requests", "purchase-requisitions", "cs-price-list", "price-approvals", "stock-atp"]);
const SUB_TITLE = Object.fromEntries(SUBS.map((s) => [s.id, s.label]));

function Row({ icon: Icon, label, desc, onClick, testId }) {
  return (
    <button type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={onClick} data-testid={testId}>
      <Icon size={20} className="shrink-0 text-kn-action" aria-hidden="true" />
      <span className="min-w-0 flex-1"><span className="block kn-hp-info">{label}</span>{desc && <span className="block kn-hp-support">{desc}</span>}</span>
      <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
    </button>
  );
}

function MdMore({ user, selectedEntity, sub, setSub, subParam, onOpenFull, onLogout, onForceDesktop }) {
  useSubhalaman(SUB_TITLE[sub] || "", () => setSub(null), !!sub);   // judul & panah kembali di kepala layar HP
  if (sub) {
    return (
      <div className="space-y-2" data-testid={`m-md-sub-${sub}`}>
        {sub === "pr" && <MobilePurchaseRequisitions focusId={subParam?.id} selectedEntity={selectedEntity} user={user} />}
        {sub === "po" && <MobilePoWatch selectedEntity={selectedEntity} user={user} />}
        {sub === "pricelist" && <MobilePricelist selectedEntity={selectedEntity} />}
        {sub === "price-status" && <MobilePriceStatus />}
        {sub === "stock" && <MobileStockAtp user={user} selectedEntity={selectedEntity} />}
      </div>
    );
  }
  return (
    <div data-testid="m-md-more">
      <MobileAccountMenu user={user} onOpenFull={onOpenFull} onForceDesktop={onForceDesktop} onLogout={onLogout}
        kecuali={(v) => HP_EQUIV.has(v)} testPrefix="m-md-full-"
        menuHp={SUBS.map((s) => ({ id: s.id, label: s.label, onOpen: () => setSub(s.id) }))}>
        <div className="m-card px-4" data-testid="m-md-menu">
          {SUBS.map((s) => <Row key={s.id} icon={s.icon} label={s.label} desc={s.desc} onClick={() => setSub(s.id)} testId={`m-md-menu-${s.id}`} />)}
        </div>
      </MobileAccountMenu>
    </div>
  );
}

const NOTIF_TAB = { "design-requests": "design", "rnd-samples": "sample", "rnd-hub": "sample", "md-products": "products", "products-pricing": "products", "md-desk": "desk" };
const MD_IDS = { tab: "m-md-tab-", tabbar: "m-md-tabbar", view: "m-md-view-", notif: "m-md-notif-btn", count: "m-md-notif-count" };

export default function MobileMdApp(props) {
  const { user, selectedEntity, onOpenFull, onLogout, onForceDesktop } = props;
  const [tab, setTab] = useState(props.initialTab || "desk");
  const [focus, setFocus] = useState({});
  const [sub, setSub] = useState(null);
  const [subParam, setSubParam] = useState(null);
  const canEditProduct = (user?.permissions?.product || []).includes("update");

  const go = (t) => {
    if (t.full) return onOpenFull?.(t.full.nav_id, t.full.view);
    if (t.sub) { setSub(t.sub); setSubParam({ id: t.id }); setTab("more"); return undefined; }
    setFocus({ [t.tab]: t.id }); setTab(t.tab);
    return undefined;
  };
  const openNotif = (n) => {
    const link = notifLink(n);
    if (!link) return false;
    if (link === "purchase-requisitions") go({ sub: "pr", id: n.action_id });
    else if (NOTIF_TAB[link]) go({ tab: NOTIF_TAB[link], id: n.action_id || null });
    else if (!bukaDokumenNotif(n, { role: user?.role, onOpenDocument: props.onOpenDocument })) onOpenFull?.(link, link);
    return true;
  };
  const tabs = susunTab(user, {
    desk: { render: () => <MobileMdDesk selectedEntity={selectedEntity} currentUser={user} onOpenRow={(r, q) => go(mdRowTarget(r, q))} /> },
    sample: { render: () => <MobileRndSamples focusId={focus.sample} selectedEntity={selectedEntity} /> },
    design: { render: () => <MobileDesignRequests focusId={focus.design} selectedEntity={selectedEntity} /> },
    products: { render: () => <MobileMdProducts canEdit={canEditProduct} bolehSorot={can(user?.permissions, "etalase", "update")} permissions={user?.permissions} /> },
  });
  const moreTab = { render: () => (
    <MdMore user={user} selectedEntity={selectedEntity} sub={sub} setSub={(s) => { setSubParam(null); setSub(s); }}
      subParam={subParam} onOpenFull={onOpenFull} onLogout={onLogout} onForceDesktop={onForceDesktop} />) };

  return (
    <MobileShell {...props} tabs={tabs} moreTab={moreTab} tab={tab} testId="mobile-md-app" ids={MD_IDS}
      onTabChange={(id) => { setFocus({}); if (id === "more") setSub(null); setTab(id); }} onOpenNotif={openNotif} />
  );
}
