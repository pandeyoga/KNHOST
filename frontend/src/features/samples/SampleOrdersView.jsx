/**
 * SampleOrdersView — REVISI SAMPEL: daftar Pesanan Sample (SOS-) TERPISAH dari SO roll biasa.
 * Sales melihat pesanan sampelnya sendiri; admin/manajer/Admin Sample/Finance melihat semua.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { SAMPLE_STATUS_LABEL } from "../../utils/sampleOrder";
import { listSampleOrders, listSampleOrdersPage, sampleStats, cancelSampleOrder, confirmSampleOrder, resubmitSamplePayment } from "./sampleApi";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu StatusTabs)
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import usePagedRows from "../../hooks/usePagedRows";
import CatalogueCreateModal from "./CatalogueCreateModal";
import SampleOrderDetailBody from "./SampleOrderDetailBody";
import { askReason } from "../../services/confirmService";
import CuttingDesk from "./CuttingDesk";
import CuttingLocations from "./CuttingLocations";
import { can } from "../../config/roles";
import SamplePaymentApproveDialog from "./SamplePaymentApproveDialog";   // pelatihan 18 Nov (V6) — uang kurang saat ACC bayar
import ReleaseToWarehouseDialog from "../sales_admin/ReleaseToWarehouseDialog";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)

const FILTERS = [
  { id: "all", label: "Semua" },
  { id: "waiting_approval", label: "Menunggu ACC bayar" },
  { id: "approved", label: "Siap ke gudang" },
  { id: "confirmed,partially_picked,picked", label: "Di gudang" },
  { id: "partially_shipped,shipped,delivered", label: "Dikirim / diambil" },
  { id: "done", label: "Selesai" },
  { id: "cancelled", label: "Dibatalkan" },
];

export { sampleKurangBayar } from "./samplePayment";

function StatusSample({ o }) {
  return <StatusBadge status={o.status} label={SAMPLE_STATUS_LABEL[o.status] || o.status} />;
}

const TABS = [["orders", "Pesanan Sample"], ["desk", "Meja Cutting"], ["locations", "Lokasi Cutting"]];

// Fase 3 · P3 (L-04) — kolom daftar (ResponsiveTable: tabel ≥641 px, kartu di HP).
const SAMPLE_COLUMNS = [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (o) => <span className="font-semibold text-kn-action">{o.number}</span> },
  { key: "customer", header: "Pelanggan", mobile: "title", lebar: 230, render: (o) => o.customer_name },
  { key: "sales", header: "Sales", priority: 2, render: (o) => o.sales_name },
  { key: "tanggal", header: "Tanggal", priority: 3, render: (o) => formatDate(o.created_at) },
  { key: "items", header: "Barang", priority: 1, lebar: 220, mobileWrap: true, render: (o) => (o.items || []).map((i) => `${i.product_name} ${formatQty(i.quantity)} ${i.base_unit || i.unit}`).join(", ") },
  { key: "value", header: "Nilai", align: "right", mobile: "amount", render: (o) => (o.sample_billing === "free" ? <span data-testid="sample-billing-free">Gratis</span>
    : <span data-testid="sample-billing-paid">{formatCurrency(o.grand_total)}</span>) },
  { key: "status", header: "Status", mobile: "badge", render: (o) => <StatusSample o={o} /> },
];

export default function SampleOrdersView({ user, selectedEntity = "all", focusDoc, onClearFocus }) {
  const [orders, setOrders] = useState([]);
  const [totalRows, setTotalRows] = useState(null);   // FIX-7 — jumlah sungguhan (header server)
  const [moreBusy, setMoreBusy] = useState(false);
  const [stats, setStats] = useState(null);
  const [filter, setFilter] = useState("all");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [busy, setBusy] = useState("");
  const [toast, setToast] = useState("");
  const [tab, setTab] = useState("orders");
  const [showCat, setShowCat] = useState(false);
  // PR-T7 (#17): bayar = sample_order.approve_payment saja (server sejak PR-T2; daftar peran penyetuju dihapus);
  // konfirmasi/terima potong/batal/buat/konfig lokasi = sample_order.confirm/cutting_receive/cancel/create/cutting_config.
  const perms = user?.permissions;
  const canReceiveCut = can(perms, "sample_order", "cutting_receive");
  const canCreateCat = can(perms, "sample_order", "create");

  // FIX-7 — daftar + jumlah sungguhan; bila pembantu halaman tak tersedia (mis. tiruan uji lama) → daftar biasa tanpa catatan.
  const fetchPage = (params) => (typeof listSampleOrdersPage === "function"
    ? listSampleOrdersPage(params) : listSampleOrders(params).then((rows) => ({ rows, total: NaN })));
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      if (filter !== "all") params.status = filter;
      const [page, st] = await Promise.all([fetchPage(params), sampleStats(params.entity_id ? { entity_id: params.entity_id } : {})]);
      setOrders(page.rows); setStats(st); setError("");
      setTotalRows(Number.isFinite(page.total) ? page.total : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pesanan sample.")); }
    finally { setLoading(false); }
  }, [selectedEntity, filter]);
  useEffect(() => { load(); }, [load]);
  // FIX-7 (B3b LST-01) — dulu 300 pesanan terbaru tanpa tanda; kini "Muat berikutnya" dari server.
  const loadMore = async () => {
    setMoreBusy(true);
    try {
      const params = { skip: orders.length };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      if (filter !== "all") params.status = filter;
      const page = await fetchPage(params);
      const seen = new Set(orders.map((o) => o.id));
      setOrders([...orders, ...page.rows.filter((o) => !seen.has(o.id))]);
      if (Number.isFinite(page.total)) setTotalRows(page.total);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pesanan sample berikutnya.")); } finally { setMoreBusy(false); }
  };
  useEffect(() => {
    if (focusDoc?.focus_type === "sample_order" && focusDoc?.focus_id) { setTab("orders"); setFilter("all"); setSelectedId(focusDoc.focus_id); onClearFocus?.(); }
  }, [focusDoc]); // eslint-disable-line

  const sel = useMemo(() => orders.find((o) => o.id === selectedId) || null, [orders, selectedId]);
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return orders;
    return orders.filter((o) => [o.number, o.customer_name, o.sales_name, ...(o.items || []).flatMap((i) => [i.product_name, i.sku])]
      .some((v) => String(v || "").toLowerCase().includes(t)));
  }, [orders, q]);
  // L-04 (fase 3 · P3) — paginasi klien untuk ResponsiveTable.
  const pgOrders = usePagedRows(shown, { pageSize: 20, testId: "sample-orders-pager" });
  const flash = (m) => { setToast(m); setTimeout(() => setToast(""), 5000); };
  const [forward, setForward] = useState(null);
  const run = async (fn, okMsg) => {
    setBusy(sel.id); setError("");
    try { await fn(); flash(okMsg); await load(); } catch (e) {
      await load();   // G2-C — sudah diputus orang lain: keadaan terbaru tampil bersama pesannya
      setError(apiErrorText(e, "Aksi gagal."));
    } finally { setBusy(""); }
  };
  // Pelatihan 18 Nov (V6) + Meja gelombang 1 (Task 11) — persetujuan bayar lewat satu pop-up pemeriksaan uang masuk
  // (sama dengan Meja Sample); keputusan tetap di tangan Finance/Admin Sample — server tidak berubah.
  const [payDlg, setPayDlg] = useState(null);
  const setujuiBayar = (o) => setPayDlg(o);
  const ajukanLagi = async (o) => {
    const alasan = await askReason({ title: `Ajukan lagi pembayaran ${o.number}?`, reasonLabel: "Apa yang berubah sejak ditolak",
      reasonMinLength: 5, confirmLabel: "Ajukan lagi" });
    if (alasan === null) return;
    await run(() => resubmitSamplePayment(o.id, alasan), `${o.number}: pembayaran diajukan lagi dan menunggu persetujuan.`);
  };
  // Meja gelombang 3 (T3) — Batalkan minta ALASAN (min. 5 huruf), sama dengan Meja Sample; batal di dialog = tanpa panggilan.
  const batalkan = async (o) => {
    const alasan = await askReason({ title: `Batalkan pesanan sample ${o.number}?`, reasonLabel: "Alasan pembatalan",
      reasonMinLength: 5, confirmLabel: "Batalkan pesanan" });
    if (alasan === null) return;
    await run(() => cancelSampleOrder(o.id, alasan), `${o.number} dibatalkan.`);
  };

  const bs = stats?.by_status || {};
  const tabBar = (
    // Audit UI 24 Okt (121) — sub-tab memakai tab-bar standar; fase 3 · P3 (L-01/L-04): PageTabs baku (satu baris
    // bergulir di HP) dan tombol Buat di luar bilah tab (dulu ikut menggeser bilah di 390 px).
    <div className="flex min-w-0 flex-wrap items-end gap-2">
      <PageTabs className="!mb-0 min-w-0 flex-1" value={tab} onChange={setTab} ariaLabel="Pesanan sample"
        tabTestId={(k) => `sample-tab-${k}`} tabs={TABS.map(([k, l]) => ({ key: k, label: l }))} />
      {canCreateCat && <Button jenis="utama" icon={Plus} className="mb-1.5" testId="sample-catalogue-create" onClick={() => setShowCat(true)}>Buat sample katalog</Button>}
      <CatalogueCreateModal open={showCat} onClose={() => setShowCat(false)} entityId={selectedEntity !== "all" ? selectedEntity : ""}
        onCreated={(so) => { flash(`${so.number} (katalog) dibuat.`); setTab("orders"); load(); }} />
    </div>
  );
  if (tab !== "orders") {
    return (
      <div data-testid="sample-orders-view" className="grid grid-cols-1 gap-4">
        {tabBar}
        <OkNotice message={toast} onDismiss={() => setToast("")} testId="sample-orders-toast" />
        {tab === "desk" ? <CuttingDesk selectedEntity={selectedEntity} canReceive={canReceiveCut} currentUser={user} />
          : <CuttingLocations canEdit={can(perms, "sample_order", "cutting_config")} />}
      </div>
    );
  }
  return (
    <div data-testid="sample-orders-view" className="grid grid-cols-1 gap-4">
      {tabBar}
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="sample-orders-error" />
      <OkNotice message={toast} onDismiss={() => setToast("")} testId="sample-orders-toast" />
      <h2 className="sr-only" data-testid="sample-orders-title">Pesanan Sample</h2>
      <ListToolbar testId="sample-orders-toolbar" count={<>
        <span data-testid="sample-metric-total">{stats?.total ?? "…"} pesanan</span>, <span data-testid="sample-metric-billing">{stats ? `${stats.free} gratis dan ${stats.paid} berbayar` : "…"}</span>{" "}
        <span data-testid="sample-metric-value">{stats ? `senilai ${formatCurrency(stats.paid_value || 0)}` : ""}</span></>}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="sample-orders-refresh" onClick={load} disabled={loading} />}>
        <SearchInput value={q} onChange={setQ} testId="sample-orders-search" placeholder="Cari nomor, pelanggan, sales, atau barang" />
        <FilterSelect testId="sample-filter" ariaLabel="Status pesanan sample" value={filter} onChange={(v) => setFilter(v || "all")}
          options={FILTERS.map((f) => ({ key: f.id, label: f.label,
            count: f.id === "all" ? (stats?.total ?? 0) : f.id.split(",").reduce((n, s) => n + Number(bs[s] || 0), 0) }))} />
        <ExportMenu dataset="sales_orders" label="pesanan-sample" testId="sample-orders-export" search={q}
          filters={[["order_type", "eq", "sample"], filter !== "all" && ["status", "in", filter.split(",")]]} sort={[{ key: "created_at", dir: "desc" }]} />
      </ListToolbar>
      <div>
        <ResponsiveTable testId="sample-orders-table" rows={pgOrders.pageRows} rowKey="id" columns={SAMPLE_COLUMNS} what="pesanan sample"
          loading={loading && orders.length === 0} onRowClick={(o) => setSelectedId(o.id)} activeKey={sel?.id}
          rowTestId={(o) => `sample-order-row-${o.id}`} filtered={!!q.trim() || filter !== "all"} onReset={() => { setQ(""); setFilter("all"); }}
          empty={<EmptyState title="Belum ada pesanan sample" testId="sample-orders-empty" />}
          footer={shown.length > 20 ? pgOrders.pager : null} />
        <ListLimitNote noun="pesanan sample" onMore={loadMore} loading={moreBusy} testId="sample-orders-limit"
          hint="Pencarian di layar hanya atas pesanan yang sudah dimuat, sedangkan Unduh mengikuti semua hasil."
          meta={totalRows != null ? { total: totalRows, truncated: orders.length < totalRows, shown: orders.length, skip: 0 } : null} />
      </div>

      <DetailPopup open={!!sel} onClose={() => setSelectedId(null)} testId="sample-order-detail" maxWidth="max-w-3xl"
        title={<span data-testid="sample-detail-number">{sel?.number}</span>} badges={sel && <StatusSample o={sel} />}
        subtitle={sel && `${sel.customer_name}, ${sel.sample_billing === "free" ? "gratis" : "berbayar"}, ${sel.fulfillment_method === "ambil"
          ? `diambil di gudang ${sel.pickup_date || ""}` : `dikirim ke ${sel.shipping_city || sel.customer_city || "alamat pelanggan"}`}`.trim()}>
        {sel && <ErrorNotice message={error} onDismiss={() => setError("")} testId="sample-detail-error" />}
        {sel && (
          <SampleOrderDetailBody order={sel} perms={perms} busyId={busy} onApprovePay={setujuiBayar} onResubmitPay={ajukanLagi}
            onForward={setForward} onCancel={batalkan}
            onCatalogueChanged={() => { flash("Warna soft diganti, komponen dasar tetap."); load(); }} />
        )}
      </DetailPopup>
      {payDlg && (
        <SamplePaymentApproveDialog order={payDlg} onClose={() => setPayDlg(null)} onStale={load}
          onDone={() => {
            const o = payDlg; setPayDlg(null);
            flash(o.sample_payment_status === "reapproval_required"
              ? `${o.number}: tagihan baru ${formatCurrency(o.grand_total)} disetujui, kiriman dilepas.`
              : `${o.number}: pembayaran disetujui.`);
            load();
          }} />
      )}
      {forward && (
        <ReleaseToWarehouseDialog mode="forward"
          order={{ id: forward.id, number: forward.number, title: forward.customer_name, entity_id: forward.entity_id, items: forward.items || [] }}
          run={() => confirmSampleOrder(forward.id)} onClose={() => setForward(null)}
          onDone={(r) => { const f = forward; setForward(null); flash(`${f.number} diteruskan ke gudang, ${r?.tasks_created ?? ""} tugas potong lahir.`); load(); }} />
      )}
    </div>
  );
}
