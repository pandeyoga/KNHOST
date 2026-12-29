/**
 * orderListParts — definisi tahap (tab status) & kolom daftar Pesanan Penjualan (fase 3 · P3, D-17 + L-04).
 *
 * D-17 (keputusan pemilik): SATU kontrol saringan status = dropdown tahap (hitungan + nilai Rp per tahap); dropdown
 * "Sub-status" hanya memuat status rinci tahap aktif. Kolom dipakai `ResponsiveTable` (tabel di komputer, kartu di HP).
 */
import { formatCurrency, formatDateShort } from "../../utils/formatters";
// Keputusan pemilik K-03 (26 Okt) — "Total" dokumen = termasuk PPN; DPP (harga sebelum PPN) = rincian.
import { docDpp, docGrandTotal, docPpn } from "../../utils/taxBreakdown";
import PaymentBadge from "../../components/PaymentBadge";
import EntityBadge from "../../components/EntityBadge";
import { kabarQcPesanan } from "../../components/QcStatusBadge";
import { StagePill, SubStatusChips } from "../../components/SoStatusBadges";
import { formatQtyByUnit } from "../../utils/qtyByUnit";
import { labelAlasan, subStatusLabel } from "../../utils/soStatus";
import { sumRolls } from "../../utils/qtyDualCsv";
import { hasPartialBackorder, isBackorderSo, visibleSubs } from "./soStatusView";
import { TandaKirim, bertandaKirim } from "./kiriman/PosisiPesanan";

/** Tahap = tab status. `statuses` = status server di tahap itu (multi-status dikirim berkoma). */
export const ORDER_STAGES = [
  { key: "all", label: "Semua", testKey: "all", statTestId: "orders-stat-total", statuses: [] },
  { key: "reserved,waiting_approval,approved", label: "Dipesan", testKey: "reserved", statuses: ["reserved", "waiting_approval", "approved"] },
  { key: "waiting_stock", label: "Pending", testKey: "waiting_stock", statuses: ["waiting_stock"] },
  { key: "confirmed,partially_picked,picked", label: "Diproses", testKey: "confirmed", statuses: ["confirmed", "partially_picked", "picked"] },
  { key: "partially_shipped,shipped,dispatched", label: "Dikirim", testKey: "shipped", statuses: ["partially_shipped", "shipped", "dispatched"] },
  { key: "done", label: "Selesai", testKey: "done", statuses: ["done"] },
  { key: "cancelled,expired", label: "Dibatalkan", testKey: "cancelled", statuses: ["cancelled", "expired"] },
];

// Audit UI 24 Okt (004) — pesan daftar kosong dulu menulis kode saringan mentah; kini label tahap / status rinci.
export const STATUS_FILTER_LABEL = {
  "reserved,waiting_approval,approved": "Dipesan",
  waiting_stock: "Pending",
  "confirmed,partially_picked,picked": "Diproses",
  "partially_shipped,shipped,dispatched": "Dikirim",
  done: "Selesai",
  "cancelled,expired": "Dibatalkan / Kedaluwarsa",
  waiting_approval: "Menunggu Persetujuan",
  reserved: "Dipesan",
  approved: "Disetujui",
  confirmed: "Terkonfirmasi (Ditahan)",
  partially_picked: "Sebagian Diambil",
  picked: "Sudah Diambil (Siap)",
  partially_shipped: "Sebagian Dikirim",
  shipped: "Dikirim",
  dispatched: "Terkirim (lama)",
  cancelled: "Dibatalkan",
  expired: "Kedaluwarsa",
};

/** Opsi dropdown "Sub-status" untuk tahap aktif (kosong bila tahap hanya satu status). */
export function subStatusOptions(stageKey, byStatus = {}) {
  const st = ORDER_STAGES.find((s) => s.key === stageKey);
  if (!st || st.statuses.length < 2) return [];
  const cnt = (k) => Number(byStatus[k]?.count || 0);
  return [
    { value: "", label: `Semua sub-status ${st.label} (${st.statuses.reduce((n, k) => n + cnt(k), 0)})` },
    ...st.statuses.map((k) => ({ value: k, label: `${STATUS_FILTER_LABEL[k] || k} (${cnt(k)})` })),
  ];
}

/**
 * Kolom daftar pesanan (rancangan Des 2026): satu baris teks per pesanan, angka rata kanan, satu lencana (tahap) dengan alasannya
 * sebagai teks di samping. `semuaPt` → kolom PT hanya saat melihat lebih dari satu PT. Testid lama baris/sel dipertahankan.
 */
