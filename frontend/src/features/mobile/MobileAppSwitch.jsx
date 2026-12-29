/**
 * MobileAppSwitch — pemilih aplikasi HP per peran (dulu blok percabangan di `App.js`).
 *
 * Fase 3 · P1 — DIEKSTRAK apa adanya dari App.js (batas 500 baris) supaya paket P7 (satu kerangka
 * aplikasi HP, L-09) mengubah berkas di wilayahnya sendiri (`features/mobile/**`) alih-alih App.js.
 * Dirender App.js hanya bila `wantMobile && !responsiveWorkspace`:
 *  · MD / Merchandiser → MobileMdApp (Meja MD, desain, sample, produk, PR);
 *  · bukan peran sales → gudang (warehouse, warehouse_admin) MobileWarehouseApp, sopir MobileDriverApp (FIX-1 UI-23:
 *    Pengiriman saja — dulu aplikasi gudang yang semua tabnya "Permission ditolak: wms.view"), selain itu MobileOpsApp;
 *  · pemeriksa mutu (QC, MD Quality) → MobileQualityApp;
 *  · sales & Admin Sales (mewarisi wilayah sales) → MobileSalesApp.
 *
 * Fase 3 · P7 (L-09) — keempat aplikasi memakai `MobileShell` v2, jadi SEMUA menerima set props kerangka yang sama:
 * lonceng (notifikasi, tandai dibaca, muat ulang), pengalih PT (`onSelectEntity`), "Tampilan desktop", Keluar, dan
 * tampilan penuh (`onOpenFull(navId, view, { preset, tab })`). Dulu Ops/Gudang tidak menerima notifikasi & PT.
 * Semua aplikasi dibungkus `EntityScopeProvider` + `AppNavProvider` supaya komponen desktop yang dipakai ulang di HP
 * (form pelanggan, Permintaan Internal, kartu tautan) memakai PT header & membuka layar tujuan sebagai tampilan penuh.
 */
import { useMemo } from "react";
import MobileSalesApp from "../sales/mobile/MobileSalesApp";
import MobileMdApp from "../sales/mobile/MobileMdApp";
import MobileWarehouseApp from "./MobileWarehouseApp";
import MobileDriverApp from "./MobileDriverApp";
import MobileOpsApp from "./MobileOpsApp";
import MobileQualityApp from "./MobileQualityApp";
import { showsLocationScope } from "../../components/LocationScopeBar";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { AppNavProvider } from "../../context/AppNavContext";
import { DocPreviewHost } from "../documents/preview/DocPreviewModal";
import { mobileAppKind } from "./mobileLayout";

export default function MobileAppSwitch({
  user, token, entities, lingkupGudang = false, selectedEntity, onSelectEntity, locationChoice = "", onLocationChange,
  notifications, unreadCount, notifProps, onMarkAllRead, onMarkRead, onPollNotifications,
  onOpenFull, onOpenDocument, onNavigateTo, onLogout, onForceDesktop, onNavigate, wantsTanya, initialTab, onTabHp,
  // MobileSalesApp
  actions, settings, data, loading, cart, setCart, selectedCustomer, setSelectedCustomer,
  selectedAddress, setSelectedAddress, notice, paymentTerms,
}) {
  // Props kerangka HP — identik untuk semua aplikasi.
  const shell = {
    user, entities, lingkupGudang, selectedEntity, onSelectEntity,
    notifications, unreadCount, notifProps, onMarkAllRead, onMarkRead, onPollNotifications,
    onOpenFull, onOpenDocument, onLogout, onForceDesktop,
    initialTab, onTabHp,   // tab yang dibuka lagi saat kembali dari layar bersama & pencatat tab yang sedang tampil
    locationChoice, onLocationChange,   // FIX-1 (K-B1-01) — bilah cakupan lokasi di app bar HP
  };
  const lokasiHp = useMemo(() => (onLocationChange && showsLocationScope(user) ? { nilai: locationChoice, pilih: onLocationChange } : null), [user, locationChoice, onLocationChange]);
  const wrap = (app) => (
    <EntityScopeProvider selectedEntity={selectedEntity} entities={entities} canSwitch lingkupGudang={lingkupGudang} pickEntity={onSelectEntity} lokasiHp={lokasiHp}>
      <AppNavProvider role={user?.role} onNavigateTo={onNavigateTo} onOpenDocument={onOpenDocument}>
        {app}
        {/* G5-C — nomor dokumen di dalam aplikasi HP (rincian pelanggan) membuka ringkasannya; dulu tidak ada yang menggambarnya. */}
        <DocPreviewHost currentUser={user} />
      </AppNavProvider>
    </EntityScopeProvider>
  );
  // PR-T7 (#24) — aplikasi dipilih dari halaman awal peran (`mobileLayout.js`), bukan id peran: Admin Sales mewarisi
  // wilayah kerja sales → aplikasi HP sales + Meja Admin Sales; MD → aplikasi MD; sopir → pengemudi; gudang → gudang.
  const kind = mobileAppKind(user.role);
  if (kind === "md") return wrap(<MobileMdApp {...shell} />);
  if (kind !== "sales") {
    if (kind === "driver") return wrap(<MobileDriverApp {...shell} onNavigate={onNavigate} />);
    const MobileApp = { warehouse: MobileWarehouseApp, qc: MobileQualityApp }[kind] || MobileOpsApp;
    return wrap(<MobileApp {...shell} onNavigate={onNavigate}
      initialTab={wantsTanya && MobileApp === MobileOpsApp ? "tanya" : initialTab} />);
  }
  return wrap(
    <MobileSalesApp
      {...shell}
      initialSub={wantsTanya ? "tanya" : null}
      onRefresh={actions.loadAll}
      token={token}
      allowRollPick={settings?.allocation?.roll_pick_sales !== false}
      data={data}
      loading={loading}
      cart={cart}
      setCart={setCart}
      onInspect={actions.inspectProduct}
      onAdd={actions.addToCart}
      selectedCustomer={selectedCustomer}
      setSelectedCustomer={setSelectedCustomer}
      selectedAddress={selectedAddress}
      setSelectedAddress={setSelectedAddress}
      onSubmitOrder={actions.submitOrder}
      onCreateCustomer={actions.createCustomer}
      settings={settings}
      notice={notice}
      paymentTerms={paymentTerms}
    />,
  );
}
