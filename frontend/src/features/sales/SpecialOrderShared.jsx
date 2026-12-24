/** Shared helpers & components for the Special Order feature. */
import { CheckCircle2, Clock, Package, XCircle } from "lucide-react";
import StatusBadge from "../../components/StatusBadge";
import { LEGACY_TONE } from "../../utils/statusVocab";
import { formatDate, formatDateTime, formatQty } from "../../utils/formatters";

export function fmtNum(n, d = 0) {
  return new Intl.NumberFormat("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d }).format(n || 0);
}

// 23 Okt — tanggal/jam baku WIB (dulu zona perangkat, tanpa keterangan zona).
export const fmtDate = formatDateTime;

// Tanggal saja (tanpa jam) — untuk tenggat/perkiraan kirim.
export const fmtDay = formatDate;

// Label status dokumen tertaut (PR/PO/SO/permintaan desain) — jangan tampilkan kode mentah.
const DOC_STATUS = {
  draft: "Draf", submitted: "Diajukan", pending_approval: "Menunggu persetujuan", approved: "Disetujui",
  rejected: "Ditolak", converted: "Jadi PO", partially_received: "Diterima sebagian", received: "Diterima",
  closed: "Ditutup", cancelled: "Dibatalkan", sent: "Terkirim", confirmed: "Terkonfirmasi",
  assigned: "Ditugaskan", in_progress: "Dikerjakan", revision: "Minta revisi", done: "Selesai",
  shipped: "Dikirim", delivered: "Diterima pelanggan", ready: "Siap", in_production: "Produksi",
  pending: "Belum diterima", partial: "Diterima sebagian", completed: "Diterima lengkap",   // status PO
  partially_shipped: "Dikirim sebagian", partially_picked: "Diambil sebagian", picked: "Sudah diambil",
  waiting_stock: "Pending (menunggu barang)", reserved: "Dipesan", waiting_approval: "Menunggu persetujuan",
};
export const docStatus = (s) => DOC_STATUS[s] || (s ? String(s).replace(/_/g, " ") : "—");

export const STATUS_STYLE = {
  draft:             { cls: "pill-muted",   label: "Draf", icon: Clock },
  pending_approval:  { cls: "pill-warning", label: "Menunggu persetujuan", icon: Clock },
  confirmed:         { cls: "pill-info",    label: "Terkonfirmasi", icon: CheckCircle2 },
  in_production:     { cls: "pill-purple",  label: "Dalam produksi", icon: Package },
  ready:             { cls: "pill-success", label: "Siap", icon: CheckCircle2 },
  shipped:           { cls: "pill-info", label: "Dikirim", icon: Package },
  done:              { cls: "pill-success", label: "Selesai", icon: CheckCircle2 },
  cancelled:         { cls: "pill-danger",  label: "Dibatalkan", icon: XCircle },
  rejected:          { cls: "pill-danger",  label: "Ditolak", icon: XCircle },
};

// 23 Okt — fase OD terstruktur (lini masa). Status teknis "confirmed" berlaku sejak OD disetujui, padahal
// pesanan masih di tahap desain/sample → kepala halaman menulis "Terkonfirmasi" sementara lini masa menulis
// "Desain berjalan". Lencana kini mengikuti fase bila fase lebih rinci daripada status.
const PHASE_STYLE = {
  design: { cls: "pill-info", label: "Desain berjalan", icon: Clock },
  sampling: { cls: "pill-info", label: "Sampling berjalan", icon: Clock },
  sample_ready: { cls: "pill-info", label: "Sample siap", icon: CheckCircle2 },
  customer_review: { cls: "pill-warning", label: "Menunggu ACC pelanggan", icon: Clock },
  pricing: { cls: "pill-warning", label: "Harga final", icon: Clock },
  approved: { cls: "pill-info", label: "Disetujui", icon: CheckCircle2 },
  development: { cls: "pill-info", label: "Desain & sample", icon: Clock },
  partially_shipped: { cls: "pill-warning", label: "Dikirim sebagian", icon: Package },
};

/** Fase tampilan OD: dari `chain.phase` (rincian) atau diturunkan ringan dari field daftar (tanpa chain). */
export function odPhaseOf(o) {
  // G1-H (X1-07) — sebagian barangnya sudah dikirim: status tetap "Siap"/"Dalam Produksi", lencananya "Dikirim sebagian".
  if (o?.shipping_progress && ["in_production", "ready"].includes(o.status)) return "partially_shipped";
  if (o?.chain?.phase) return o.chain.phase;
  if (o?.status !== "confirmed" || !(o?.request_types || []).length || (o?.pricing || {}).locked) return "";
  return o.customer_decision === "acc" ? "pricing" : "development";
}
export const PHASE_LABEL = Object.fromEntries(Object.entries(PHASE_STYLE).map(([k, v]) => [k, v.label]));

/** Fase mengganti label status: selama "Terkonfirmasi" (desain/sample/harga) dan saat baru sebagian terkirim. */
export const phaseLabelOf = (status, phase) => (status === "confirmed" || phase === "partially_shipped" ? PHASE_LABEL[phase] : undefined);

// Pilihan saringan tahap daftar (komputer & HP); jumlahnya = isi daftarnya (`GET /special-orders` → `by_status`).
// 23 Okt — status "confirmed" berlaku sejak pesanan disetujui (desain/sample/harga masih berjalan; lencana baris menyebut
// fasenya) → pilihannya berlabel "Disetujui", bukan "Terkonfirmasi" yang terbaca seolah harga sudah final.
const TAHAP = [["draft"], ["pending_approval"], ["confirmed", "Disetujui"], ["in_production", "Produksi"], ["ready"],
  ["partially_shipped", PHASE_LABEL.partially_shipped], ["shipped"], ["done"]].map(([value, label]) => ({ value, label: label || STATUS_STYLE[value].label }));
export const tahapOptions = (stats = {}) => [
  { value: "", label: `Semua tahap (${Object.values(stats).reduce((n, v) => n + (v.count || 0), 0)})` },
  ...TAHAP.map((t) => ({ value: t.value, label: `${t.label} (${stats[t.value]?.count || 0})` }))];

/** Nilai yang berlaku sekarang, dihitung server (`nilai`): sesudah menjadi pesanan penjualan sama dengan tagihannya. Layar tidak
 *  menghitungnya sendiri; hanya data yang belum membawanya (mis. baru dibuat) yang memakai nilai awalnya. */
export const nilaiPesanan = (order) => order?.nilai?.grand_total ?? order?.total_amount ?? 0;
/** Barang beserta jumlah dan nilainya sekarang. `batal` = ikutkan yang batal (bertanda, nilainya nol). */
export const barisPesanan = (order, { batal = false } = {}) => (order?.nilai?.baris
  || (order?.items || []).map((i) => ({ ...i, item_id: i.id, status: i.status === "cancelled" ? "batal" : "aktif" }))).filter((b) => batal || b.status !== "batal");

/** Keterangan sisa yang ditutup: "Ditutup, kurang 13,36 yard" ("" = tidak ada sisa yang ditutup). */
export const sisaDitutup = (order) => {
  const c = order?.closed_short;
  return c ? `Ditutup, kurang ${`${formatQty(c.qty)} ${c.unit || ""}`.trim()}` : "";
};

/** Jumlah terkirim & sisa pesanan khusus yang baru sebagian dikirim, dan sisa yang sudah ditutup (komputer & HP). */
export function PartialShipping({ order, className = "text-fs-12" }) {
  const p = odPhaseOf(order) === "partially_shipped" ? order.shipping_progress : null;
  const tutup = sisaDitutup(order);
  if (!p && !tutup) return null;
  return (
    <>
      {p && <p className={`mt-1 font-semibold text-[color:var(--kn-warning-text)] ${className}`} data-testid="od-shipping-partial">
        Dikirim sebagian: {formatQty(p.shipped_qty)} dari {formatQty(p.total_qty)} {p.unit}. Sisa {formatQty(p.remaining_qty)} {p.unit} belum dikirim.
      </p>}
      {tutup && <p className={`mt-1 font-semibold text-[color:var(--kn-warning-text)] ${className}`} data-testid="od-shipping-closed">
        {tutup}.{order.closed_short.reason ? ` Alasan: ${order.closed_short.reason}` : ""}
      </p>}
    </>
  );
}

const gaya = (status, phase) => (phaseLabelOf(status, phase) && PHASE_STYLE[phase]) || STATUS_STYLE[status];
/** Nama tahap satu pesanan (lencana, unduhan). */
export const labelTahapPesanan = (o) => gaya(o?.status, odPhaseOf(o))?.label || docStatus(o?.status);

/** Lencana tahap pesanan khusus; komputer dan HP sama. */
export function StatusPill({ status, phase, testId = `so-status-pill-${status}` }) {
  const s = gaya(status, phase);
  return <StatusBadge status={status} label={s?.label || docStatus(status)} tone={LEGACY_TONE[s?.cls]} testId={testId} />;
}
