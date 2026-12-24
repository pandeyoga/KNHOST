import { formatCurrency, formatDate, formatDateShort, formatDateTime, formatQty } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { sisaWaktu, teksBatas } from "../../utils/keepPending";
import StatusBadge from "../../components/StatusBadge";

/** Definisi kolom Keep & Pending: per barang, per pesanan, dan siapa saja di balik satu barang. */
const NADA = { danger: "font-semibold text-kn-danger-text", warning: "font-semibold text-kn-warning-text", "": "" };

export const Sisa = ({ r, testId }) => {
  const s = sisaWaktu(r);
  return <span data-testid={testId} title={teksBatas(r)} className={NADA[s.nada]}>{s.teks}{r.jenis_batas === "bayar" ? " (batas bayar)" : ""}</span>;
};
const jumlah = (n, unit) => `${formatQty(n)} ${unit || ""}`.trim();

const DARI = { po: "PO", interco: "Antar-PT", transfer: "Pindah gudang", makloon: "Makloon" };
/** Kedatangan yang dibagikan ke satu pesanan: "50 yard, PO-00012, 5 Jan". */
export const teksKedatangan = (o, unit) => [
  ...(o.kedatangan || []).map((a) => `${jumlah(a.qty, unit)} dari ${[DARI[a.source] || a.label, a.number].filter(Boolean).join(" ")}, ${a.eta ? formatDateShort(a.eta) : "tanggal belum diisi"}`),
  o.belum_terjadwal > 0 && `${jumlah(o.belum_terjadwal, unit)} belum ada kedatangan`,
].filter(Boolean).join("; ");

const JALUR = { interco: "Dari PT lain", reorder: "Permintaan beli", makloon: "Produksi makloon", wait: "Tunggu barang datang" };
/** Keputusan pemenuhan Admin Sales per pesanan: jenis, nomor dokumen, bahan makloonnya. */
export function Pemenuhan({ o, tp }) {
  if (!(o.supply || []).length) return <span className="text-kn-text-2" data-testid={`${tp}-pending-nosupply-${o.order_id}`}>Belum diputuskan</span>;
  return (
    <span className="block min-w-0">
      {o.supply.map((s, i) => (
        <span key={i} className="block" data-testid={`${tp}-pending-supply-${o.order_id}-${i}`}>
          {JALUR[s.mode] || s.mode}{s.po_number || s.ref_number ? ` ${s.po_number || s.ref_number}` : ""}{s.eta ? `, ${formatDate(s.eta)}` : ""}{s.note ? `. ${s.note}` : ""}
          {(s.makloon_orders || []).map((m) => (
            <span key={m.id} className="block text-fs-12 text-kn-text-2" data-testid={`${tp}-pending-mko-${m.id}`}>
              {m.number} ({docStatusLabel(m.status)}). Bahan {m.material_name}: {jumlah(m.material_reserved, m.material_unit)}
              {m.material_shortage > 0 ? `, kurang ${formatQty(m.material_shortage)}` : ""}{m.material_issued > 0 ? `, dikirim ke mitra ${formatQty(m.material_issued)}` : ""}
            </span>
          ))}
        </span>
      ))}
    </span>
  );
}

const namaBarang = (b) => (
  <span className="block min-w-0"><span className="font-semibold">{b.product_name}</span>
    <span className="block text-fs-12 font-normal text-kn-text-2">{[b.sku, b.color].filter(Boolean).join(", ")}</span></span>
);
const pesanan = (tp) => (r) => (
  <span className="block min-w-0"><span className="font-semibold text-kn-action" data-testid={`${tp}-nomor-${r.order_id}`}>{r.number}</span>
    <span className="block truncate text-fs-12 font-normal text-kn-text-2">{r.customer_name || "—"}</span></span>
);

