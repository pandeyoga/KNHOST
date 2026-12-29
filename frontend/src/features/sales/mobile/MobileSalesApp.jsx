import { useEffect, useState } from "react";
import MobileSalesAdminDesk from "./MobileSalesAdminDesk";
import MobileSalesHome from "./MobileSalesHome";
import MobileCatalog from "./MobileCatalog";
import MobileCart from "./MobileCart";
import MobileOrders from "./MobileOrders";
import MobileMore from "./MobileMore";
import { can } from "../../../config/roles";
import MobileShell from "../../mobile/MobileShell";
import { notifLink, bukaDokumenNotif } from "../../mobile/notifText";
import { isSalesAdminLayout } from "../../mobile/mobileLayout";
import { susunTab } from "../../mobile/mobileTabs";
import PosStartGate, { loadPosCtx, savePosCtx } from "../../pos/PosStartGate";
import CreateCustomerModal from "../../pos/CreateCustomerModal";
import { useKotaJual } from "../../../components/KotaSelect";
import { alamatUtama } from "../../../utils/alamatPelanggan";

/**
 * Aplikasi HP Sales & Admin Sales. Fase 3 · P7 (L-09) — memakai kerangka bersama `MobileShell` v2 (app bar, lonceng
 * `NotifSheet`, tab bar + lencana keranjang, tab "Lainnya", sinkron push & muat ulang lonceng di SATU tempat).
 * Dulu menggambar app bar/tab bar sendiri dan memanggil `syncPushSubscription` sendiri.
 */

// Admin Sales mewarisi menu sales (ROLE_NAV) — beda satu: beranda = Meja Admin Sales.
// link notifikasi (id view desktop) → layar HP.
const NOTIF_SUB = { "internal-requests": "internal", "special-orders": "special", "price-approvals": "price-status", "sales-returns": "returns",
  returns: "returns", amendments: "amendments", "customers-crm": "crm", crm: "crm", "sample-orders": "sample-orders", leads: "leads", "crm-leads": "leads", "sales-dashboard": "order-dashboard", "hr-visits": "visits" };
const NOTIF_ORDERS = ["orders", "pending-so", "sales-orders", "sales"];

