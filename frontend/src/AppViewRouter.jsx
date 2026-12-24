// AppViewRouter — memetakan activeView → komponen view (dipisah dari App.js agar
// file App.js di bawah batas guardrail). Menerima `actions` (SSOT business logic
// dari useAppActions) + state/handler dari App.js.
//
// P3 — CODE SPLITTING: setiap view feature dimuat via React.lazy() sehingga bundle
// utama tidak lagi memuat SELURUH view sekaligus (dulu main.js ~3.0 MB). Hanya chunk
// view aktif yang di-fetch saat dibutuhkan. Semua render dibungkus <Suspense> tunggal.
import { Suspense, useEffect, useState } from "react";
import { can } from "./config/roles";   // INV-ROLE-01 — wewenang dari izin, bukan literal peran
import { Loader2 } from "lucide-react";
import HubTabs from "./components/HubTabs";
import PengaturanCari from "./features/settings/cari/PengaturanCari";
import BackToOriginBar from "./components/BackToOriginBar";   // PK-44 (IA-11) — "← Kembali ke …"
import ComingSoon from "./features/ComingSoon";
import { defaultNavIdForRole, defaultViewForRole } from "./config/navigationConfig";
// Fase 3 · P1 — preset layar (alias/tautan) & jalur navigasi bersama untuk LinkCard/tombol tautan.
import { ViewPresetProvider } from "./context/ViewPresetContext";
import { AppNavProvider } from "./context/AppNavContext";
import { loadPosCtx, savePosCtx } from "./features/pos/PosStartGate";
import { alamatUtama } from "./utils/alamatPelanggan";
// MN-T3 — kartu pelanggan & kartu pemasok dibuka dari baris mana pun (`useAppNav().openCustomerCard/openSupplierCard`).
import { PartyCardHost } from "./features/finance/cards/partyCards";
import { DocPreviewHost } from "./features/documents/preview/DocPreviewModal";
import { configDeepLinkTarget } from "./hooks/useDeepLinks";

// ── Lazy views (dipisah per chunk) — daftar di ./appViewImports.js (fase 3 · P1, batas 500 baris) ──
import { SalesPortal, PriceApprovals, OrdersView, CrmView, CustomerMovementView, OperationsView, QcHubView, InspectionsView,
  AdminView, IntegrationsAuditView, CostingView, ARAgingView, BankAccountsView,
  BankReconciliationView, FinanceCasesView, FixedAssetsView, ProductionView, SchedulerView, ChartOfAccounts,
  GeneralLedger, GroupConsolidationView, FinancialStatementsView, ClosingView, PeriodUnlockView,
  PostingFailuresView, BiFinanceView, FinanceTowerView, ProfitabilityView, CashFlowForecastView, BudgetView,
  TaxCenterView, ManagerDashboard, SalesHome, AdminHome, ManagerHome, ReturnDeskSummaryCard,
  PurchaseOrderManagement, BlanketPOView, PoBoardView, InventoryStatusBoard, StockBucketsView, LotsView,
  InterCompanyTransfers, EscalationManagement, TaxInvoices, TaxOutputRecon, SalesReturns, ReturnManifestsTab, ReturnClaimsTab, ReturnPoliciesView, SpecialOrders,
  SamplePriceMaster, PricelistView, CustomerPricelistView, CatalogWorkspace, ColorLibraryView,
  DomainRegistryView, UomConversionView, ApprovalInbox, MyApprovalsView, SalesAdminDesk, FinanceDesk,
  AmendmentCenterView, ApprovalRulesSettings, EntityMastersView, MakloonClaimRecapView, MakloonWipView, BarangBsView, MakloonYieldRulesView, MakloonEstimateView, DasborPenjualan, PenjualanSayaView, EtalaseView, EkatalogView, TodoView, ClientDatasetImportView,
  GradeMasterView, EntitiesAccessView, WarehouseMasterView, SettingsHub, SuppliersView, MakloonsView,
  ProcessRecipesView, MakloonOrdersView, MakloonClaimsView, ContractsView, InternalPricesView,
  AmendmentReasonsPanel, IncentiveSetupView, IncentiveRulesView, IncentiveSchemeView, CapaianView, IncentiveSheetsView, BankRulesSettingsView, SupplierItemsView, PurchaseApprovalView,
  CashManagementView, PurchaseReturns, VendorBillsView, GrIrView, APBySupplierView, ExpenseVendorsView, RecurringTemplatesView, ContraBonsView, IntercoView, InternalRequestsView,
  KeepPendingPanel, RepairOrdersView, DesignRequestsView, LogisticsView, LandedCostView, InputTaxView, RFQView,
  PurchaseRequisitions, ReorderSuggestions, EmployeesView, OrgUnitsView, EmployeeSelfService, AttendanceView,
  AttendanceSetupView, LiveTrackingView, VisitsView, PayrollRunsView, PayrollRemittancesView, PayComponentsView, PayInputsView, HolidaysView, LeaveView, OvertimeView,
  KpiView, DesignGalleryView, HrAnalyticsView, StockAnalyticsView, ExportCenterView, LocationPutawayView,
  GoodsReceiptsView, OutboundView, CuttingOpsView, ReceivingOcrSettings, RfidTagsView,
  RfidGateMonitorView, RfidLocationsView, ExpenseCategoriesView,
  GLAccountMappingView, VehicleLogsView, RoleDesk, TanyaKnView,
  SampleAdminDesk, SampleOrdersView, DocumentCenter, DocTraceView, PaymentPlansView, RndSpecsView,
  RndSamplesView, SampleTypeGalleryView, RndDesignsView, RndReportsView, DesignerKpiView, ContentCalendar,
  MktCampaigns, MarketingAnalytics, SocialAccounts, DivisionsView,
  SettingsGroupView, SettingsLinkCards, DevicesView, PriceCorrectionsView, DocTemplatesView, DualControlView, DocNumberingView,
  CollectionWorklist, CustomerCreditView, PettyCashView,
  CashHoldingsView, CreditDeskView, FundTransfersView, AkunPerRekeningView,
  CashCountsView, UangMukaPemasokView,
} from "./appViewImports";