// Kolom yang seluruhnya kosong tidak digambar: di HP ia hanya menjadi baris "—" di setiap kartu.
const bilaAda = (rows, ada, kolom) => ((rows || []).some(ada) ? [kolom] : []);
const banyakNama = (rows) => new Set((rows || []).map((r) => r.sales_name)).size > 1;

export const kolomKeepBarang = (rows) => [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 320, render: namaBarang },
  { key: "qty", header: "Ditahan", align: "right", mobile: "amount", render: (b) => jumlah(b.qty, b.unit) },
  { key: "so_count", header: "Untuk", align: "right", priority: 1, render: (b) => `${b.so_count} pesanan` },
  { key: "sejak", header: "Sejak", priority: 3, render: (b) => formatDateShort(b.orders.reduce((a, o) => (!a || o.sejak < a ? o.sejak : a), "")) },
  { key: "sampai", header: "Paling dekat habis", priority: 2, render: (b) => <Sisa r={b.orders[0]} /> },
  ...bilaAda(rows, (b) => b.qty_jalan > 0, { key: "qty_jalan", header: "Pesanan yang sudah jalan", align: "right", priority: 4,
    render: (b) => (b.qty_jalan > 0 ? jumlah(b.qty_jalan, b.unit) : "—") }),
];

export const kolomPendingBarang = () => [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 320, render: namaBarang },
  { key: "short_qty", header: "Ditunggu", align: "right", mobile: "amount", render: (b) => jumlah(b.short_qty, b.unit) },
  { key: "so_count", header: "Untuk", align: "right", priority: 1, render: (b) => `${b.so_count} pesanan` },
  { key: "eta", header: "Kedatangan terdekat", priority: 2, render: (b) => (b.eta ? formatDate(b.eta) : "Belum ada") },
  { key: "belum_terjadwal", header: "Belum ada kedatangan", align: "right", priority: 3, render: (b) => (b.belum_terjadwal > 0 ? <span className="text-kn-warning-text">{jumlah(b.belum_terjadwal, b.unit)}</span> : "—") },
];

const isiBarang = (r) => (r.barang || []).map((b) => `${b.product_name}: ${[b.ditahan > 0 && `${jumlah(b.ditahan, b.unit)} ditahan`, b.kurang > 0 && `${jumlah(b.kurang, b.unit)} ditunggu`].filter(Boolean).join(", ")}`).join("; ");
const NILAI = { key: "grand_total", header: "Nilai", align: "right", mobile: "amount", render: (r) => formatCurrency(r.grand_total) };
const SALES = { key: "sales_name", header: "Sales", priority: 4 };
const STATUS = { key: "status", header: "Status pesanan", mobile: "badge", render: (r) => <StatusBadge domain="sales_order" status={r.status} /> };

const duaBaris = (atas, bawah) => <span className="block">{atas}<span className="block text-fs-12 font-normal text-kn-text-2">{bawah}</span></span>;
/** Kolom Sales hanya bila daftarnya memuat lebih dari satu sales; bagi sales sendiri kolom itu mengulang namanya. */
export const kolomPesanan = (keadaan, tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", lebar: 220, render: pesanan(tp) },
  { key: "barang", header: "Barang", priority: 1, mobileWrap: true, lebar: banyakNama(rows) ? 210 : 300, render: isiBarang },
  keadaan === "keep"
    ? { key: "sampai", header: "Ditahan sampai", priority: 2, render: (r) => duaBaris(<Sisa r={r} testId={`${tp}-sisa-${r.order_id}`} />, `sejak ${formatDateShort(r.sejak)}`) }
    : { key: "eta", header: "Perkiraan datang", priority: 2, render: (r) => duaBaris(r.eta ? formatDate(r.eta) : "Belum ada", `dipesan ${formatDateShort(r.created_at)}`) },
  ...(banyakNama(rows) ? [SALES] : []), STATUS,
];

