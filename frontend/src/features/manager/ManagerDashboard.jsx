/**
 * ManagerDashboard — Analitik › Ringkasan (`reports`): empat angka utama, angka pendukung, isi gudang, dan umur stok.
 * D-17 (keputusan pemilik) — angka PESANAN (tahap, pelanggan teratas, kecepatan) ada di satu dasbor pesanan di Penjualan;
 * di sini cukup kartu tautannya. Angka dihitung server per PT yang dipilih ("Semua PT" = gabungan).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { BarChart2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { AngkaPendukung, BilahMaju, Kotak, angka } from "../../components/Kotak";
import LinkCard from "../../components/LinkCard";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { formatUnitTotals } from "../../utils/qtyByUnit";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";

const BATAS_HARI = [7, 14, 30, 60, 90].map((h) => ({ key: String(h), label: `Diam ${h} hari atau lebih` }));

const CSV_DIAM = [{ key: "product_name", header: "Produk" }, { key: "sku", header: "SKU" }, { key: "warehouse_name", header: "Gudang" }, { key: "on_hand_qty", header: "Stok fisik", type: "num" },
  { key: "unit", header: "Satuan" }, { key: "days_since_movement", header: "Diam (hari)", type: "num" }, { key: "estimated_value", header: "Nilai jual", type: "num" }];

export default function ManagerDashboard({ token, selectedEntity, metrics = null }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [summary, setSummary] = useState(null);
  const [utilization, setUtilization] = useState(null);
  const [aging, setAging] = useState(null);
  const [agingDays, setAgingDays] = useState(30);
  const abortRef = useRef(null);
  const genRef = useRef(0);

  // G3 D4-FE-02 — jawaban/galat dari permintaan lama (ganti saringan, muat ulang, layar ditutup) tidak boleh menyentuh layar.
  const load = useCallback(async () => {
    const gen = ++genRef.current;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    const cfg = { headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      params: { entity_id: selectedEntity || "all" }, signal: ctrl.signal };
    try {
      const [sumRes, utilRes, agingRes] = await Promise.all([
        axios.get(`${API}/reports/summary`, cfg),
        axios.get(`${API}/reports/warehouse-utilization`, cfg),
        axios.get(`${API}/reports/stock-aging?days_threshold=${agingDays}`, cfg),
      ]);
      if (gen !== genRef.current) return;
      setSummary(sumRes.data);
      setUtilization(Array.isArray(utilRes.data) ? utilRes.data : []);
      setAging(Array.isArray(agingRes.data) ? agingRes.data : []);
      setError("");
    } catch (e) {
      if (gen !== genRef.current || axios.isCancel?.(e) || e?.name === "CanceledError") return;
      setError(e.response?.data?.detail || "Gagal memuat ringkasan. Periksa koneksi lalu coba lagi.");
    } finally {
      if (gen === genRef.current) setLoading(false);
    }
  }, [agingDays, selectedEntity, token]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);
  useEffect(() => () => { genRef.current += 1; abortRef.current?.abort(); }, []);

  const stok = useDaftarLokal((aging || []).map((x, i) => ({ ...x, kunci: `${x.product_id}-${x.warehouse_id}-${i}` })), ["product_name", "sku", "warehouse_name"],
    { pageSize: 10, reset: `${agingDays}|${selectedEntity}` });
  const nilai = (kunci, bentuk = (v) => v) => angka(loading && !summary, summary?.[kunci] === undefined ? "—" : bentuk(summary[kunci]));
  const diam = (x) => {
    if (x.days_since_movement === null) return <span className="font-semibold text-kn-danger-text">Belum pernah bergerak</span>;
    const nada = x.days_since_movement > 60 ? "text-kn-danger-text" : x.days_since_movement > 30 ? "text-kn-warning-text" : "";
    return <span className={`font-semibold ${nada}`}>{x.days_since_movement} hari</span>;
  };

  return (
    <div data-testid="manager-dashboard" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="manager-dashboard-error" />
      <MetricRow testId="manager-dashboard-angka" items={[
        { testId: "kpi-pesanan-hari-ini", label: "Pesanan hari ini", value: nilai("orders_today"), hint: "Pesanan baru yang masuk" },
        // Angka ini = NILAI PESANAN yang masuk 30 hari terakhir, bukan pendapatan jurnal di Posisi & Kontrol.
        { testId: "kpi-nilai-pesanan-30-hari", label: "Nilai pesanan 30 hari", value: nilai("monthly_revenue", formatCurrency), hint: "Tanpa PPN dan pesanan batal" },
        // K-06 — sama dengan angka di Pesanan: berstatus Menunggu persetujuan, tanpa pesanan sample.
        { testId: "kpi-menunggu-persetujuan", label: "Pesanan menunggu persetujuan", value: nilai("pending_approvals"), hint: "Tanpa pesanan sample" },
        // K-04 — definisi tunggal "Stok rendah": per produk per PT, 0 < tersedia (papan stok) < 100.
        { testId: "kpi-stok-rendah", label: "Produk berstok rendah", value: nilai("low_stock_items"), hint: "Tersedia di bawah 100 satuan" },
      ]} />
      <section className="section-card mb-4"><div className="section-body">
        <AngkaPendukung testId="manager-dashboard-pendukung" items={[
          { nama: "Stock opname menunggu tinjauan", nilai: nilai("pending_cycle_counts"), testId: "kpi-stock-opname-menunggu" },
          metrics && { nama: "Produk aktif", nilai: formatQty(metrics.products || 0), testId: "metric-products" },
          metrics && { nama: "Pesanan aktif", nilai: formatQty(metrics.active_orders || 0), testId: "metric-orders" },
          metrics && { nama: "Stok dipesan", nilai: formatUnitTotals(metrics.reserved_by_unit, metrics.reserved_qty), testId: "metric-reserved" },
        ]} />
      </div></section>
      <LinkCard testId="manager-dashboard-orders-link" icon={BarChart2} className="mb-4"
        what="Angka penjualan (grafik, pembanding, pelanggan, barang, tahap pesanan)"
        where="Penjualan › Dasbor Penjualan" view="sales-dashboard" label="Buka Dasbor Penjualan" />

      <div className="grid gap-4">
        <Kotak judul="Isi gudang" testId="manager-dashboard-gudang" bantuan="Terisi = jumlah rak yang berisi roll dibanding semua rak di Struktur Gudang. Roll dan rak dihitung dari barang semua PT karena raknya dipakai bersama; stok fisik mengikuti PT yang dipilih. Roll yang belum ditempatkan di rak ditulis terpisah.">
          <ResponsiveTable testId="utilisasi-gudang" rows={utilization || []} rowKey="warehouse_id" what="gudang" loading={loading && !utilization} empty="Belum ada data gudang."
            columns={[
              { key: "warehouse_name", header: "Gudang", mobile: "title", render: (w) => <span className="font-semibold">{w.warehouse_name || w.warehouse_city}</span> },
              { key: "on_hand_qty", header: "Stok fisik", align: "right", mobile: "subtitle", render: (w) => formatUnitTotals(w.on_hand_by_unit, w.on_hand_qty) },
              { key: "roll_total", header: "Roll semua PT", align: "right", render: (w) => (
                <span>{formatQty(w.roll_total || 0)}{w.roll_belum_dirak > 0 && <span className="block text-fs-12 text-kn-text-2">{formatQty(w.roll_belum_dirak)} belum dirak</span>}</span>) },
              { key: "rak_terisi", header: "Rak terisi", align: "right", render: (w) => (w.rak_total ? `${formatQty(w.rak_terisi || 0)} dari ${formatQty(w.rak_total)}` : "Rak belum dibuat") },
              { key: "utilization_pct", header: "Terisi", mobile: "badge", render: (w) => (
                <span className="flex min-w-[110px] items-center gap-2">
                  <BilahMaju persen={w.utilization_pct} baik={w.utilization_pct < 90} />
                  <span className="w-12 shrink-0 text-right font-semibold tabular-nums">{formatQty(w.utilization_pct)}%</span>
                </span>
              ) },
            ]} />
        </Kotak>
        <Kotak judul="Stok yang diam" testId="manager-dashboard-umur" bantuan="Dihitung sejak barang terakhir masuk, keluar, atau pindah. Barang yang belum pernah terjual ada di Analitik Stok."
          kanan={<FilterSelect testId="manager-dashboard-hari" ariaLabel="Batas hari diam" value={String(agingDays)} onChange={(v) => setAgingDays(Number(v))} options={BATAS_HARI} />}>
          <ResponsiveTable testId="umur-stok" rows={stok.pageRows} rowKey="kunci" what="stok" loading={loading && !aging}
            empty={`Tidak ada stok yang diam ${agingDays} hari atau lebih.`}
            columns={[
              { key: "product_name", header: "Produk", mobile: "title", render: (x) => <span className="font-semibold" title={x.product_missing ? "Saldo stok tanpa data produk, perlu dibereskan" : x.product_name}>{x.product_name}</span> },
              { key: "warehouse_name", header: "Gudang", mobile: "subtitle", render: (x) => x.warehouse_name || x.warehouse_city },
              { key: "on_hand_qty", header: "Stok fisik", align: "right", render: (x) => `${formatQty(x.on_hand_qty)} ${x.unit || ""}`.trim() },
              { key: "days_since_movement", header: "Diam", align: "right", mobile: "badge", render: diam },
              { key: "estimated_value", header: "Nilai jual", align: "right", mobile: "amount", render: (x) => (x.product_missing ? null : formatCurrency(x.estimated_value || 0)) },
              { key: "sku", header: "SKU" },
            ]}
            footer={(aging || []).length > 10 && <PaginationBar {...stok.pager} label="stok" testId="umur-stok-pager"
            exportConfig={{ columns: CSV_DIAM, rows: stok.pageRows, fetchAll: async () => stok.shown, filename: "stok-diam" }} />} />
        </Kotak>
      </div>
    </div>
  );
}
