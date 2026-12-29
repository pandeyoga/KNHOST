import { formatCurrency, formatDate, formatDateShort, formatDateTime, formatQty } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { sisaWaktu, teksBatas, teksTahan } from "../../utils/keepPending";
import StatusBadge from "../../components/StatusBadge";
import { teksKapan, teksPerkiraan } from "../../components/StokSales";
import { TEKS_TAHAP } from "../../utils/pasokan";

/** Definisi kolom Keep & Pending: per barang, per pesanan, dan siapa saja di balik satu barang. */
const NADA = { danger: "font-semibold text-kn-danger-text", warning: "font-semibold text-kn-warning-text", "": "" };

export const Sisa = ({ r, testId }) => {
  const s = sisaWaktu(r);
  return <span data-testid={testId} title={teksBatas(r)} className={NADA[s.nada]}>{s.teks}{r.jenis_batas === "bayar" ? " (batas bayar)" : ""}</span>;
};
const jumlah = (n, unit) => `${formatQty(n)} ${unit || ""}`.trim();

const DARI = { po: "PO", interco: "Antar-PT", transfer: "Pindah gudang", makloon: "Makloon" };
const LOT_LAIN = "di lot lain, menunggu persetujuan toko";
const TANPA_PASOKAN = "belum ada pasokannya";
const DILEPAS = "rollnya dilepas, belum dipesan ulang";   // PP-28 — stoknya bisa jadi masih ada, jadi bukan "perlu dibeli"
/** Dari mana barang yang ditunggu satu pesanan: terikat ke kedatangan, perkiraan menurut antrean, lot lain, atau belum ada. */
const asalBarang = (o, unit) => [
  ...(o.kedatangan || []).flatMap((a) => {
    const dok = [DARI[a.source] || a.label, a.number].filter(Boolean).join(" "), kapan = teksKapan(a), kira = Math.round((a.qty - a.terikat) * 100) / 100;
    return [a.terikat > 0 && { teks: `${jumlah(a.terikat, unit)} terikat ke ${dok}, ${kapan}` }, kira > 0 && { teks: `${jumlah(kira, unit)} perkiraan dari ${dok}, ${kapan}` }];
  }),
  o.ditahan_lot > 0 && { teks: `${jumlah(o.ditahan_lot, unit)} ${LOT_LAIN}` },
  o.dilepas > 0 && { teks: `${jumlah(o.dilepas, unit)} ${DILEPAS}` },
  o.belum_ada_pasokan > 0 && { teks: `${jumlah(o.belum_ada_pasokan, unit)} ${TANPA_PASOKAN}`, kosong: true },
].filter(Boolean);
export const teksKedatangan = (o, unit) => asalBarang(o, unit).map((a) => a.teks).join("; ");
const AsalBarang = ({ o, unit, tp }) => asalBarang(o, unit).map((a, i) => (
  <span key={i} data-testid={a.kosong ? `${tp}-tanpa-pasokan-${o.order_id}` : undefined} className={`block tabular-nums ${a.kosong ? "text-kn-danger-text" : ""}`}>{a.teks}</span>
));
/** "50 yard terikat, 20 yard perkiraan, 35 yard belum ada pasokannya" — jumlahnya sama dengan yang ditunggu. */
export const ringkasAsal = (b) => [[b.terikat, "terikat"], [b.perkiraan, "perkiraan"], [b.ditahan_lot, "di lot lain"], [b.dilepas, DILEPAS], [b.belum_ada_pasokan, TANPA_PASOKAN]]
  .filter(([n]) => n > 0).map(([n, kata]) => `${jumlah(n, b.unit)} ${kata}`).join(", ");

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
    <span className="block truncate text-fs-12 font-normal text-kn-text-2">{[b.sku, b.color].filter(Boolean).join(", ")}</span></span>
);
/** Nama sales ditulis di bawah pelanggan, hanya bila daftarnya memuat lebih dari satu sales (bagi sales sendiri mengulang namanya). */
const pesanan = (tp, rows) => { const banyak = new Set((rows || []).map((r) => r.sales_name)).size > 1; return (r) => (
  <span className="block min-w-0"><span className="font-semibold text-kn-action" data-testid={`${tp}-nomor-${r.order_id}`}>{r.number}</span>
    <span className="block truncate text-fs-12 font-normal text-kn-text-2">{r.customer_name || "—"}</span>
    {banyak && r.sales_name && <span className="block truncate text-fs-12 font-normal text-kn-text-2">Sales {r.sales_name}</span>}</span>
); };

// Kolom yang seluruhnya kosong tidak digambar: di HP ia hanya menjadi baris "—" di setiap kartu.
const bilaAda = (rows, ada, kolom) => ((rows || []).some(ada) ? [kolom] : []);