export const kolomBelum = (tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", render: pesanan(tp) },
  { key: "age_days", header: "Umur", align: "right", priority: 1, render: (r) => (
    <span data-testid={`${tp}-umur-${r.order_id}`} className={r.overdue ? "font-semibold text-kn-danger-text" : ""}>{r.age_days > 0 ? `${r.age_days} hari` : "Hari ini"}{r.overdue ? ", lewat batas umur" : ""}</span>) },
  { key: "items_count", header: "Isi", align: "right", priority: 2, render: (r) => `${r.items_count} barang` },
  ...(banyakNama(rows) ? [SALES] : []), STATUS, NILAI,
];

/** Siapa saja di balik satu barang. */
export const kolomPemegang = (keadaan, unit, tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", render: pesanan(tp) },
  { key: "qty", header: keadaan === "keep" ? "Ditahan" : "Ditunggu", align: "right", mobile: "amount",
    render: (r) => jumlah(keadaan === "keep" ? r.qty : r.short_qty, unit) },
  ...(keadaan === "keep" ? [
    { key: "sejak", header: "Sejak", priority: 2, render: (r) => formatDateShort(r.sejak) },
    { key: "sampai", header: "Ditahan sampai", priority: 1, render: (r) => <Sisa r={r} /> },
    ...bilaAda(rows, (r) => r.di_jalan > 0, { key: "di_jalan", header: "Masih di jalan", align: "right", priority: 5,
      render: (r) => (r.di_jalan > 0 ? jumlah(r.di_jalan, unit) : "—") }),
  ] : [
    { key: "kedatangan", header: "Menunggu", priority: 1, wrap: true, mobileWrap: true, lebar: 260, render: (r) => teksKedatangan(r, unit) },
    { key: "supply", header: "Pemenuhan", priority: 2, wrap: true, mobileWrap: true, lebar: 240, render: (r) => <Pemenuhan o={r} tp={tp} /> },
  ]),
  ...(banyakNama(rows) ? [SALES] : []),
];

/** Kolom unduhan: satu baris per pesanan per barang, supaya jumlahnya bisa dijumlah. */
export const UNDUH_BARANG = [
  { key: "barang", header: "Barang" }, { key: "sku", header: "Kode" }, { key: "warna", header: "Warna" }, { key: "nomor", header: "Pesanan" },
  { key: "pelanggan", header: "Pelanggan" }, { key: "sales", header: "Sales" }, { key: "jumlah", header: "Jumlah" }, { key: "satuan", header: "Satuan" },
  { key: "sejak", header: "Sejak" }, { key: "ket", header: "Sampai / menunggu" },
];
export const barisUnduhBarang = (rows, keadaan) => rows.flatMap((b) => b.orders.map((o) => ({
  barang: b.product_name, sku: b.sku, warna: b.color, nomor: o.number, pelanggan: o.customer_name, sales: o.sales_name,
  jumlah: keadaan === "keep" ? o.qty : o.short_qty, satuan: b.unit, sejak: formatDateTime(o.sejak),
  ket: keadaan === "keep" ? teksBatas(o) : teksKedatangan(o, b.unit) })));
export const UNDUH_PESANAN = [
  { key: "nomor", header: "Pesanan" }, { key: "pelanggan", header: "Pelanggan" }, { key: "sales", header: "Sales" }, { key: "status", header: "Status" },
  { key: "isi", header: "Barang" }, { key: "umur", header: "Umur (hari)" }, { key: "ket", header: "Sampai / perkiraan datang" }, { key: "nilai", header: "Nilai" },
];
export const barisUnduhPesanan = (rows, keadaan) => rows.map((r) => ({
  nomor: r.number, pelanggan: r.customer_name, sales: r.sales_name, status: docStatusLabel(r.status), isi: isiBarang(r), umur: r.age_days,
  ket: keadaan === "pending" ? (r.eta ? formatDate(r.eta) : "Belum ada kedatangan") : teksBatas(r), nilai: r.grand_total }));
