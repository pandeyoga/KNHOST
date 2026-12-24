/**
 * CustomerPricelistView (F1b · D-14) — **Daftar Harga per Pelanggan**.
 *
 * Menjawab pertanyaan pemilik: "berapa harga langganan pelanggan ini untuk tiap produk,
 * dan dari mana harga itu datang?". Satu tabel memperlihatkan RANTAI harga apa adanya:
 *     harga umum → harga PT → harga pelanggan → harga khusus disetujui → harga EFEKTIF
 *
 * Harga di bawah batas bawah (harga PT / biaya pokok) TIDAK bisa diberlakukan sendiri:
 * ia masuk antrean **Persetujuan Harga** yang sudah ada (alur Harga Khusus) — satu mesin
 * persetujuan, satu jejak keputusan.
 *
 * Sumber data: `/api/customer-prices/*`. Akses: admin/manager mengelola, sales melihat.
 */
import { useEffect, useState } from "react";
import {
  CheckCircle2, Clock3, Download, RefreshCw, Search, ShoppingBag, Tag, Upload, Users, X,
} from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import EntityBadge from "../../components/EntityBadge";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import usePriceEntity from "./usePriceEntity";
import { formatCurrency } from "../../utils/formatters";
import {
  EmptyCustomer, GuardBanner, Kpi, PriceRow,
} from "./customerPricelist/CustomerPriceParts";
import SetCustomerPriceModal from "./customerPricelist/SetCustomerPriceModal";
import CustomerPriceHistoryModal from "./customerPricelist/CustomerPriceHistoryModal";
import ImportCustomerPriceModal from "./customerPricelist/ImportCustomerPriceModal";

import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import { can } from "../../config/roles";
import TokoPicker from "../crm/picker/TokoPicker";

const KOLOM_UNDUH = [
  { key: "sku", header: "SKU" }, { key: "product_name", header: "Produk" }, { key: "category", header: "Kategori" },
  { key: "base_unit", header: "Satuan" }, { key: "global_price", header: "Harga umum", type: "num" },
  { key: "entity_price", header: "Harga PT", type: "num" }, { key: "customer_price", header: "Harga pelanggan", type: "num" },
  { key: "special_price", header: "Harga khusus", type: "num" }, { key: "effective_price", header: "Harga efektif", type: "num" },
];

