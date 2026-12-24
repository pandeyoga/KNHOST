import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, BarChart2, Plus } from "lucide-react";
import Button from "../../components/Button";
import ListToolbar from "../../components/ListToolbar";
import SearchInput from "../../components/SearchInput";
import axios, { API } from "../../services/apiClient";
import { NOMINAL_MASK, formatCurrency, isMasked } from "../../utils/formatters";
// Keputusan pemilik K-03 (26 Okt) — "Total" dokumen = termasuk PPN; DPP (harga sebelum PPN) = rincian.
import { docDpp, docGrandTotal } from "../../utils/taxBreakdown";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { usePagedList } from "../../hooks/usePagedList";
// FASE P6 — kolom Unduh CSV. Badan usaha sengaja TIDAK diikutkan: dokumen pesanan hanya
// menyimpan `entity_id`, dan menampilkan id entitas dilarang (INV-UI-02) — sebuah kolom
// berisi `ent_ksc` tidak berarti apa pun bagi yang membuka berkasnya.
import { qtyDualCsvColumns } from "../../utils/qtyDualCsv";   // FASE U — dua satuan di CSV
import LineFilter from "../../components/LineFilter";   // FASE L
import OrderDashboard from "./OrderDashboard";
import OrderWindow from "./OrderWindow";   // rincian & aksi + perjalanan pesanan (E8.14), satu jendela
import KNSelect from "../../components/KNSelect";
import { scopeSuffix } from "../../utils/entityLabel";
import { useEntityScope } from "../../context/EntityScopeContext";
import { useAppNav } from "../../context/AppNavContext";
import { can } from "../../config/roles";
import { ORDER_STAGES, STATUS_FILTER_LABEL, orderColumns, subStatusOptions } from "./orderListParts";
import { hasPartialBackorder, isBackorderSo } from "./soStatusView";

const CSV_COLUMNS = [
  { key: "number", header: "Nomor" },
  { key: "created_at", header: "Tanggal", type: "date" },
  { key: "customer_name", header: "Pelanggan" },
  { key: "customer_city", header: "Kota" },
  { key: "sales_name", header: "Sales" },
  { header: "Jumlah Item", type: "int", get: (r) => (r.items || []).length },
  // FASE U — dua satuan: gulungan (bisa di-SUM) + ukuran per satuan. Dokumen lama
  // tanpa `qty_rolls` menghasilkan sel KOSONG, bukan 0 (keputusan pemilik).
  ...qtyDualCsvColumns(),
  // K-03 (26 Okt) — dulu "Total (DPP)" berisi nilai BRUTO (sebelum diskon & PPN); kini total dokumen termasuk PPN
  // + kolom rincian DPP (harga sebelum PPN), sama dengan PDF SO & Pusat Dokumen.
  { header: "Total (termasuk PPN)", type: "num", get: (r) => docGrandTotal(r) },
  { header: "DPP (harga sebelum PPN)", type: "num", get: (r) => docDpp(r) },
  { key: "paid_total", header: "Sudah Dibayar", type: "num" },
  { key: "payment_status", header: "Status Bayar" },
  { key: "stage", header: "Tahap" },
  { key: "status", header: "Status" },
  // R5 (keputusan pemilik #2) — Backorder = status Menunggu stok; sisa pendingan SO hidup di tahap lain = kolom sendiri.
  { header: "Backorder", get: (r) => isBackorderSo(r) },
  { header: "Sebagian menunggu stok", get: (r) => hasPartialBackorder(r) },
];

/**
 * OrdersView — Penjualan › Pesanan (SO), bentuk "Daftar" baku (rancangan Des 2026): bilah daftar satu baris · tabel satu baris
 * teks · klik baris = jendela rincian (`OrderWindow`), sama di komputer dan HP. Analitik dibuka dari tombol di bilah.
 * Fase 3 · P3 (D-17): SATU kontrol status = dropdown tahap (hitungan + nilai Rp); dropdown "Sub-status" hanya status rinci
 * tahap aktif. Testid tur `tab-dashboard`/`tab-list` tetap (tombol Analitik / kembali ke daftar).
 */