export function orderColumns({ semuaPt = false } = {}) {
  return [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (order) => (
      <span data-testid={`order-number-${order.id}`} className="font-bold text-kn-action">{order.number}</span>
    ) },
    semuaPt && { key: "entity", header: "PT", mobile: "hidden", render: (order) => <EntityBadge entityId={order.entity_id} /> },
    { key: "customer", header: "Pelanggan", mobile: "title", lebar: 220, value: (order) => order.customer_name,
      render: (order) => (
        <span data-testid={`order-customer-${order.id}`} title={order.customer_name}>
          {order.customer_name}
          {order.has_sample && <span data-testid={`order-sample-chip-${order.id}`} className="ml-1.5 text-kn-text-2">(ada sample)</span>}
        </span>
      ) },
    { key: "qty", header: "Jumlah", align: "right", mobile: "hidden", render: (order) => {
      const jumlah = formatQtyByUnit((order.items || []).map((it) => ({ ...it, roll_lines: [], qty_rolls: 0 })), " + ");
      return <span data-testid={`order-qty-${order.id}`} title={`${(order.items || []).length} barang · ${formatQtyByUnit(order.items || [])}`}>{jumlah}</span>;
    } },
    { key: "rolls", header: "Roll", align: "right", mobile: "hidden", value: (order) => sumRolls(order.items) },
    { key: "total", header: <span data-testid="orders-col-total" title="Total dokumen termasuk PPN, sesudah diskon. Harga sebelum PPN (DPP) ada di rincian pesanan.">Total + PPN</span>,
      align: "right", mobile: "amount", render: (order) => {
        const dpp = docPpn(order) > 0 ? `DPP ${formatCurrency(docDpp(order))}` : "";
        return (
          <span title={dpp || undefined}>
            <b data-testid={`order-total-${order.id}`}>{formatCurrency(docGrandTotal(order))}</b>
            {dpp && <span className="sr-only" data-testid={`order-dpp-${order.id}`}>{dpp}</span>}
          </span>
        );
      } },
    { key: "payment", header: "Pembayaran", mobile: "hidden", render: (order) => <PaymentBadge order={order} teks testId={`order-payment-${order.id}`} /> },
    { key: "date", header: "Tanggal", align: "right", mobile: "subtitle", render: (order) => (
      <span className="text-kn-text-2" data-testid={`order-date-${order.id}`}>{formatDateShort(order.created_at)}</span>
    ) },
    // R5 — Pending = status Menunggu stok; sisa di tahap lain = "Sebagian Pending" (dari alasan tahap).
    { key: "stage", header: "Tahap", mobile: "badge", lebar: 250, render: (order) => {
      const alasan = visibleSubs(order);
      const sebagian = hasPartialBackorder(order) && !alasan.includes("sebagian_menunggu_stok") && !alasan.includes("menunggu_stok");
      const qc = kabarQcPesanan(order);   // GQ-1 — barangnya menunggu hasil QC
      return (
        <span title={[...alasan.map((k) => labelAlasan(order, k)), sebagian && subStatusLabel("sebagian_menunggu_stok"), qc?.teks].filter(Boolean).join(" · ") || undefined}>
          <StagePill order={order} testId={`order-status-${order.id}`} />
          <TandaKirim singkat posisi={order.posisi} testId={`order-kirim-${order.id}`} />
          {/* Yang menahan pesanan disebut dulu: kolomnya satu baris, jadi keterangan biasa yang terpotong bila tidak muat. */}
          {qc && <span data-testid={`order-qc-${order.id}`} className={`ml-1.5 text-fs-12 ${qc.kelas}`}>{qc.singkat}</span>}
          {sebagian && <span data-testid={`order-partial-stock-chip-${order.id}`} className="ml-1.5 text-fs-12 text-kn-warning-text">{subStatusLabel("sebagian_menunggu_stok")}</span>}
          {/* R5 — "Pending (menunggu barang)" hanya untuk status Menunggu stok. */}
          <span data-testid={isBackorderSo(order) ? `order-backorder-chip-${order.id}` : undefined}>
            <SubStatusChips order={order} subs={bertandaKirim(order.posisi) ? alasan.filter((k) => k !== "sebagian_dikirim") : alasan} testIdPrefix={`order-row-substatus-${order.id}`} sebaris />
          </span>
        </span>
      );
    } },
  ];
}