// KP-T9 — bagian layar Penjadwal & Notifikasi per tab hub (konstanta: `only` dibandingkan per render).
const SCHEDULER_JOBS = ["jobs", "runs"];
const SCHEDULER_WA = ["wa"];

// PS-20 — peta view tujuan → hub induknya, untuk tombol "Buka" di Persetujuan Saya.
const APPROVAL_HUB_OF = {
  "rnd-specs": "rnd-hub",
  "rnd-samples": "rnd-hub",
  "rnd-revalidation": "rnd-hub",
  "purchase-requisitions": "sourcing",
};

/** Fallback saat chunk view sedang di-fetch (code-splitting). */
function ViewLoader() {
  return (
    <div data-testid="view-loader" className="flex flex-col items-center justify-center py-24 text-[#8E8E93]">
      <Loader2 className="animate-spin mb-2" size={22} />
      <p className="text-[12px]">Memuat modul…</p>
    </div>
  );
}

export default function AppViewRouter(props) {
  const {
    hubInfo, activeView, onNavSelect, onNavigateTo, viewPreset, isComingSoon, pageMeta,
    user, token, selectedEntity, entities,
    data, loading, users, uoms, templates, permissions, previewHtml,
    movements, tasks, wmsInitialTab,
    selectedProduct, breakdown, cart, setCart,
    selectedCustomer, setSelectedCustomer, selectedAddress, setSelectedAddress,
    search, setSearch, settings, paymentTerms,
    focusDoc, setFocusDoc, openDocument, setActiveDetail, actions, backTo, onBack,
    configFocus, onConfigFocusConsumed,
    traceAnchor, onTraceAnchorConsumed,
    rndFocus, onRndFocusConsumed,
    caseFocus, onCaseFocusConsumed,
    logisticsFocus, onLogisticsFocusConsumed,
  } = props;
  const [catalogFocus, setCatalogFocus] = useState(null);
  useEffect(() => {
    const handler = e => { setCatalogFocus({ ...e.detail, nonce: Date.now() }); onNavSelect('products-pricing', 'md-products'); };
    window.addEventListener('kn-open-catalog', handler);
    return () => window.removeEventListener('kn-open-catalog', handler);
  }, [onNavSelect]);
  useEffect(() => {
    const handler = () => actions.loadAll();
    window.addEventListener('kn-catalog-changed', handler);
    return () => window.removeEventListener('kn-catalog-changed', handler);
  }, [actions]);

  const {
    inspectProduct, addToCart, createCustomer, submitOrder, mutateOrder,
    releaseReservation, markDelivered, generateDocument, generateLabel,
    approvePurchaseOrder, adminCreate, adminPatch, adminDelete, importMaster, exportMaster,
    seedDemo, previewTemplate,
    createInboundTask, createOutboundTasks, scanTask, advanceTask,
  } = actions;

  // Master-data CRUD props (AdminView dipakai ulang di beberapa domain hub via `only`).
  const adminProps = {
    data, loading, users, uoms, templates, entities, previewHtml,
    onAdminCreate: adminCreate, onAdminPatch: adminPatch, onAdminDelete: adminDelete,
    onImportMaster: importMaster, onExportMaster: exportMaster,
    onPreviewTemplate: previewTemplate,
    onShowDetail: setActiveDetail,
    // FASE F — kolom Tahap Produk butuh identitas aktor (wewenang rilis) + muat ulang.
    currentUser: user, onReload: actions.loadAll,
  };
  // Fase 3 · P2 — fokus deep link `openConfig` (kunci/kelompok) HANYA untuk layar tujuannya (useDeepLinks memilih
  // layar domain / Komisi & Insentif / Semua pengaturan); layar Pengaturan lain yang masih terpasang tidak boleh
  // menyerap fokus itu lebih dulu.
  const cfgTarget = configFocus ? configDeepLinkTarget(configFocus, user?.role).view : "";
  const cfgFocus = cfgTarget === activeView ? {
    focusKey: configFocus?.key || "", focusGroup: configFocus?.group || "", focusNonce: configFocus?.nonce || 0,
    onFocusConsumed: onConfigFocusConsumed,
  } : {};
  const docTplProps = { currentUser: user, selectedEntity, entities, orders: data.orders || [] };
  // PK-44 (IA-04) — pembaca fokus dokumen layar tujuan peta `doc_refs_service` (hooks/useFocusDoc).
  const focusDocProps = { focusDoc, onClearFocus: () => setFocusDoc(null) };

  // G5-C (S15) — "Pesan lagi" di rincian pelanggan: Kasir untuk toko itu, barangnya sudah dicari; jumlahnya tetap diisi sales.
  const pesanLagi = (pelanggan, barang) => {
    setSelectedCustomer(pelanggan);
    setSelectedAddress(alamatUtama(pelanggan)?.id || "");
    savePosCtx({ ...loadPosCtx(), customer_id: pelanggan.id });
    setSearch(barang?.product_name || barang?.sku || "");   // nama dulu: kode barang bisa tersamar untuk sales
    onNavigateTo("sales");
  };

  return (
    <AppNavProvider role={user?.role} onNavigateTo={onNavigateTo} onOpenDocument={openDocument} origin={backTo} onGoBack={onBack} onPesanLagi={pesanLagi}>
    <ViewPresetProvider preset={viewPreset}>
    <div>
      {hubInfo && (
        <HubTabs
          hubId={hubInfo.hubId}
          tabs={hubInfo.tabs}
          activeView={hubInfo.activeTab || activeView}
          onSelect={(view, tab) => onNavSelect(hubInfo.hubId, view, tab)}
        />
      )}
      <BackToOriginBar origin={backTo} onBack={onBack} />
      {/* G7-L6 — kotak "Cari di semua pengaturan"; saat dipakai, layar di bawahnya disembunyikan. Harus mendahului layar. */}
      <PengaturanCari view={activeView} selectedEntity={selectedEntity} entities={entities} />
      <Suspense fallback={<ViewLoader />}>
      {/* Pengaturan & Master Data — hanya tab konfigurasi admin (master produk/kategori/uom/gudang telah pindah ke domain masing-masing). */}
      {activeView === "admin" && <IntegrationsAuditView currentUser={user} onSeedDemo={seedDemo} />}
      {/* IA 2026-10 — fitur yang dulu tab di "Master Data & Audit", kini di domainnya (komponen sama = fitur utuh). */}
      {activeView === "customers-master" && <AdminView {...adminProps} only={["customers"]} />}
      {/* KP-T9 — layar Badan Usaha & Akses dipecah menjadi lima tab hub (Pengaturan › Perusahaan (PT) dan Pengguna & Hak
          Akses): komponen sama, satu bagian per tab (`only`). `entities-access` = alias ke Profil PT; rute cadangannya
          tetap (bagian "entities"). `permission-matrix` kini tab nyata Peran & Hak Akses. */}
      {["entities-access", "settings-pt-profile"].includes(activeView) && (
        <EntitiesAccessView currentUser={user} selectedEntity={selectedEntity} only="entities" onNavigate={(view) => onNavSelect(view, view)} />
      )}
      {activeView === "settings-pt-readiness" && (
        <EntitiesAccessView currentUser={user} selectedEntity={selectedEntity} only="readiness" onNavigate={(view) => onNavSelect(view, view)} />
      )}
      {activeView === "settings-accounts" && (
        <EntitiesAccessView currentUser={user} selectedEntity={selectedEntity} only="accounts" onNavigate={(view) => onNavSelect(view, view)} />
      )}
      {activeView === "permission-matrix" && (
        <EntitiesAccessView currentUser={user} selectedEntity={selectedEntity} only="roles" onNavigate={(view) => onNavSelect(view, view)} />
      )}
      {activeView === "settings-role-check" && (
        <EntitiesAccessView currentUser={user} selectedEntity={selectedEntity} only="role-reality" onNavigate={(view) => onNavSelect(view, view)} />
      )}
      {/* Fase 3 · P2 (D-01) — Template Dokumen: tab "Kop & tata letak dasar" + "Desainer PDF" (khusus admin).
          `doc-templates-basic` = alias (viewAliases.js); rute cadangan tetap merender layar utama tab dasar. */}
      {activeView === "doc-templates-basic" && <DocTemplatesView {...docTplProps} initialTab="dasar" />}
      {activeView === "pdf-templates" && <DocTemplatesView {...docTplProps} />}
      {/* G7-L7 — alamat lama `documents` (Cetak PDF & Label) = Pusat Dokumen dengan jendela "Buat label produk" terbuka. */}
      {(activeView === "document-center" || activeView === "documents") && <DocumentCenter currentUser={user} selectedEntity={selectedEntity} entities={entities} products={data.products || []} bukaLabel={activeView === "documents"} />}
      {activeView === "doc-trace" && (
        <DocTraceView
          currentUser={user}
          selectedEntity={selectedEntity}
          anchor={traceAnchor}
          anchorNonce={traceAnchor?.nonce || 0}
          onOpenDocument={openDocument}
          onAnchorConsumed={onTraceAnchorConsumed}
        />
      )}
      {/* Master data relokasi ke domain relevan (role-coherent IA). */}
      {activeView === "md-products" && <CatalogWorkspace currentUser={user} selectedEntity={selectedEntity} focus={catalogFocus} legacyView={<AdminView {...adminProps} only={["products"]} />} />}
      {activeView === "md-categories" && <AdminView {...adminProps} only={["categories"]} />}
      {/* D-21 — satu layar Satuan & Konversi (tabel "Satuan & faktor" + aturan); `uom-conversions` = alias. */}
      {activeView === "md-uoms" && <UomConversionView user={user} products={data.products || []} />}
      {/* FASE E-4 (E4.1) — gudang punya aturan pemakaian per badan usaha (bersama /
          khusus), jadi ia pindah dari tab generik Master Data ke layarnya sendiri. */}
      {activeView === "md-warehouses" && (
        <WarehouseMasterView entities={entities} selectedEntity={selectedEntity} currentUser={user} />
      )}
      {activeView === "reports" && <ManagerDashboard token={token} selectedEntity={selectedEntity} metrics={data.metrics} />}
      {/* Fase 3 · P8 (D-11) — `costing` = alias ke Profitabilitas & Margin tab katalog; rute cadangan = panel yang sama. */}
      {activeView === "costing" && <CostingView selectedEntity={selectedEntity} />}
      {activeView === "ar-aging" && <ARAgingView selectedEntity={selectedEntity} currentUser={user} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {/* MN-T2 — `advance-report`/`store-credit` = alias ke `customer-credit`; rute cadangan id lama = layar yang sama. */}
      {activeView === "advance-report" && <CustomerCreditView currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} saringanAwal="uang_muka" />}
      {activeView === "payment-plans" && <PaymentPlansView currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "store-credit" && <CustomerCreditView currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} saringanAwal="saldo_kredit" />}
      {/* MN-T1 — Keuangan › Piutang: tab baru = layar lama tanpa perubahan (dulu sub-tab CRM). MN-T2 — Titipan & Saldo
          Kredit = satu tabel per pelanggan (CustomerCreditView). */}
      {activeView === "collection-worklist" && <CollectionWorklist currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "customer-credit" && <CustomerCreditView currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {/* CR-T5 — daftar kerja Kredit & Plafon (enam antrean); riwayat izin kredit & pengajuan profil ada di dalamnya. */}
      {activeView === "credit-overrides" && <CreditDeskView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "bank-accounts" && <BankAccountsView selectedEntity={selectedEntity} currentUser={user} />}
      {activeView === "bank-reconciliation" && <BankReconciliationView selectedEntity={selectedEntity} user={user} />}
      {activeView === "finance-cases" && <FinanceCasesView currentUser={user} selectedEntity={selectedEntity} entities={entities}
        focusCase={caseFocus || (focusDoc?.focus_type === "finance_case" && focusDoc.focus_id   // PK-44 — tautan dokumen → jalur kasus
          ? { caseId: focusDoc.focus_id, number: focusDoc.number || "", nonce: `doc:${focusDoc.nonce || focusDoc.focus_id}` } : null)}
        onFocusCaseConsumed={() => { onCaseFocusConsumed?.(); if (focusDoc?.focus_type === "finance_case") setFocusDoc(null); }} />}
      {activeView === "fixed-assets" && <FixedAssetsView selectedEntity={selectedEntity} entities={entities} {...focusDocProps} />}
      {activeView === "production" && <ProductionView selectedEntity={selectedEntity} entities={entities} currentUser={user} />}
      {/* KP-T9 — Penjadwal & Notifikasi dipecah: Pengingat Otomatis (job + riwayat) dan WhatsApp (pengaturan + Outbox),
          keduanya di Pengaturan › Dokumen & Notifikasi. WhatsApp kirim dokumen tetap di Pusat Dokumen (kartu tautan). */}
      {activeView === "scheduler" && <SchedulerView currentUser={user} only={SCHEDULER_JOBS} onNavigate={(target) => onNavSelect(target, target)} />}
      {activeView === "settings-whatsapp" && (
        <>
          <SchedulerView currentUser={user} only={SCHEDULER_WA} onNavigate={(target) => onNavSelect(target, target)} />
          <SettingsLinkCards view="settings-whatsapp" />
        </>
      )}
      {activeView === "chart-of-accounts" && <ChartOfAccounts entities={entities} currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "general-ledger" && <GeneralLedger selectedEntity={selectedEntity} entities={entities} focusDoc={focusDoc?.focus_type === "journal_entry" ? focusDoc : null} onClearFocus={() => setFocusDoc(null)} onOpenDocument={openDocument} />}
      {activeView === "financial-statements" && <FinancialStatementsView selectedEntity={selectedEntity} />}
      {activeView === "closing" && <ClosingView selectedEntity={selectedEntity} entities={entities} currentUser={user} />}
      {activeView === "posting-failures" && <PostingFailuresView />}
      {activeView === "period-unlock" && <PeriodUnlockView selectedEntity={selectedEntity} entities={entities} currentUser={user} />}
      {activeView === "bi-finance" && <BiFinanceView selectedEntity={selectedEntity} />}
      {activeView === "finance-tower" && <FinanceTowerView selectedEntity={selectedEntity} currentUser={user} />}
      {activeView === "profitability" && <ProfitabilityView selectedEntity={selectedEntity} />}
      {activeView === "cashflow-forecast" && <CashFlowForecastView selectedEntity={selectedEntity} />}
      {activeView === "budget" && <BudgetView selectedEntity={selectedEntity} currentUser={user} />}
      {activeView === "cs-pajak" && <TaxCenterView currentUser={user} selectedEntity={selectedEntity} />}
      {/* Kas & Aset — Digitalisasi Formulir Sukacita (PD / LPJ / Kendaraan). MN-T2 — Keuangan › Kas & Bank › Kas Kecil =
          SATU daftar bertahap; `cash-advances`/`settlements`/`reimburse-payables` = alias ke `petty-cash`, rute cadangan
          id lama = layar yang sama dengan chip tahap padanannya. */}
      {activeView === "cash-advances" && <PettyCashView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} bagianAwal="pengajuan" />}
      {activeView === "settlements" && <PettyCashView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} bagianAwal="pertanggungjawaban" />}
      {activeView === "reimburse-payables" && <PettyCashView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} bagianAwal="reimburse" />}
      {activeView === "petty-cash" && <PettyCashView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} />}
      {/* PM-T4 — Kas & Bank › Titipan Sales: setoran titipan tunai sales menunggu diterima + titipan belum disetor */}
      {activeView === "cash-holdings" && <CashHoldingsView currentUser={user} />}
      {activeView === "fund-transfers" && <FundTransfersView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "kas-per-rekening" && <AkunPerRekeningView currentUser={user} selectedEntity={selectedEntity} />}
      {/* Kas & Bank 4 (Tugas 4b) — alat pindah saldo uang muka pemasok per PT (tab tersembunyi, dibuka dari Kas Kecil). */}
      {activeView === "uang-muka-pemasok" && <UangMukaPemasokView currentUser={user} selectedEntity={selectedEntity} />}
      {/* Kas & Bank 3 (Tugas 4b) — Opname Kas (tab tersembunyi; menyorot Rekening & Saldo) */}
      {activeView === "cash-counts" && <CashCountsView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "expense-categories" && <ExpenseCategoriesView currentUser={user} selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "gl-account-mappings" && <GLAccountMappingView currentUser={user} />}
      {activeView === "vehicle-logs" && <VehicleLogsView currentUser={user} selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "consolidation" && <GroupConsolidationView entities={entities} />}
      {activeView === "sales-home" && <SalesHome token={token} user={user} onNavigate={(target) => onNavSelect(target, target)} onOpenDocument={openDocument} />}
      {/* Meja gelombang 1 (§5.1) — di Meja Keuangan & Meja Gudang kartu retur internal pindah ke tab Pantau mejanya. */}
      {["admin-home", "manager-home"].includes(activeView) && (
        <ReturnDeskSummaryCard className="mb-4" selectedEntity={selectedEntity} onNavigate={(target) => onNavSelect(target, target)} />
      )}
      {activeView === "admin-home" && <AdminHome token={token} entities={entities} selectedEntity={selectedEntity} onNavigate={(target) => onNavSelect(target, target)} />}
      {activeView === "manager-home" && <ManagerHome selectedEntity={selectedEntity} onNavigate={(target) => onNavSelect(target, target)} />}
      {activeView === "sales" && <SalesPortal data={data} loading={loading} selectedProduct={selectedProduct} breakdown={breakdown} onInspect={inspectProduct} onAdd={addToCart} cart={cart} setCart={setCart} selectedCustomer={selectedCustomer} setSelectedCustomer={setSelectedCustomer} selectedAddress={selectedAddress} setSelectedAddress={setSelectedAddress} onCreateCustomer={createCustomer} onSubmitOrder={submitOrder} search={search} setSearch={setSearch} onShowDetail={setActiveDetail} settings={settings} paymentTerms={paymentTerms} selectedEntity={selectedEntity} entities={entities} user={user} />}
      {activeView === "inventory-board" && <InventoryStatusBoard currentUser={user} selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "stock-buckets" && <StockBucketsView entities={entities} currentUser={user} />}
      {activeView === "makloon-wip" && <MakloonWipView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "stock-bs" && <BarangBsView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "makloon-estimate" && <MakloonEstimateView currentUser={user} selectedEntity={selectedEntity} />}
      {/* Fase C (D-10/D-26/D-27) — Lot kelas satu: silsilah, recall, label */}
      {activeView === "inventory-lots" && (
        <LotsView user={user} products={data.products || []}
          warehouses={data.warehouses || []} entityId={selectedEntity} />
      )}
      {activeView === "price-approvals" && <PriceApprovals currentUser={user} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {/* Fase 3 · P8 (D-16) — alias ke Operasi Gudang › Transfer saringan "Antar PT"; rute cadangan = daftar yang sama. */}
      {activeView === "interco-transfers" && <InterCompanyTransfers currentUser={user} />}
      {activeView === "orders" && <OrdersView orders={data.orders || []} loading={loading} user={user} onRefresh={actions.loadAll} onShowDetail={setActiveDetail} onSubmitForApproval={(id) => mutateOrder(`/sales-orders/${id}/submit-for-approval`, (order) => order.status === "approved" ? `${order.number} auto-approved (di bawah threshold).` : `${order.number} dikirim untuk approval (butuh ${order.required_approval_role || "approver"}).`)} onApprove={(id) => mutateOrder(`/sales-orders/${id}/approve`, (order) => `${order.number} approved.`)} onConfirm={(id) => mutateOrder(`/sales-orders/${id}/confirm`, (order) => `${order.number} confirmed.`)} onCancel={(id) => mutateOrder(`/sales-orders/${id}/cancel`, (order) => (order?.request && order?.message ? `${order.message}` : `${order.number} dibatalkan, stok unlock.`))} onGenerateDocument={generateDocument} onReleaseReservation={releaseReservation} onMarkDelivered={markDelivered} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} onOpenDocument={openDocument} />}
      {activeView === "tax-invoices" && <TaxInvoices currentUser={user} {...focusDocProps} />}
      {activeView === "tax-output-recon" && <TaxOutputRecon currentUser={user} />}
      {/* FASE E-8 — MEJA ADMIN SALES & MEJA FINANCE. `onOpenDocument` dipakai supaya
          satu baris antrean melompat ke layar yang menanganinya (navigasi + auto-buka). */}
      {activeView === "sales-admin-desk" && (
        <SalesAdminDesk currentUser={user} selectedEntity={selectedEntity}
          onOpenDocument={openDocument} />
      )}
      {activeView === "finance-desk" && (
        <FinanceDesk currentUser={user} selectedEntity={selectedEntity}
          onOpenDocument={openDocument} />
      )}
      {/* R4 (meja gelombang 1) — Pantau Meja Keuangan = tab hub saudara di Beranda Keuangan, bukan tab tingkat ketiga. */}
      {activeView === "finance-desk-pantau" && (
        <FinanceDesk currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} tab="pantau" />
      )}
      {/* Sesi #087 — Meja MD & Meja Admin Gudang */}
      {activeView === "md-desk" && <RoleDesk desk="md" currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {activeView === "my-desk" && <RoleDesk desk="me" currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {activeView === "tanya-kn" && <TanyaKnView selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "warehouse-admin-desk" && <RoleDesk desk="warehouse_admin" currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {/* REVISI SAMPEL — Meja Admin Sample + daftar Pesanan Sample (SMP-) terpisah dari SO biasa */}
      {activeView === "sample-admin-desk" && <SampleAdminDesk currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {activeView === "sample-orders" && <SampleOrdersView user={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "returns" && (
        <SalesReturns currentUser={user}
          onNavigate={(navId, view, tab) => onNavSelect(navId, view, tab)} onOpenDocument={openDocument}
          focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />
      )}
      {/* RQC-T13 — tab hub Retur: kiriman roll ke Rancamalang & klaim pemasok (alur retur dua tahap). */}
      {activeView === "return-manifests" && <ReturnManifestsTab currentUser={user} />}
      {activeView === "return-claims" && <ReturnClaimsTab currentUser={user}
        onOpenReturn={(id, number) => openDocument({ view: "returns", focus_type: "sales_return", focus_id: id, number })} />}
      {activeView === "return-policies" && <ReturnPoliciesView currentUser={user} selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "amendments" && <AmendmentCenterView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "special-orders" && <SpecialOrders currentUser={user} focusDoc={focusDoc?.focus_type === "special_order" ? focusDoc : null} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "pricelist" && <><PricelistView entities={entities} selectedEntity={selectedEntity} currentUser={user} /><div className="mt-4"><SamplePriceMaster canEdit={can(user?.permissions || {}, "product", "update")} /></div></>}
      {/* F1b — Daftar Harga per Pelanggan: harga langganan (pelanggan → PT → umum) */}
      {activeView === "cs-price-list" && (
        <CustomerPricelistView entities={entities} selectedEntity={selectedEntity} currentUser={user}
          onNavigate={(view) => onNavSelect("approval-inbox", view)} />
      )}
      {activeView === "product-templates" && <CatalogWorkspace currentUser={user} selectedEntity={selectedEntity} focus={catalogFocus} legacyView={<AdminView {...adminProps} only={["products"]} />} />}
      {activeView === "color-library" && <ColorLibraryView currentUser={user} />}
      {activeView === "domain-registry" && <DomainRegistryView />}
      {activeView === "uom-conversions" && <UomConversionView user={user} products={data.products || []} />}
      {activeView === "customers-crm" && <CrmView currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "approval-inbox" && <ApprovalInbox currentUser={user} onNavigate={(navId, view, tab, opts) => onNavSelect(navId, view, tab, opts)} onOpenDocument={openDocument} />}
      {/* Fase 3 · P8 (D-06) — `my-approvals` = alias ke tab Matriks divisi; rute cadangan = panel yang sama. */}
      {activeView === "my-approvals" && <MyApprovalsView currentUser={user} selectedEntity={selectedEntity} onNavigate={(view) => onNavSelect(APPROVAL_HUB_OF[view] || view, view)} />}
      {activeView === "approval-rules" && <ApprovalRulesSettings currentUser={user} />}
      {/* G7-L6 — Persetujuan R&D digabung ke Aturan Persetujuan (alias); rute cadangan membukanya di kelompok R&D. */}
      {activeView === "rnd-divisions" && <ApprovalRulesSettings currentUser={user} bagian="rnd" />}
      {activeView === "settings-rnd-team" && <DivisionsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "settings-dual-control" && <DualControlView selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "settings-doc-numbering" && <DocNumberingView currentUser={user} selectedEntity={selectedEntity} entities={entities} />}
      {activeView === "grade-master" && <GradeMasterView currentUser={user} />}
      {activeView === "client-dataset-import" && <ClientDatasetImportView />}
      {activeView === "entity-masters" && (
        <EntityMastersView currentUser={user} entities={entities} selectedEntity={selectedEntity} onNavigate={(v) => onNavSelect(v, v)} />
      )}
      {activeView === "settings-config" && (
        <SettingsHub
          currentUser={user}
          selectedEntity={selectedEntity}
          entities={entities}
          {...cfgFocus}
        />
      )}
      {/* Fase 3 · P2 (P16-K1) — Pusat Pengaturan dikunci ke kelompok registri domain (configGroupViews.js). */}
      {["settings-cfg-approval", "settings-cfg-sales", "settings-cfg-warehouse", "settings-cfg-purchasing", "settings-cfg-finance", "settings-cfg-hr", "settings-cfg-rnd", "settings-cfg-documents", "settings-cfg-system"].includes(activeView) && (
        <SettingsGroupView key={activeView} view={activeView} currentUser={user} selectedEntity={selectedEntity} entities={entities} {...cfgFocus} />
      )}
      {/* KF-T4 / G7-L6 — rute cadangan layar yang kini alias (viewAliases): Aturan Pengingat & Dokumen pada sub-judulnya. */}
      {activeView === "settings-cfg-notify" && (
        <SettingsGroupView key={activeView} view={activeView} currentUser={user} selectedEntity={selectedEntity} entities={entities} {...cfgFocus} />
      )}
      {/* KP-T9 — layar Perangkat dipecah: Perangkat RFID (Sistem) dan Mesin Absen (SDM). */}
      {activeView === "settings-devices" && <DevicesView currentUser={user} selectedEntity={selectedEntity} only="rfid" />}
      {activeView === "settings-attendance-devices" && <DevicesView currentUser={user} selectedEntity={selectedEntity} only="absen" />}
      {activeView === "price-corrections" && <PriceCorrectionsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "purchasing" && <PurchaseOrderManagement user={user} selectedEntity={selectedEntity} onApprovePO={approvePurchaseOrder} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} onOpenDocument={openDocument} onSwitchEntity={props.onSelectEntity} buyerEntities={props.switcherEntities || entities} />}
      {/* FASE P — papan PO per lini (kertas kerja MD: tahap · Nama Sales · qty terima) */}
      {activeView === "po-board" && <PoBoardView currentUser={user} selectedEntity={selectedEntity} onOpenDocument={openDocument} />}
      {activeView === "blanket-po" && <BlanketPOView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "suppliers" && <SuppliersView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "makloons" && <MakloonsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "process-recipes" && <ProcessRecipesView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "makloon-yield-rules" && <MakloonYieldRulesView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "makloon-orders" && <MakloonOrdersView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "makloon-claim-recap" && <MakloonClaimRecapView selectedEntity={selectedEntity} />}
      {activeView === "makloon-claims" && <MakloonClaimsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "supplier-contracts" && <ContractsView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {/* Fase 3 · P8 (D-23) — tab tersembunyi Master Pembelian (peran Kontrak): layar Harga Internal yang sama. */}
      {activeView === "internal-prices" && <InternalPricesView />}
      {activeView === "supplier-internal-prices" && <InternalPricesView />}
      {activeView === "amendment-reasons" && <AmendmentReasonsPanel currentUser={user} />}
      {/* KA-9 — tab Skema & Tarif; `incentive-rates` (Komisi Otomatis) & `incentive-schemes` (Skema Arsip) = aliasnya
          (KM-T5: dulu alias Target & Aturan); rute cadangan merender layar tujuan. Fokus kunci `commission.*` ikut. */}
      {activeView === "incentive-setup" && <IncentiveSetupView />}
      {activeView === "incentive-rules" && <IncentiveRulesView />}
      {["incentive-scheme", "incentive-rates", "incentive-schemes"].includes(activeView) && <IncentiveSchemeView {...cfgFocus} />}
      {activeView === "incentive-capaian" && <CapaianView currentUser={user} />}
      {activeView === "incentive-sheets" && <IncentiveSheetsView currentUser={user} {...focusDocProps} />}
      {activeView === "bank-recon-rules" && <BankRulesSettingsView />}
      {/* FASE F — hub R&D & Desain (4 tab). `rndFocus` = deep-link dari Pustaka Warna,
          Kontrak Supplier, atau kartu desain (event global `kn-open-rnd`). */}
      {activeView === "rnd-specs" && (
        <RndSpecsView currentUser={user} selectedEntity={selectedEntity}
          focus={rndFocus?.view === "rnd-specs" ? rndFocus   // PK-44 — tautan dokumen `md_spec` → fokus R&D
            : (focusDoc?.focus_type === "md_spec" && focusDoc.focus_id
              ? { nonce: `doc:${focusDoc.focus_id}:${focusDoc.nonce || ""}`, specId: focusDoc.focus_id } : null)}
          onFocusConsumed={() => { onRndFocusConsumed?.(); if (focusDoc?.focus_type === "md_spec") setFocusDoc(null); }} />
      )}
      {activeView === "rnd-revalidation" && (
        <RndSamplesView key="reval" purpose="revalidation" currentUser={user} selectedEntity={selectedEntity}
          focus={rndFocus?.view === "rnd-revalidation" ? rndFocus : null} onFocusConsumed={onRndFocusConsumed} />
      )}
      {activeView === "rnd-samples" && (
        <RndSamplesView key="new" purpose="new_development" currentUser={user} selectedEntity={selectedEntity}
          focus={rndFocus?.view === "rnd-samples" ? rndFocus
            : (focusDoc?.focus_type === "md_sample" && focusDoc.focus_id
              ? { nonce: `desk:${focusDoc.focus_id}`, sampleId: focusDoc.focus_id } : null)}
          onFocusConsumed={() => { onRndFocusConsumed?.(); setFocusDoc(null); }} />
      )}
      {/* Fase 3 · P8 (D-24b) — `rnd-labdip` dkk. = alias ke `rnd-samples` {mode:"gallery", type}; rute cadangan (notifikasi
          lama, setActiveView langsung) merender layar utama yang sama lewat pembungkus. Ditulis `activeView === "<id>"`
          supaya katalog akses (verify_access_catalog_nav) & audit_ia tetap mengenali id lama. */}
      {activeView === "rnd-labdip" && <SampleTypeGalleryView code="labdip" currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "rnd-handfeel" && <SampleTypeGalleryView code="handfeel" currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "rnd-proofing" && <SampleTypeGalleryView code="proofing" currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "rnd-designs" && (
        <RndDesignsView currentUser={user} selectedEntity={selectedEntity}
          focus={rndFocus?.view === "rnd-designs" ? rndFocus : null}
          onFocusConsumed={onRndFocusConsumed} />
      )}
      {activeView === "rnd-reports" && <RndReportsView currentUser={user} selectedEntity={selectedEntity} />}
      {/* PS-18 — hub Desainer: KPI per desainer + papan eskalasi SLA yang aktif. */}
      {activeView === "designer-kpi" && <DesignerKpiView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "mkt-calendar" && <ContentCalendar currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "mkt-campaigns" && <MktCampaigns currentUser={user} />}
      {activeView === "mkt-analytics" && <MarketingAnalytics currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "mkt-accounts" && <SocialAccounts currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "supplier-items" && <SupplierItemsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "purchase-approval" && <PurchaseApprovalView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cash-management" && <CashManagementView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "purchase-returns" && <PurchaseReturns currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "vendor-bills" && <VendorBillsView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} onOpenDocument={openDocument} />}
      {activeView === "gr-ir" && <GrIrView />}
      {/* S5 (pelatihan 18 Nov) — Keuangan › Hutang › Hutang per Pemasok (pasangan Piutang › Saldo & Umur). */}
      {activeView === "ap-by-supplier" && <APBySupplierView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "expense-vendors" && <ExpenseVendorsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "recurring-bills" && <RecurringTemplatesView kind="tagihan" currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "recurring-journals" && <RecurringTemplatesView kind="jurnal" currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "contra-bons" && <ContraBonsView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} onOpenDocument={openDocument} />}
      {activeView === "interco-transactions" && <IntercoView currentUser={user} selectedEntity={selectedEntity} entities={entities} {...focusDocProps} />}
      {activeView === "interco-returns" && <IntercoView key="interco-returns" currentUser={user} selectedEntity={selectedEntity} entities={entities} only={["returns", "return-inbox"]} {...focusDocProps} />}
      {activeView === "repair-orders" && <RepairOrdersView currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "todo-tasks" && <TodoView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "sales-dashboard" && <DasborPenjualan user={user} />}
      {activeView === "my-sales" && <PenjualanSayaView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "etalase" && <EtalaseView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "ekatalog" && <EkatalogView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "keep-pending" && <KeepPendingPanel halaman selectedEntity={selectedEntity} onOpenDocument={openDocument} testPrefix="kp-page" />}
      {activeView === "internal-requests" && <InternalRequestsView currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "design-requests" && <DesignRequestsView currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "logistics" && <LogisticsView currentUser={user} selectedEntity={selectedEntity} focusDelivery={logisticsFocus} onFocusConsumed={onLogisticsFocusConsumed} />}
      {activeView === "landed-cost" && <LandedCostView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "input-tax" && <InputTaxView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "rfq" && <RFQView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {activeView === "purchase-requisitions" && <PurchaseRequisitions currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "reorder" && <ReorderSuggestions currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "operations" && <OperationsView data={data} movements={movements} tasks={tasks} entities={entities} selectedEntity={selectedEntity} onGenerateLabel={generateLabel} onCreateInboundTask={createInboundTask} onCreateOutboundTasks={createOutboundTasks} onScanTask={scanTask} onAdvanceTask={advanceTask} onShowDetail={setActiveDetail} onNavigate={(target) => onNavSelect(target, target)} token={token} user={user} defaultTab={wmsInitialTab} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} onOpenDocument={openDocument} />}
      {/* 23 Okt — menu Kualitas: dua tab hub (antrean & SPK) tanpa tab-dalam-tab; "Putuskan di SPK" membuka tab SPK. */}
      {activeView === "qc-inspection" && <QcHubView key="qc-queue" bare initial="queue" currentUser={user} selectedEntity={selectedEntity}
        onOpenSpk={(spk) => openDocument({ view: "inspections", nav_id: "quality-hub", focus_type: "inspection", focus_id: spk.id, number: spk.number || "" })} />}
      {activeView === "inspections" && <QcHubView key="qc-docs" bare initial="docs" currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "hr-employees" && <EmployeesView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-org-units" && <OrgUnitsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-attendance" && <AttendanceView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-attendance-setup" && <AttendanceSetupView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-my-profile" && <EmployeeSelfService currentUser={user} />}
      {activeView === "hr-live-tracking" && <LiveTrackingView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "customers-movement" && <CustomerMovementView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-visits" && <VisitsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-payroll-runs" && <PayrollRunsView currentUser={user} selectedEntity={selectedEntity} {...focusDocProps} />}
      {/* PY-T1 — `hr-payslips` = alias ke Proses Gaji (panel Cari slip terbuka); rute cadangan = layar yang sama. */}
      {activeView === "hr-payslips" && <PayrollRunsView currentUser={user} selectedEntity={selectedEntity} cariAwal {...focusDocProps} />}
      {activeView === "hr-payroll-remittances" && <PayrollRemittancesView />}
      {activeView === "hr-pay-components" && <PayComponentsView />}
      {activeView === "hr-pay-inputs" && <PayInputsView />}
      {activeView === "hr-holidays" && <HolidaysView />}
      {activeView === "hr-leave" && <LeaveView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "hr-overtime" && <OvertimeView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cs-kpi" && <KpiView currentUser={user} selectedEntity={selectedEntity} />}
      {/* KM-T5 — Kinerja Sales (dulu sub-tab CRM, MN-T1 tab SDM) = alias Capaian; rute cadangan merender Capaian. */}
      {activeView === "sales-performance" && <CapaianView currentUser={user} />}
      {/* Fase 3 · P8 (D-09) — alias ke Desain & Pattern mode Galeri; rute cadangan (antrean backend design_gallery). */}
      {activeView === "cs-design-gallery" && <DesignGalleryView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cs-bi-hrd" && <HrAnalyticsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cs-stock-analytics" && <StockAnalyticsView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "export-center" && <ExportCenterView selectedEntity={selectedEntity} />}
      {activeView === "goods-receipts" && <GoodsReceiptsView currentUser={user} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} onOpenDocument={openDocument} onOpenPO={(poId) => openDocument({ view: "purchasing", nav_id: "purchase-orders", focus_type: "purchase_order", focus_id: poId })} />}
      {activeView === "wms-outbound" && <OutboundView user={user} focusDoc={focusDoc} onClearFocus={() => setFocusDoc(null)} />}
      {activeView === "wms-cutting" && <CuttingOpsView />}
      {activeView === "settings-receiving-ocr" && <ReceivingOcrSettings currentUser={user} />}
      {activeView === "wms-locations" && <LocationPutawayView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cs-rfid-tags" && <RfidTagsView currentUser={user} selectedEntity={selectedEntity} />}
      {/* D-29 — `cs-rfid-devices` = alias ke Perangkat RFID; rute cadangan merender layar utama yang sama. */}
      {activeView === "cs-rfid-devices" && <DevicesView currentUser={user} selectedEntity={selectedEntity} only="rfid" />}
      {activeView === "cs-rfid-gate" && <RfidGateMonitorView currentUser={user} selectedEntity={selectedEntity} />}
      {activeView === "cs-rfid-lokasi" && <RfidLocationsView currentUser={user} selectedEntity={selectedEntity} />}
      {isComingSoon && <ComingSoon title={pageMeta.title} kicker={pageMeta.kicker} onBack={() => onNavSelect(defaultNavIdForRole(user?.role), defaultViewForRole(user?.role))} />}
      {activeView === "escalations" && <EscalationManagement user={user} />}
      </Suspense>
      <PartyCardHost currentUser={user} selectedEntity={selectedEntity} />
      <DocPreviewHost currentUser={user} />
    </div>
    </ViewPresetProvider>
    </AppNavProvider>
  );
}