export default function OrdersView({
  orders,
  onApprove,
  onConfirm,
  onCancel,
  onGenerateDocument,
  onReleaseReservation,
  onSubmitForApproval,
  onMarkDelivered,
  user,
  loading = false,
  focusDoc,
  onClearFocus,
  onOpenDocument,
  onRefresh,
}) {
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [stage, setStage] = useState("all");
  const [subStatus, setSubStatus] = useState("");
  const statusFilter = subStatus || stage;
  // FASE E-3 — empty state WAJIB menyebut badan usaha yang sedang dilihat,
  // supaya "belum ada pesanan" tidak dikira data hilang padahal salah konteks.
  const { selectedEntity, entities } = useEntityScope();
  const [searchQuery, setSearchQuery] = useState("");
  const [viewMode, setViewMode] = useState("list");
  const { go, canOpen } = useAppNav();
  const semuaPt = selectedEntity === "all" && (entities || []).length > 1;
  const kolom = useMemo(() => orderColumns({ semuaPt }), [semuaPt]);

  // ── P2 — DAFTAR pesanan dipaginasi & dicari di SERVER ────────────────────────
  // Tab "Dasbor & Analitik" TETAP memakai prop `orders` (analitik butuh seluruh periode); yang berpindah ke server
  // hanya DAFTARNYA. FASE L — chip lini ikut dikirim ke SERVER (daftar berhalaman; saring klien = data "hilang").
  const [lineFilter, setLineFilter] = useState("");
  const listParams = useMemo(
    () => ({ ...(statusFilter === "all" ? {} : { status: statusFilter }),
             ...(lineFilter ? { line: lineFilter } : {}) }), [statusFilter, lineFilter]);
  const paged = usePagedList("/sales-orders", {
    params: listParams, search: searchQuery, pageSize: 20, enabled: viewMode === "list",
  });
  // Hitungan tab & nilai Rp memakai AGREGAT server supaya angkanya tidak menyusut mengikuti isi halaman.
  const [summary, setSummary] = useState(null);
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/sales-orders/stats/summary`, { params: lineFilter ? { line: lineFilter } : {} })
      .then((r) => { if (alive) setSummary(r.data || null); })
      .catch(() => { if (alive) setSummary(null); });
    return () => { alive = false; };
  }, [paged.total, orders.length, lineFilter]);

  // EPIC6 — deep-link: auto-pilih order saat dinavigasi dari Document Hub.
  useEffect(() => {
    if (focusDoc?.focus_type === "sales_order" && focusDoc?.focus_id) {
      setViewMode("list");
      setStage("all");
      setSubStatus("");
      if (focusDoc.number) setSearchQuery(`"${focusDoc.number}"`);   // tanda kutip = nomor tepat (bukan substring)
      else {
        // Latihan Keuangan 17 Nov — tautan tanpa nomor (Rencana & Denda, Titipan & Saldo Kredit, Inbox Persetujuan):
        // sejak M16 panel hanya untuk pesanan yang TAMPIL, jadi pesanan di luar halaman 1 dulu tidak pernah terbuka.
        // Nomornya diambil dulu lalu daftar disaring ke pesanan itu.
        const id = focusDoc.focus_id;
        axios.get(`${API}/sales-orders/${id}`).then((r) => {
          const n = r.data?.number || r.data?.order_number;
          if (n) setSearchQuery(`"${n}"`);
        }).catch(() => {});
      }
      setSelectedOrder(focusDoc.focus_id);
      onClearFocus?.();
    }
  }, [focusDoc]); // eslint-disable-line

  // M16 (pemilik 16 Nov) — rincian HANYA untuk pesanan yang tampil (dan tersorot) di daftar.
  const sel = selectedOrder ? (paged.items.find((o) => o.id === selectedOrder) || null) : null;
  const filteredOrders = paged.items;   // penyaringan status & pencarian dilakukan server

  const byStatus = summary?.by_status || {};
  const sCnt = (keys) => keys.reduce((n, k) => n + Number(byStatus[k]?.count || 0), 0);
  // K-03 (26 Okt) — nilai tahap = total termasuk PPN (sama dengan kolom daftar); server lama → `total_amount`.
  const stAmt = (v) => Number(v?.grand_total ?? v?.total_amount ?? 0);
  // G3-C (M36 b) — nilai tahap tersamar server → chip menulis "Rp ••••" (jumlah tahapnya tetap).
  const stMasked = (v) => isMasked(v?.grand_total ?? v?.total_amount);
  const amtOf = (keys) => {
    const vals = keys.length === 0 ? Object.values(byStatus) : keys.map((k) => byStatus[k]);
    if (vals.some(stMasked)) return NOMINAL_MASK;
    return vals.reduce((s, v) => s + stAmt(v), 0);
  };
  const countOf = (st) => (st.key === "all" ? Number(summary?.total_orders ?? paged.total ?? 0) : sCnt(st.statuses));
  // UAT 24 Okt (audit UI tahap 2) — G2-05 · P-04: Backorder = status `waiting_stock` (sama dengan daftar); SO lain
  // yang punya sisa backorder di tahap lain disebut di tooltip.
  // Fase 4 · R5 — server kini menghitung `backorder_count` = waiting_stock (keputusan pemilik #2) dan menyebut SO HIDUP
  // lain ber-baris pendingan di `partial_backorder_count` (SO batal ber-penanda basi tidak lagi ikut). Server lama:
  // selisih `backorder_count` (has_backorder) − waiting_stock seperti sebelumnya.
  const partialBo = summary?.partial_backorder_count != null
    ? Number(summary.partial_backorder_count || 0)
    : Math.max(0, Number(summary?.backorder_count || 0) - sCnt(["waiting_stock"]));
  const backorderHint = partialBo > 0
    ? `Selain yang bertahap Menunggu stok, ${partialBo} SO lain (tahap lain) sebagian masih menunggu stok.` : "";
  const subOptions = subStatusOptions(stage, byStatus);

  /** Sesudah aksi yang mengubah status, HALAMAN yang sedang dibuka ikut dimuat ulang. */
  const refreshBoth = () => { onRefresh?.(); paged.refresh(); };
  const withRefresh = (fn) => (fn
    ? async (...args) => { const r = await fn(...args); paged.refresh(); return r; }
    : fn);
  const cari = searchQuery.trim();
  const tahapAktif = ORDER_STAGES.find((st) => st.key === stage) || ORDER_STAGES[0];
  // Nilai hanya ditulis bila sama cakupannya dengan daftar (ringkasan server tidak mengikuti kata cari & sub-status).
  const jumlah = cari || subStatus ? `${paged.total} pesanan`
    : <span title="Total termasuk PPN">{countOf(tahapAktif)} pesanan<span className="sr-only">, total termasuk PPN</span>, {formatCurrency(amtOf(tahapAktif.statuses))}</span>;
  const bersihkan = () => { setSearchQuery(""); setStage("all"); setSubStatus(""); };

  if (viewMode === "dashboard") {
    return (
      <div data-testid="orders-view" className="flex flex-col gap-3">
        <div><Button icon={ArrowLeft} onClick={() => setViewMode("list")} testId="tab-list">Daftar pesanan</Button></div>
        <OrderDashboard orders={orders} loading={loading} summary={summary} />
      </div>
    );
  }
  return (
    <div data-testid="orders-view" className="flex flex-col gap-3">
      <ListToolbar testId="orders-toolbar"
        actions={(
          <>
            <Button icon={BarChart2} onClick={() => setViewMode("dashboard")} testId="tab-dashboard">Analitik</Button>
            {can(user?.permissions || {}, "order", "create") && canOpen("sales") && (
              <Button jenis="utama" icon={Plus} onClick={() => go("sales")} testId="orders-new">Buat pesanan</Button>
            )}
          </>
        )}
        count={<span data-testid="orders-stage-note">{jumlah}</span>}>
        <SearchInput value={searchQuery} onChange={setSearchQuery} testId="orders-search-input" placeholder="Cari nomor, pelanggan, atau barang" />
        {/* M17 (pemilik 16 Nov) — SATU dropdown "Tahap" (jumlah + nilai, total termasuk PPN); D-17 tetap: satu kontrol status. */}
        <KNSelect data-testid="orders-stage" aria-label="Tahap pesanan" className="field w-auto"
          value={stage} onValueChange={(k) => { setStage(k); setSubStatus(""); }}
          options={ORDER_STAGES.map((st) => ({
            value: st.key,
            label: st.key === "all" ? "Semua tahap" : `${st.label} (${countOf(st)}) · ${formatCurrency(amtOf(st.statuses))}`,
          }))} />
        {subOptions.length > 0 && (
          <KNSelect data-testid="orders-status-detail" aria-label="Sub-status" className="field w-auto"
            value={subStatus} onValueChange={setSubStatus} options={subOptions} />
        )}
        <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="orders" allowed={user?.allowed_line_codes} testId="orders-line-filter" />
      </ListToolbar>
      {backorderHint && <p className="text-fs-12 text-kn-warning-text" data-testid="orders-backorder-hint">{backorderHint}</p>}

      <ResponsiveTable testId="orders" columns={kolom} rowKey="id" what="pesanan" rows={filteredOrders} loading={paged.loading}
        error={paged.error} onRetry={paged.refresh} filtered={Boolean(cari || statusFilter !== "all" || lineFilter)} onReset={bersihkan}
        rowTestId={(o) => `order-card-${o.id}`} onRowClick={(o) => setSelectedOrder(o.id)} activeKey={selectedOrder}
        empty={cari
          ? `Tidak ada pesanan yang cocok dengan “${cari}” ${scopeSuffix(entities, selectedEntity)}.`
          : statusFilter === "all"
            ? `Belum ada pesanan aktif ${scopeSuffix(entities, selectedEntity)}.`
            : `Tidak ada pesanan berstatus “${STATUS_FILTER_LABEL[statusFilter] || statusFilter}” ${scopeSuffix(entities, selectedEntity)}.`}
        footer={(
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore} loading={paged.loading}
            onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize} testId="orders-pager" label="pesanan"
            exportConfig={{ columns: CSV_COLUMNS, rows: filteredOrders, fetchAll: paged.fetchAll, filename: "pesanan-penjualan" }} />
        )} />

      {sel && (
        <OrderWindow key={sel.id} order={sel} user={user} onClose={() => setSelectedOrder(null)} onRefresh={refreshBoth}
          onApprove={withRefresh(onApprove)} onConfirm={withRefresh(onConfirm)} onCancel={withRefresh(onCancel)}
          onGenerateDocument={onGenerateDocument} onReleaseReservation={withRefresh(onReleaseReservation)}
          onSubmitForApproval={withRefresh(onSubmitForApproval)} onMarkDelivered={withRefresh(onMarkDelivered)}
          onOpenDocument={onOpenDocument} />
      )}
    </div>
  );
}