export const kolomKeepBarang = (rows) => [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 320, render: namaBarang },
  { key: "qty", header: "Ditahan", align: "right", mobile: "amount", render: (b) => jumlah(b.qty, b.unit) },
  { key: "so_count", header: "Untuk", align: "right", priority: 1, render: (b) => `${b.so_count} pesanan` },
  { key: "sejak", header: "Sejak", priority: 3, render: (b) => formatDateShort(b.orders.reduce((a, o) => (!a || o.sejak < a ? o.sejak : a), "")) },
  { key: "sampai", header: "Paling dekat habis", priority: 2, render: (b) => <Sisa r={b.orders[0]} /> },
  ...bilaAda(rows, (b) => b.qty_jalan > 0, { key: "qty_jalan", header: "Pesanan yang sudah jalan", align: "right", priority: 4,
    render: (b) => (b.qty_jalan > 0 ? jumlah(b.qty_jalan, b.unit) : "—") }),
];

const duaBaris = (atas, bawah) => <span className="block">{atas}{bawah && <span className="block text-fs-12 font-normal text-kn-text-2">{bawah}</span>}</span>;
const dariKedatangan = (b) => {
  const kira = b.perkiraan > 0 && `${jumlah(b.perkiraan, b.unit)} perkiraan`, kapan = teksPerkiraan(b.eta), dekat = TEKS_TAHAP[b.tahap] || (b.eta && (kapan.startsWith("terlambat") ? kapan : `terdekat ${kapan}`));
  if (!(b.terikat > 0)) return kira ? duaBaris(kira, dekat) : "Belum ada";
  return duaBaris(`${jumlah(b.terikat, b.unit)} terikat`, [kira, dekat].filter(Boolean).join(", "));
};

export const kolomPendingBarang = () => [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 300, render: namaBarang },
  { key: "short_qty", header: "Ditunggu", align: "right", mobile: "amount", render: (b) => jumlah(b.short_qty, b.unit) },
  { key: "so_count", header: "Untuk", align: "right", priority: 3, render: (b) => `${b.so_count} pesanan` },
  { key: "terikat", header: "Dari kedatangan", priority: 1, mobileWrap: true, render: dariKedatangan },
  { key: "belum_ada_pasokan", header: "Belum ada pasokan", align: "right", priority: 2, mobileWrap: true, render: (b) => duaBaris(
    b.belum_ada_pasokan > 0 ? <span className="font-semibold text-kn-danger-text">{jumlah(b.belum_ada_pasokan, b.unit)}</span> : "—",
    [b.dilepas > 0 && `${jumlah(b.dilepas, b.unit)} ${DILEPAS}`, b.ditahan_lot > 0 && `${jumlah(b.ditahan_lot, b.unit)} di lot lain`].filter(Boolean).join(", ")) },
];

const jumlahBarang = (b) => [b.ditahan > 0 && `${jumlah(b.ditahan, b.unit)} ditahan`, b.kurang > 0 && `${jumlah(b.kurang, b.unit)} ditunggu`].filter(Boolean).join(", ");
const tanpaPasokan = (b) => b.belum_ada_pasokan > 0 && `${jumlah(b.belum_ada_pasokan, b.unit)} ${TANPA_PASOKAN}`;
const lepasan = (b) => b.dilepas > 0 && `${jumlah(b.dilepas, b.unit)} ${DILEPAS}`;
const isiBarang = (r) => (r.barang || []).map((b) => `${b.product_name}: ${[jumlahBarang(b), lepasan(b), tanpaPasokan(b)].filter(Boolean).join(", ")}`).join("; ");
const TAMPIL = 2;   // lebih dari ini diringkas; lengkapnya di rincian pesanan dan unduhan
const IsiBarang = ({ r }) => (
  <span className="block min-w-0">
    {(r.barang || []).slice(0, TAMPIL).map((b) => (
      <span key={b.product_id} className="block"><span className="block truncate">{b.product_name}</span>
        <span className="block text-fs-12 text-kn-text-2">{jumlahBarang(b)}</span>
        {lepasan(b) && <span className="block text-fs-12 text-kn-text-2">{lepasan(b)}</span>}
        {tanpaPasokan(b) && <span className="block text-fs-12 text-kn-danger-text">{tanpaPasokan(b)}</span>}</span>
    ))}
    {(r.barang || []).length > TAMPIL && <span className="block text-fs-12 text-kn-text-2">dan {r.barang.length - TAMPIL} barang lain</span>}
  </span>
);
const NILAI = { key: "grand_total", header: "Nilai", align: "right", mobile: "amount", render: (r) => formatCurrency(r.grand_total) };
const STATUS = { key: "status", header: "Status pesanan", mobile: "badge", render: (r) => <StatusBadge domain="sales_order" status={r.status} /> };

export const kolomPesanan = (keadaan, tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", lebar: 220, render: pesanan(tp, rows) },
  { key: "barang", header: "Barang", priority: 1, wrap: true, mobileWrap: true, lebar: 240, render: (r) => <IsiBarang r={r} /> },
  keadaan === "keep"
    ? { key: "sampai", header: "Ditahan sampai", priority: 2, render: (r) => duaBaris(<Sisa r={r} testId={`${tp}-sisa-${r.order_id}`} />, teksTahan(r.tahan) || `sejak ${formatDateShort(r.sejak)}`) }
    : { key: "eta", header: "Perkiraan datang", priority: 2, render: (r) => duaBaris(TEKS_TAHAP[r.tahap] || (r.eta ? teksPerkiraan(r.eta) : "Belum ada"), [r.lengkap && r.lengkap !== r.eta && `lengkap ${formatDateShort(r.lengkap)}`, `dipesan ${formatDateShort(r.created_at)}`, teksTahan(r.tahan)].filter(Boolean).join(", ")) },
  STATUS,
];