export default function CustomerPricelistView({
  entities = [], selectedEntity, currentUser, onNavigate,
}) {
  const canManage = can(currentUser?.permissions, "pricelist", "manage");   // Sisir gerbang peran (2026-10-20) — tulis daftar harga
  // Fase 3 · P3 (D-14) — PT = PT di kepala aplikasi (pemilih lokal `cpl-entity-select` dihapus; dulu juga tidak
  // ikut berganti saat header diganti). Header "Semua" → kartu "Pilih badan usaha" yang mengganti header.
  const entityId = usePriceEntity(selectedEntity, entities);
  const [customer, setCustomer] = useState(null);   // G5-D — dicari di server; dulu hanya 500 pelanggan pertama
  const customerId = customer?.id || "";
  const [search, setSearch] = useState("");
  const [onlyWithPrice, setOnlyWithPrice] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [priceModal, setPriceModal] = useState(null);
  const [historyRow, setHistoryRow] = useState(null);
  const [importOpen, setImportOpen] = useState(false);

  // ── Pelanggan (dibatasi entitas aktif) ────────────────────────────────────
  useEffect(() => {
    let cancelled = false;
    if (!entityId) { setCustomer(null); return undefined; }
    (async () => {
      try {
        const res = await axios.get(`${API}/customers`, {
          params: { entity_id: entityId, with_credit: false, page: 1, page_size: 1 },
        });
        if (cancelled) return;
        const rows = Array.isArray(res.data) ? res.data : (res.data?.items || []);
        setCustomer(rows[0] || null);
      } catch (e) {
        if (!cancelled) setError(e.response?.data?.detail || "Gagal memuat daftar pelanggan.");
      }
    })();
    return () => { cancelled = true; };
  }, [entityId]);

  // G5-D — satu halaman dari server; hitungan di kartu atas SEMUA barang (dulu hanya 1.000 barang pertama).
  const daftar = usePagedList("/customer-prices", { pageSize: 25, search, enabled: Boolean(customerId && entityId),
    params: { customer_id: customerId, entity_id: entityId, ...(onlyWithPrice ? { only_with_price: true } : {}) } });
  const { items: rows, loading, refresh: load } = daftar;
  const grid = customerId ? daftar.raw : null;

  const exportCsv = async () => {
    setError(""); setNotice("");
    try {
      const res = await axios.get(`${API}/customer-prices/export`, {
        params: { customer_id: customerId, entity_id: entityId, only_with_price: onlyWithPrice },
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `harga-pelanggan-${(customer?.name || "pelanggan").replace(/\s+/g, "-").toLowerCase()}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice("Berkas CSV harga pelanggan sudah diunduh.");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal mengunduh CSV harga pelanggan.");
    }
  };

  const goApprovals = () => {
    if (typeof onNavigate === "function") onNavigate("price-approvals");
  };

  const withCustomer = grid?.with_customer_price ?? 0;
  const pendingCount = grid?.pending_count ?? 0;
  const specialCount = grid?.with_special_price ?? 0;

  return (
    <div data-testid="customer-pricelist-view">
      <div className="mb-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {/* G2-31 — sub KPI sesuai isi: jumlah = semua produk aktif di daftar (bukan milik pelanggan). */}
        <Kpi testId="cpl-kpi-products" label="Produk terdaftar" value={grid?.count ?? 0} icon={Tag}
          hint={customer ? "semua produk aktif" : "pilih pelanggan"} />
        <Kpi testId="cpl-kpi-customer" label="Harga pelanggan aktif" value={withCustomer}
          icon={Users} tone="text-[#0058CC]" />
        <Kpi testId="cpl-kpi-pending" label="Menunggu persetujuan" value={pendingCount}
          icon={Clock3} tone={pendingCount > 0 ? "text-[#B26A00]" : ""}
          hint={pendingCount > 0 ? "klik Persetujuan Harga" : "tidak ada"} />
        <Kpi testId="cpl-kpi-special" label="Harga khusus berlaku" value={specialCount}
          icon={ShoppingBag} tone="text-[#6B219A]" />
      </div>

      <div className="section-card">
        <div className="section-head flex-wrap gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="kicker">Penjualan</span>
            <h2 data-testid="cpl-title">Daftar Harga per Pelanggan</h2>
            <EntityBadge entityId={entityId} entities={entities} />
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <button data-testid="cpl-approvals-link" onClick={goApprovals}
              className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-[12px]">
              <Clock3 size={13} /> Persetujuan Harga
              {pendingCount > 0 && (
                <span className="rounded-full bg-[#FFF6E5] px-1.5 text-[10px] font-bold text-[#8C4A00]">
                  {pendingCount}
                </span>
              )}
            </button>
            <button data-testid="cpl-export" onClick={exportCsv} disabled={!customerId}
              className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-[12px] disabled:opacity-50">
              <Download size={13} /> Ekspor CSV
            </button>
            {canManage && (
              <button data-testid="cpl-import-open" onClick={() => setImportOpen(true)}
                disabled={!customerId}
                className="btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-[12px] disabled:opacity-50">
                <Upload size={13} /> Impor CSV
              </button>
            )}
            <button data-testid="cpl-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            </button>
          </div>
        </div>

        <div className="section-body">
          <EntityRequiredNotice what="harga per pelanggan" testId="cpl-entity-required" className="mb-3" />
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <div className="w-full max-w-[260px]">
              <TokoPicker testId="cpl-customer-select" label="Pilih pelanggan" value={customer} onPick={setCustomer}
                daftar={{ entity_id: entityId }} disabled={!entityId} compact />
            </div>
            <div className="relative">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
              <input data-testid="cpl-search" className="field w-[220px] py-1.5 pl-8 text-[12px]"
                placeholder="Cari SKU / nama / kategori" value={search}
                onChange={(e) => setSearch(e.target.value)} />
            </div>
            <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-[#3C3C43]">
              <input data-testid="cpl-only-with-price" type="checkbox" checked={onlyWithPrice}
                onChange={(e) => setOnlyWithPrice(e.target.checked)} />
              Hanya yang punya harga pelanggan
            </label>
          </div>

          <GuardBanner guard={grid?.guard} />

          <ErrorNotice message={error || daftar.error} onRetry={load} onDismiss={() => setError("")}
            testId="cpl-error" />
          {notice && (
            <div data-testid="cpl-notice"
              className="mb-3 flex items-center gap-2 rounded-md border border-[#BDE5CC] bg-[#E6F6EC] px-3 py-2 text-[12px] text-[#1B7F4B]">
              <CheckCircle2 size={14} />{notice}
              <button className="ml-auto" onClick={() => setNotice("")} aria-label="Tutup">
                <X size={13} />
              </button>
            </div>
          )}

          {!customerId ? (
            <EmptyCustomer />
          ) : loading ? (
            <div className="grid gap-2" data-testid="cpl-loading">
              {[0, 1, 2, 3, 4].map((i) => <div key={i} className="h-10 animate-pulse rounded bg-[#F5F5F7]" />)}
            </div>
          ) : rows.length === 0 ? (
            <div data-testid="cpl-empty" className="py-12 text-center text-[12px] text-[#8E8E93]">
              <Tag size={26} className="mx-auto mb-2 text-gray-300" />
              {onlyWithPrice
                ? "Pelanggan ini belum punya harga pelanggan — hilangkan filter untuk menetapkan harga."
                : "Tidak ada produk yang cocok dengan pencarian."}
            </div>
          ) : (
            /* Audit UI 24 Okt (015, HP) — lebar minimum tabel: kolom Produk tidak lagi 1 kata/baris & aksi tidak keluar layar. */
            <div className="overflow-auto rounded-md border border-[#EFF0F2]">
              <table className="w-full min-w-[880px] text-[12px]">
                <thead>
                  <tr className="whitespace-nowrap border-b border-[#EFF0F2] bg-[#FAFBFC] text-left text-[10.5px] font-bold uppercase text-[#8E8E93]">
                    <th className="px-3 py-2">SKU</th>
                    <th className="px-3 py-2">Produk</th>
                    <th className="px-3 py-2 text-right">Harga Umum</th>
                    <th className="px-3 py-2 text-right">Harga PT</th>
                    <th className="px-3 py-2 text-right">Harga Pelanggan</th>
                    <th className="px-3 py-2 text-right">Efektif</th>
                    <th className="px-3 py-2 text-right">Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <PriceRow key={r.product_id} row={r} canManage={canManage}
                      onSetPrice={() => setPriceModal(r)} onHistory={() => setHistoryRow(r)}
                      onOpenApprovals={goApprovals} />
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {customerId && daftar.total > 0 && (
            <PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="produk" testId="customer-pricelist-pager"
              exportSpec={{ tabel: true }} exportConfig={{ columns: KOLOM_UNDUH, rows, fetchAll: daftar.fetchAll, filename: `harga-${customer?.name || "pelanggan"}` }} />
          )}
          {rows.length > 0 && (
            <p className="mt-2 text-[11px] text-[#8E8E93]">
              Harga efektif dipakai otomatis saat membuat
              Pesanan Penjualan & POS untuk {customer?.name || "pelanggan ini"}. Harga khusus
              yang sudah disetujui tetap menang di atas harga pelanggan.
            </p>
          )}
        </div>
      </div>

      {priceModal && customer && (
        <SetCustomerPriceModal row={priceModal} customer={customer} entityId={entityId}
          onClose={() => setPriceModal(null)}
          onError={setError}
          onSaved={(rec) => {
            setPriceModal(null);
            setNotice(rec?.approval_required
              ? `Harga ${rec.product_name} ${formatCurrency(rec.sell_price)} diajukan — menunggu persetujuan manajer di Persetujuan Harga.`
              : `Harga ${rec.product_name} ${formatCurrency(rec.sell_price)} berlaku sekarang.`);
            load();
          }} />
      )}
      {historyRow && customer && (
        <CustomerPriceHistoryModal row={historyRow} customer={customer} entityId={entityId}
          canManage={canManage} onClose={() => setHistoryRow(null)} onChanged={load} />
      )}
      {importOpen && customer && (
        <ImportCustomerPriceModal customer={customer} entityId={entityId}
          onClose={() => { setImportOpen(false); load(); }}
          onDone={() => load()} />
      )}
    </div>
  );
}