export default function MobileSalesApp(props) {
  const {
    user, token, onLogout, data, loading, cart, setCart,
    onAdd, selectedCustomer, setSelectedCustomer,
    selectedAddress, setSelectedAddress, onSubmitOrder, paymentTerms,
    selectedEntity, entities, onForceDesktop, allowRollPick = true, initialSub = null, onOpenFull, onRefresh,
    settings, onCreateCustomer, notice = "",
  } = props;
  const isAdmin = isSalesAdminLayout(user?.role);   // PR-T7 — tata letak meja Admin Sales dari halaman awal peran, bukan id peran
  const [orderFocus, setOrderFocus] = useState(null);
  const [subParam, setSubParam] = useState(null);

  // Pintasan PWA (?m=orders|catalog|cart|more) & klik notifikasi push (?notif=…) — tetap berlaku di kerangka v2.
  const urlParams = new URLSearchParams(window.location.search);
  const urlTab = ["orders", "catalog", "cart", "more"].includes(urlParams.get("m")) ? urlParams.get("m") : null;
  const [tab, setTab] = useState(initialSub ? "more" : props.initialTab || urlTab || "home");
  const [moreSub, setMoreSub] = useState(initialSub);
  const [cariAwal, setCariAwal] = useState("");
  const openOrder = (id) => { setOrderFocus(id); setTab("orders"); };
  const openSubWith = (s, param) => { setSubParam(param || null); setMoreSub(s); setTab("more"); };
  // UAT 24 Okt (P8) — konteks jualan (kota + pelanggan) bersama dengan POS desktop (sessionStorage).
  const [awalKota] = useState(loadPosCtx);
  const { city, setCity, cityName } = useKotaJual(awalKota);   // G1-D — "Lokasi" = kota
  const [gateForce, setGateForce] = useState(false);
  const [newCustOpen, setNewCustOpen] = useState(false);

  // Lonceng (kerangka v2): tautan notifikasi → layar HP bila ada, selain itu tampilan penuh. false = lembar tetap.
  const openNotif = (n) => {
    const link = notifLink(n);
    if (n.doc?.ref_type === "sales_order" && n.doc.ref_id) { openOrder(n.doc.ref_id); return true; }
    if (!link) return bukaDokumenNotif(n, { role: user?.role, onOpenDocument: props.onOpenDocument });
    if (n.type === "turn" && isAdmin) { setTab("home"); return true; }
    if (NOTIF_ORDERS.includes(link)) { if (String(n.action_id || "").startsWith("so_")) openOrder(n.action_id); else setTab("orders"); return true; }
    if (NOTIF_SUB[link]) { openSubWith(NOTIF_SUB[link], n.action_id ? { id: n.action_id } : null); return true; }
    if (bukaDokumenNotif(n, { role: user?.role, onOpenDocument: props.onOpenDocument })) return true;
    onOpenFull?.(link, link);
    return true;
  };
  const openSub = (s) => { setSubParam(null); setMoreSub(s); setTab("more"); };
  useEffect(() => { if (initialSub) openSub(initialSub); }, [initialSub]);   // eslint-disable-line react-hooks/exhaustive-deps

  const cartCount = (cart || []).length;   // L01 — jumlah BARIS, bukan qty
  // P1-E (S-15) — "Buat sample" membawa jenisnya ke katalog; berakhir saat dibatalkan, pesanan jadi, atau katalog dibuka biasa.
  const [sampel, setSampel] = useState(false);
  const goCatalog = () => { setSampel(false); setTab("catalog"); };
  const goSampel = () => { setSampel(true); setTab("catalog"); };
  const gated = gateForce || !city || !selectedCustomer;

  const home = isAdmin
    ? { render: () => (
      <MobileSalesAdminDesk selectedEntity={selectedEntity} currentUser={user} onOpenOrder={openOrder} onBuatPesanan={goCatalog}
        onOpenSub={(s, id) => openSubWith(s, { id })} onOpenFull={onOpenFull} />) }
    : { render: () => (
      <MobileSalesHome token={token} user={user} onNewOrder={goCatalog} onOpenTab={setTab} onAskKn={() => openSub("tanya")}
        onOpenSub={openSub} onOpenSubWith={openSubWith} onOpenFull={onOpenFull} onOpenDocument={props.onOpenDocument} onOpenOrder={openOrder} selectedEntity={selectedEntity} />) };
  const catalog = { flush: true, render: () => (gated ? (
    <div className="p-3">
      {/* UAT 24 Okt (P8) — "Mulai jualan": lokasi + pelanggan dulu, baru katalog. */}
      <PosStartGate user={user} customers={data?.customers || []} initialCity={city} entityId={selectedEntity}
        initialCustomerId={selectedCustomer?.id || loadPosCtx().customer_id || ""} testPrefix="m-pos-gate"
        onCreateCustomer={onCreateCustomer ? () => setNewCustOpen(true) : null}
        onStart={({ city: kota, customer }) => {
          setCity(kota); setSelectedCustomer?.(customer); setSelectedAddress?.(alamatUtama(customer)?.id || "");
          savePosCtx({ city: kota, customer_id: customer.id }); setGateForce(false);
        }} />
      {/* D-05 — form pelanggan LENGKAP (CustomerFormModal lewat CreateCustomerModal), layar penuh di HP. */}
      <CreateCustomerModal open={newCustOpen} onClose={() => setNewCustOpen(false)} user={user} selectedEntity={selectedEntity}
        onCreateCustomer={async (c) => { await onCreateCustomer(c); setNewCustOpen(false); }} />
    </div>
  ) : (
    <MobileCatalog key={cariAwal} cariAwal={cariAwal} sampel={sampel} onAkhiriSampel={() => setSampel(false)} data={data} loading={loading} onAdd={onAdd}
      entityId={selectedEntity} cart={cart} onOpenCart={() => setTab("cart")}
      allowRollPick={allowRollPick}
      selectedCustomer={selectedCustomer} city={city} cityName={cityName} onChangeContext={() => setGateForce(true)}
      onShareCatalog={() => openSubWith("ekatalog", { customer: selectedCustomer })}
      onSelectCustomer={(c) => { setSelectedCustomer?.(c); setSelectedAddress?.(alamatUtama(c)?.id || ""); savePosCtx({ city, customer_id: c?.id || "" }); }} />
  )) };
  const tabs = susunTab(user, {
    home,
    catalog,
    cart: { badge: cartCount, badgeTestId: "mobile-tab-cart-count", render: () => (
      <MobileCart cart={cart} setCart={setCart} data={data}
        selectedCustomer={selectedCustomer} setSelectedCustomer={setSelectedCustomer}
        selectedAddress={selectedAddress} setSelectedAddress={setSelectedAddress}
        paymentTerms={paymentTerms} onSubmitOrder={(extra = {}) => onSubmitOrder({ ...extra, fulfillment_city: city })} city={city} onAdd={onAdd} user={user} onRefresh={onRefresh}
        settings={settings} onCreateCustomer={onCreateCustomer}
        entityId={selectedEntity} onBrowse={() => setTab("catalog")}
        onDone={(jadiSampel) => { setSampel(false); if (jadiSampel) openSub("sample-orders"); else setTab("orders"); }} />) },   // S-16 — sample punya daftarnya sendiri
    orders: { render: () => (
      <MobileOrders orders={data?.orders || []} loading={loading} onBrowse={goCatalog} onRefresh={onRefresh}
        role={user?.role} user={user} focusId={orderFocus} onReturn={(o) => openSubWith("returns", { order: o })} onDashboard={() => openSub("order-dashboard")} />) },
  });
  // Tab terakhir baku "Lainnya" = menu HP Sales + MobileAccountMenu (profil, PT, push, satu "Tampilan desktop", Keluar).
  const moreTab = { render: () => (
    <MobileMore onOpenOrder={openOrder} user={user} selectedEntity={selectedEntity} entities={entities} orders={data?.orders || []} onRefresh={onRefresh}
      onLogout={onLogout} onForceDesktop={onForceDesktop} sub={moreSub} setSub={(s) => { setSubParam(null); setMoreSub(s); }} onOpenFull={onOpenFull}
      subParam={subParam} onCatalog={goCatalog} onSampel={goSampel}
      onPesanBarang={can(user?.permissions || {}, "order", "create") ? (barang) => { setCariAwal(barang?.product_name || barang?.sku || ""); setTab("catalog"); } : undefined}
      onStartOrder={(c, barang) => {   // G5-C (S15) — "Pesan lagi" membawa barangnya ke pencarian katalog
        setSelectedCustomer?.(c); setSelectedAddress?.(alamatUtama(c)?.id || "");
        setCariAwal(barang?.product_name || barang?.sku || ""); setTab("catalog");
      }} />) };
  const topSlot = notice && !/^(Sistem siap|Login berhasil)/.test(notice)
    ? <div data-testid="mobile-sales-notice" className="notice-bar info mb-2">{notice}</div> : null;

  return (
    <MobileShell {...props} tabs={tabs} moreTab={moreTab} tab={tab} testId="mobile-sales-app" topSlot={topSlot}
      onTabChange={(id) => { if (id !== "orders") setOrderFocus(null); setCariAwal(""); setTab(id); }}
      onOpenNotif={openNotif} initialNotifOpen={!!urlParams.get("notif")} />
  );
}
