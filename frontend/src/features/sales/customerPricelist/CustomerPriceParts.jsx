/**
 * Bagian layar Daftar Harga per Pelanggan (F1b): pita penjagaan harga dan kolom rantai harga per produk
 * (harga umum → harga PT → harga pelanggan → harga khusus → harga yang dipakai).
 */
import Button from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { sourceMeta } from "../../../hooks/useEffectivePrices";

/** Pita jujur: apakah penjagaan harga menyala, dan dasar batasnya apa. */
export function GuardBanner({ guard }) {
  if (!guard) return null;
  return (
    <div data-testid="cpl-guard-banner" className={`notice-bar ${guard.guard_on ? "info" : "warning"}`}>
      <span>{guard.guard_on
        ? <>Harga di bawah batas ({guard.basis_label}) menunggu persetujuan harga dulu sebelum berlaku.{Number(guard.tolerance_pct) > 0 && ` Selisih sampai ${formatQty(guard.tolerance_pct)}% masih boleh.`}</>
        : <><b>Penjagaan harga dimatikan</b> di Pengaturan. Harga di bawah {guard.basis_label} langsung berlaku tanpa persetujuan.</>}</span>
    </div>
  );
}

const NADA = { special_approval: "special", customer: "info", entity: "success", global: "neutral" };
const harga = (v) => (v == null || Number(v) === 0 ? <span className="text-kn-danger-text">Belum ada harga</span> : formatCurrency(v));

/** Kolom tabel harga per produk. Produk tanpa harga ditulis "Belum ada harga", bukan Rp 0. */
export const kolomHarga = ({ onOpenApprovals }) => [
  { key: "product_name", header: "Produk", wrap: true, mobile: "title", render: (r) => <b>{r.product_name}</b> },
  { key: "sku", header: "Kode", mobile: "subtitle" },
  { key: "category", header: "Kategori", priority: 3, render: (r) => r.category || "—" },
  { key: "base_unit", header: "Satuan", priority: 2 },
  { key: "global_price", header: "Harga umum", align: "right", priority: 1, render: (r) => harga(r.global_price) },
  { key: "entity_price", header: "Harga PT", align: "right", priority: 1, render: (r) => (r.entity_price != null ? formatCurrency(r.entity_price) : "Ikut umum") },
  { key: "customer_price", header: "Harga pelanggan", align: "right", render: (r) => (
    <span data-testid={`cpl-custprice-${r.product_id}`}>
      {r.customer_price != null ? formatCurrency(r.customer_price) : "Belum diatur"}
      {r.pending_price != null && <span className="block"><Button jenis="teks" kecil testId={`cpl-pending-${r.product_id}`} onClick={onOpenApprovals}>{r.pending_draf ? "Belum dikirim" : "Menunggu"} {formatCurrency(r.pending_price)}</Button></span>}
    </span>) },
  { key: "effective_price", header: "Harga yang dipakai", align: "right", mobile: "amount", render: (r) => (
    <span data-testid={`cpl-eff-${r.product_id}`}><b>{harga(r.effective_price)}</b>
      {r.ikut_versi > 0 && <span className="block text-fs-12 text-kn-text-2" data-testid={`cpl-ikut-${r.product_id}`}>ikut versi {r.ikut_versi}</span>}
      {r.special_price != null && r.min_quantity > 0 && <span className="block text-fs-12 text-kn-text-2">paling sedikit {formatQty(r.min_quantity)} {r.base_unit}</span>}
    </span>) },
  { key: "price_source", header: "Asal harga", mobile: "badge", render: (r) => (Number(r.effective_price) > 0
    ? <StatusBadge tone={NADA[r.price_source] || "neutral"} label={sourceMeta(r.price_source).label} testId={`cpl-source-${r.product_id}`} /> : "—") },
];