export const kolomBelum = (tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", render: pesanan(tp, rows) },
  { key: "age_days", header: "Umur", align: "right", priority: 1, render: (r) => (
    <span data-testid={`${tp}-umur-${r.order_id}`} className={r.overdue ? "font-semibold text-kn-danger-text" : ""}>{r.age_days > 0 ? `${r.age_days} hari` : "Hari ini"}{r.overdue ? ", lewat batas umur" : ""}</span>) },
  { key: "items_count", header: "Isi", align: "right", priority: 2, render: (r) => `${r.items_count} barang` },
  STATUS, NILAI,
];

/** Siapa saja di balik satu barang. */
export const kolomPemegang = (keadaan, unit, tp, rows) => [
  { key: "number", header: "Pesanan", mobile: "title", render: pesanan(tp, rows) },
  { key: "qty", header: keadaan === "keep" ? "Ditahan" : "Ditunggu", align: "right", mobile: "amount",
    render: (r) => jumlah(keadaan === "keep" ? r.qty : r.short_qty, unit) },
  ...(keadaan === "keep" ? [
    { key: "sejak", header: "Sejak", priority: 2, render: (r) => formatDateShort(r.sejak) },
    { key: "sampai", header: "Ditahan sampai", priority: 1, render: (r) => duaBaris(<Sisa r={r} />, teksTahan(r.tahan)) },
    ...bilaAda(rows, (r) => r.di_jalan > 0, { key: "di_jalan", header: "Masih di jalan", align: "right", priority: 5,
      render: (r) => (r.di_jalan > 0 ? jumlah(r.di_jalan, unit) : "—") }),
  ] : [
    { key: "kedatangan", header: "Menunggu", priority: 1, wrap: true, mobileWrap: true, lebar: 260, render: (r) => <AsalBarang o={r} unit={unit} tp={tp} /> },
    { key: "supply", header: "Pemenuhan", priority: 2, wrap: true, mobileWrap: true, lebar: 240, render: (r) => <Pemenuhan o={r} tp={tp} /> },
  ]),
];

/** Kolom unduhan: satu baris per pesanan per barang, supaya jumlahnya bisa dijumlah. */
export const unduhBarang = (keadaan) => [
  { key: "barang", header: "Barang" }, { key: "sku", header: "Kode" }, { key: "warna", header: "Warna" }, { key: "nomor", header: "Pesanan" },
  { key: "pelanggan", header: "Pelanggan" }, { key: "sales", header: "Sales" }, { key: "jumlah", header: "Jumlah" }, { key: "satuan", header: "Satuan" },
  ...(keadaan === "pending" ? [{ key: "terikat", header: "Terikat ke kedatangan" }, { key: "perkiraan", header: "Perkiraan dari antrean" },
    { key: "lot_lain", header: "Di lot lain" }, { key: "dilepas", header: "Rollnya dilepas" }, { key: "belum_ada", header: "Belum ada pasokan" }] : []),
  { key: "sejak", header: "Sejak" }, { key: "ket", header: keadaan === "pending" ? "Menunggu" : "Ditahan sampai" },
];
const batasLengkap = (r) => [teksBatas(r), teksTahan(r.tahan)].filter(Boolean).join(", ");
export const barisUnduhBarang = (rows, keadaan) => rows.flatMap((b) => b.orders.map((o) => ({
  barang: b.product_name, sku: b.sku, warna: b.color, nomor: o.number, pelanggan: o.customer_name, sales: o.sales_name,
  jumlah: keadaan === "keep" ? o.qty : o.short_qty, satuan: b.unit, sejak: formatDateTime(o.sejak),
  terikat: o.terikat, perkiraan: o.perkiraan, lot_lain: o.ditahan_lot, dilepas: o.dilepas, belum_ada: o.belum_ada_pasokan,
  ket: keadaan === "keep" ? batasLengkap(o) : teksKedatangan(o, b.unit) })));
export const UNDUH_PESANAN = [
  { key: "nomor", header: "Pesanan" }, { key: "pelanggan", header: "Pelanggan" }, { key: "sales", header: "Sales" }, { key: "status", header: "Status" },
  { key: "isi", header: "Barang" }, { key: "umur", header: "Umur (hari)" }, { key: "ket", header: "Sampai / perkiraan datang" }, { key: "nilai", header: "Nilai" },
];
export const barisUnduhPesanan = (rows, keadaan) => rows.map((r) => ({
  nomor: r.number, pelanggan: r.customer_name, sales: r.sales_name, status: docStatusLabel(r.status), isi: isiBarang(r), umur: r.age_days,
  ket: keadaan === "pending" ? (TEKS_TAHAP[r.tahap] || (r.eta ? formatDate(r.eta) : "Belum ada kedatangan")) : batasLengkap(r), nilai: r.grand_total }));
