/**
 * AdminHome — beranda pemilik: satu baris empat kartu angka, lalu pekerjaan yang menunggu keputusan, lalu rincian (keuangan,
 * sales, tagihan lewat tempo, stok yang perlu dipesan lagi).
 *  - Jumlah persetujuan, jenisnya, dan papan dokumennya berasal dari satu hitungan server, sama dengan Pusat Persetujuan.
 *  - B5: gagal memuat tidak pernah tampil sebagai kabar baik; papan menulis "tidak bisa dibaca".
 *  - "Stok rendah" = definisi tunggal (`low_stock`, K-04); kotak "Stok perlu dipesan lagi" = di bawah titik pesan ulang
 *    (`reorder`). Server lama tanpa `reorder` mengirim daftarnya di `low_stock`.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Banknote, Clock, PackageX, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import MetricRow from "../../components/MetricRow";
import OpeningCostBanner from "../../components/OpeningCostBanner";
import PeriodUnlockCard from "../../components/PeriodUnlockCard";
import ResponsiveTable from "../../components/ResponsiveTable";
import { selectWaitingBoards } from "../../config/waitingBoards";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { queueLink } from "../approvals/inboxTabs";
import FinanceHomeCard from "./FinanceHomeCard";   // MN-T2 — satu kartu Keuangan (angka = Beranda Keuangan › Posisi)
import HomeWaitingBoards from "./HomeWaitingBoards";
import JenisMenunggu from "./JenisMenunggu";
import { Kotak, angka } from "../../components/Kotak";

const KOLOM_SALES = [
  { key: "sales_name", header: "Sales", mobile: "title", lebar: 220 },
  { key: "orders_count", header: "Pesanan", align: "right", render: (r) => formatQty(r.orders_count || 0) },
  { key: "collection_rate", header: "Tertagih", align: "right", render: (r) => `${formatQty(Math.round((r.collection_rate || 0) * 1000) / 10)}%` },
  { key: "total_sales", header: "Nilai pesanan", align: "right", mobile: "amount", render: (r) => <span className="font-semibold">{formatCurrency(r.total_sales || 0)}</span> },
];
const KOLOM_TEMPO = [
  { key: "sales_name", header: "Sales", mobile: "title", lebar: 200 },
  { key: "overdue_customers", header: "Pelanggan telat", align: "right", render: (o) => (o.overdue_customers ? formatQty(o.overdue_customers) : null) },
  { key: "ar_outstanding", header: "Belum lunas", align: "right", render: (o) => formatCurrency(o.ar_outstanding || 0) },
  { key: "overdue_amount", header: "Lewat tempo", align: "right", mobile: "amount",
    render: (o) => <span className="font-semibold text-kn-danger-text">{formatCurrency(o.overdue_amount || 0)}</span> },
];
const KOLOM_STOK = [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 360, render: (it) => it.product_name || it.name },
  { key: "sku", header: "Kode", mobile: "subtitle", lebar: 160 },
  // FIX-2 (B3a STK-2) — `available` = roll siap jual dikurangi yang dipesan, ditahan QC, dan cadangan makloon (bukan stok fisik).
  { key: "available", header: "Tersedia", align: "right",
    render: (it, i) => <span data-testid={`admin-home-stock-available-${it.product_id || i}`}
      title="Roll siap jual dikurangi yang dipesan, ditahan QC, dan cadangan makloon">{`${formatQty(it.available ?? it.available_qty ?? 0)} ${it.unit || ""}`.trim()}</span> },
  { key: "reorder_point", header: "Titik pesan ulang", align: "right", render: (it) => `${formatQty(it.reorder_point ?? 0)} ${it.unit || ""}`.trim() },
];

export default function AdminHome({ token, selectedEntity = "all", onNavigate }) {
  const nav = useAppNav();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);
  const [stok, setStok] = useState(null);   // G5-D — null = masih dihitung
  const [galatStok, setGalatStok] = useState("");

  const urutan = useRef(0);   // jawaban PT sebelumnya yang datang terlambat diabaikan

  const load = useCallback(async () => {
    const ke = ++urutan.current;
    setLoading(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      const minta = (bagian) => axios.get(`${API}/home/admin`, { headers: { Authorization: `Bearer ${token}` }, params: { ...params, bagian } });
      const res = await minta("utama");
      if (ke !== urutan.current) return;
      setData(res.data);
      setError("");
      setLoading(false);
      // G5-D — stok rendah dan saran pesan ulang menghitung semua barang, jadi menyusul sesudah angka utama tampil.
      await minta("stok").then((r) => { if (ke === urutan.current) { setStok(r.data || {}); setGalatStok(""); } })
        .catch((e) => { if (ke === urutan.current) setGalatStok(apiErrorText(e, "Angka stok belum bisa dimuat. Coba lagi.")); });
    } catch (e) {
      setError(apiErrorText(e, "Beranda gagal dimuat. Coba lagi."));
    } finally {
      setLoading(false);
    }
  }, [token, selectedEntity]);
  useEffect(() => {
    setStok(null);   // PT lain: angka stok PT sebelumnya tidak ikut tampil
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  const sales = data?.sales || {};
  const lowStock = stok?.low_stock || {};
  // Server mengirim yang paling mendesak saja (`items`) beserta jumlah seluruhnya (`count`).
  const papanStok = stok?.reorder || (lowStock.label === undefined ? lowStock : {});
  const reorder = papanStok.items || [];
  const overdue = (data?.top_overdue || []).filter((o) => o.overdue_amount > 0);
  const memuat = loading && !data;
  const memuatStok = !stok && !galatStok && !error;
  // `error` ikut dihitung: saat muat ulang GAGAL, `data` masih isi lama, jadi papan akan menampilkan angka basi.
  const boardsUnreadable = !loading && (!data || !!error);
  const boards = selectWaitingBoards(data, boardsUnreadable);
  // C2 — mode semua PT: baris papan menyebut badan usahanya.
  const showEntity = !selectedEntity || selectedEntity === "all";
  const approvalItems = data?.approvals?.items || [];
  // D-06 — jenis membuka Pusat Persetujuan di jenis itu (bila daftarnya ada di sana), selain itu layar kerjanya.
  const openQueue = (q) => {
    const link = queueLink(q, nav.canOpen);
    if (link.preset) nav.go(link.view, { preset: link.preset });
    else if (onNavigate && link.view) onNavigate(link.view);
  };
  const terbanyak = approvalItems.slice().sort((a, b) => b.count - a.count)[0] || null;
  // PK-44 (IA-11) — kartu angka membuka layar sumbernya + bilah "Kembali ke Beranda" (`preset.from`).
  const tujuan = (...views) => {
    const view = views.find((v) => nav.canOpen(v));
    return view ? () => nav.go(view, { preset: { from: { view: "admin-home" } } }) : undefined;
  };

  return (
    <div data-testid="admin-home" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="admin-home-error" />
      <ErrorNotice message={galatStok} onRetry={load} onDismiss={() => setGalatStok("")} testId="admin-home-stock-error" />

      <MetricRow testId="admin-home-kpis" items={[
        { label: "Pesanan hari ini", value: angka(memuat, formatCurrency(sales.today || 0)), hint: memuat ? "" : `${sales.today_orders || 0} pesanan, tanpa PPN`,
          icon: Banknote, onClick: tujuan("sales-dashboard", "orders"), testId: "kpi-penjualan-hari-ini" },
        { label: "Pesanan bulan ini", value: angka(memuat, formatCurrency(sales.mtd || 0)), hint: "Sejak tanggal 1, tanpa PPN dan pesanan batal", icon: TrendingUp,
          onClick: tujuan("sales-dashboard", "orders"), testId: "kpi-penjualan-bulan-ini" },
        { label: "Persetujuan menunggu", value: angka(memuat, boardsUnreadable ? "—" : String(data?.approvals_pending ?? "—")),
          hint: memuat ? "" : boardsUnreadable ? "Tidak bisa dibaca, coba muat ulang" : terbanyak
            ? `Terbanyak: ${terbanyak.label.replace(" menunggu ACC", "")} (${terbanyak.count})` : "Tidak ada yang menunggu",
          icon: Clock, onClick: () => onNavigate?.("approval-inbox"), testId: "kpi-persetujuan-menunggu" },
        { label: "Stok rendah", value: angka(memuatStok, String(lowStock.count ?? "—")),
          hint: lowStock.threshold ? `Produk per PT, tersedia < ${lowStock.threshold}` : "Perlu dipesan lagi", icon: PackageX,
          onClick: nav.canOpen("inventory-board") ? () => nav.go("inventory-board", { preset: { saring: "menipis" } }) : undefined, testId: "kpi-stok-rendah" },
      ]} />

      <OpeningCostBanner onNavigate={onNavigate} selectedEntity={selectedEntity} />

      <JenisMenunggu testId="admin-home-approval-backlog" rowTestId="admin-home-approval" gotoTestId="admin-home-goto-approval-inbox"
        listTestId="admin-home-approval-chips" items={approvalItems} total={data?.approvals_pending || 0} memuat={memuat}
        gagal={boardsUnreadable} onCoba={load} onBuka={openQueue} onSemua={() => onNavigate?.("approval-inbox")} />

      {/* Papan dokumen yang paling mahal bila tertunda, urut paling lama menunggu; barisnya membuka dokumennya (D-07/D-28). */}
      <HomeWaitingBoards boards={boards} loading={memuat} unreadable={boardsUnreadable}
        onRetry={load} onActed={load} onNavigate={onNavigate}
        entityId={selectedEntity} showEntity={showEntity} className="grid gap-3"
        ids={(b) => (b.key === "special_order"
          ? { testIdBase: "admin-home-special-orders", rowTestIdBase: "admin-home-special-order", gotoTestId: "admin-home-goto-special-orders" }
          : { testIdBase: `admin-home-board-${b.key}`, rowTestIdBase: `admin-home-board-${b.key}-row` })} />

      <FinanceHomeCard selectedEntity={selectedEntity} onNavigate={onNavigate} testId="admin-home-finance" />

      <div className="grid items-start gap-3 xl:grid-cols-2">
        <Kotak judul="Sales teratas bulan ini" testId="admin-home-leaderboard">
          <ResponsiveTable testId="admin-home-leaderboard-table" columns={KOLOM_SALES} rows={data?.leaderboard_top || []} what="sales"
            rowKey={(r, i) => r.sales_id || i} loading={memuat} empty="Belum ada pesanan bulan ini." />
          {/* KM-T5 — angka & keterangannya dari server (`incentive_payout_label`): Lembar Insentif = belum dibayar; PT lain = estimasi. */}
          {data && (
            <p className="mt-2 text-fs-13 text-kn-text-2" data-testid="kpi-insentif-sales">
              Insentif sales <b className="tabular-nums text-kn-text">{formatCurrency(data.incentive_payout || 0)}</b> ({data.incentive_payout_label || "estimasi bulan ini"})
            </p>
          )}
        </Kotak>
        <Kotak judul="Tagihan lewat tempo per sales" testId="admin-home-overdue"
          bantuan="Semua pelanggan, angkanya sama dengan layar Piutang. Pelanggan tanpa sales digabung di baris Tanpa sales.">
          <ResponsiveTable testId="admin-home-overdue-table" columns={KOLOM_TEMPO} rows={overdue} what="tagihan"
            rowKey={(o, i) => o.sales_id || `none-${i}`} rowTestId={(o) => `admin-home-overdue-row-${o.sales_id || "none"}`}
            loading={memuat} onRowClick={onNavigate ? () => onNavigate("ar-aging") : undefined} empty="Tidak ada tagihan lewat tempo." />
        </Kotak>
      </div>

      <Kotak judul="Stok perlu dipesan lagi" jumlah={memuatStok || !stok ? undefined : papanStok.count ?? reorder.length} testId="admin-home-lowstock"
        bantuan="Barang yang tersedianya di bawah titik pesan ulang; di sini yang paling mendesak saja."
        buka={{ label: "Buka saran pesan ulang", onClick: () => onNavigate?.("reorder"), testId: "admin-home-goto-reorder" }}>
        <ResponsiveTable testId="admin-home-lowstock-table" columns={KOLOM_STOK} rows={reorder} what="barang"
          rowKey={(it, i) => it.product_id || i} loading={memuatStok} empty={stok ? "Semua stok di atas titik pesan ulang." : "Belum bisa dimuat."}
          footer={papanStok.count > reorder.length && <p className="pt-2 text-fs-13 text-kn-text-2">{reorder.length} yang paling mendesak dari {papanStok.count} barang.</p>} />
      </Kotak>

      <PeriodUnlockCard onNavigate={onNavigate} />
    </div>
  );
}
