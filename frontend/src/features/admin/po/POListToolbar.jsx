/**
 * POListToolbar — kartu angka + satu bilah saringan Pesanan Pembelian. Kartu dan pilihan status memakai kunci `PO_TABS` yang
 * sama, jadi angka di kartu selalu sama dengan isi daftarnya. Semua saringan dijawab server.
 */
import LineFilter from "../../../components/LineFilter";
import FilterSelect from "../../../components/FilterSelect";
import SaringHp from "../../../components/SaringHp";
import { ListToolbar, MetricRow, SearchInput } from "../../../components/ListPageParts";

export const PO_TABS = [
  { key: "", label: "Semua" },
  { key: "approval", label: "Menunggu persetujuan", statuses: "waiting_approval" },
  { key: "inbound", label: "Menunggu / proses terima", statuses: "pending,receiving,partial" },
  // Bukan status tersendiri: barangnya belum lengkap diterima dan tanggal janji pemasok sudah lewat (`?late=1`, dihitung server).
  { key: "late", label: "Telat datang", telat: true },
  { key: "done", label: "Selesai", statuses: "completed,closed_short" },
  { key: "closed", label: "Ditolak / batal", statuses: "rejected,cancelled" },
];
// Kunci = `?payment=` server.
const PAYMENT_OPTIONS = [
  { key: "", label: "Semua pembayaran" }, { key: "unpaid", label: "Belum dibayar" }, { key: "partial", label: "Dibayar sebagian" },
  { key: "paid", label: "Lunas" }, { key: "settled_by_return", label: "Lunas lewat retur" },
];
export const PAYMENT_KEYS = PAYMENT_OPTIONS.map((o) => o.key).filter(Boolean);
/** Tahap pengerjaan per lini (kunci = `?tahap=` server); dulu kartu di Papan PO per Lini. */
const TAHAP = [
  { key: "", label: "Semua tahap" }, { key: "belum", label: "Tahap belum mulai" }, { key: "berjalan", label: "Tahap berjalan" },
  { key: "selesai", label: "Semua tahap selesai" },
];
const PO_CARDS = [
  { key: "approval", label: "Menunggu persetujuan", testId: "po-metric-approval" },
  { key: "inbound", label: "Menunggu / proses terima", testId: "po-metric-inbound" },
  { key: "late", label: "Telat datang", testId: "po-metric-late" },
  { key: "done", label: "Selesai", testId: "po-metric-done" },
];

export default function POListToolbar({ counts, telat = 0, payCounts, total, statusTab, onStatusTab, paymentFilter, onPaymentFilter,
  tahap, onTahap, search, onSearch, lineFilter, onLineFilter, allowedLines, actions, onReset }) {
  const tabCount = (t) => (t.telat ? telat : t.statuses ? t.statuses.split(",").reduce((a, k) => a + (counts[k] || 0), 0) : 0);
  const totalCount = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <>
      <MetricRow testId="po-stats" items={PO_CARDS.map(({ key, label, testId }) => ({
        label, testId, value: tabCount(PO_TABS.find((t) => t.key === key)), active: statusTab === key,
        onClick: () => onStatusTab(statusTab === key ? "" : key),
      }))} />
      <ListToolbar testId="po-toolbar" count={`${total ?? 0} PO`} actions={actions}>
        <SearchInput testId="po-search" className="sm:!w-48" placeholder="Cari nomor, pemasok" value={search} onChange={onSearch} />
        <SaringHp testId="po-saring" aktif={[statusTab, paymentFilter, lineFilter, tahap].filter(Boolean).length} onReset={onReset}>
        <FilterSelect testId="po-status-filter" ariaLabel="Status" value={statusTab} onChange={(v) => onStatusTab(v || "")}
          options={PO_TABS.map((t) => ({ key: t.key, label: t.key ? t.label : "Semua status", count: t.key ? tabCount(t) : totalCount }))} />
        <FilterSelect testId="po-payment-filter" ariaLabel="Status bayar" value={paymentFilter} onChange={(v) => onPaymentFilter(v || "")}
          options={PAYMENT_OPTIONS.map((o) => (o.key ? { ...o, count: payCounts[o.key] || 0 } : o))} />
        <LineFilter value={lineFilter} onChange={onLineFilter} storageKey="purchase-orders" allowed={allowedLines} testId="po-line-filter" />
        <FilterSelect testId="po-tahap-filter" ariaLabel="Tahap" value={tahap} onChange={(v) => onTahap(v || "")} options={TAHAP} />
        </SaringHp>
      </ListToolbar>
    </>
  );
}
