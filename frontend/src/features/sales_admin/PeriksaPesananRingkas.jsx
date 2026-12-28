/**
 * PeriksaPesananRingkas — isi "Periksa & lepas ke gudang" di panel Meja Admin Sales (rancangan T-08, disetujui 28 Des): data pesanan,
 * barang dan stoknya, lalu daftar periksa dalam satu pandangan. Datanya sama dengan jendela `VerifyOrderDialog`
 * (`GET /sales-orders/{id}/verification`); keadaan dan simpannya tetap milik dialog itu.
 */
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import HelpTip from "../../components/HelpTip";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate, formatDateTime, formatQty, isMasked } from "../../utils/formatters";
import { formatPhone } from "../../utils/text";
import { taxBreakdownRows } from "../../utils/taxBreakdown";
import { Blok, Pasangan } from "../desks/meja/bagianKerja";

const KOLOM = [
  { key: "barang", header: "Barang", mobile: "title", className: "w-full max-w-0", tetap: true,
    render: (b) => (
      <span className="block">
        <span className="block whitespace-normal break-words font-semibold" title={[b.product_name, b.sku].filter(Boolean).join(" · ")}>{b.product_name}</span>
        {!b.kurang && <span className="block whitespace-normal text-fs-12 font-normal text-kn-text-2">{formatCurrency(b.price)} per {b.unit || "satuan"}{b.discount_percent > 0 ? `, diskon ${formatQty(b.discount_percent)}%` : ""}</span>}
      </span>
    ) },
  { key: "jumlah", header: "Jumlah", align: "right", tetap: true, render: (b) => `${formatQty(b.kurang ? b.backorder_qty : b.quantity)} ${b.unit || ""}` },
  { key: "stok", header: "Stok", mobile: "badge", tetap: true, render: (b) => (b.kurang ? <StatusBadge status="waiting_stock" tone="warning" label="Menunggu barang" />
    : b.stock_ok ? <StatusBadge status="ok" tone="success" icon="check" label="Cukup" />
      : <StatusBadge status="kurang" tone="danger" icon="alert" label={`Sisa ${formatQty(b.available_qty)}`} />) },
  { key: "subtotal", header: "Subtotal", align: "right", mobile: "amount", tetap: true, render: (b) => (b.kurang ? "" : formatCurrency(b.line_total)) },
];

const pendek = (t) => String(t || "").replace(/\s*\([^)]*\)/g, "");

function tujuan(pv) {
  if (pv.fulfillment_method === "ambil") return "Diambil sendiri di gudang";
  const a = pv.shipping_address || {};
  return [a.recipient_name, a.address, a.city].filter(Boolean).join(", ") || "Alamat belum diisi";
}

/** Satu kiriman dari pesanan yang dipecah: ke siapa, kapan, dibawa siapa, dan barang apa saja di dalamnya. */
function Kiriman({ k }) {
  const ambil = k.cara === "ambil";
  return (
    <li className="grid gap-0.5" data-testid={`verify-kiriman-${k.kiriman_ke}`}>
      <span><b>Kiriman {k.kiriman_ke}</b>: {ambil ? "diambil sendiri" : [k.penerima, k.alamat_tujuan].filter(Boolean).join(", ") || <span className="text-kn-danger-text">alamat belum diisi</span>}</span>
      <span className="text-kn-text-2">{[k.tanggal ? formatDate(k.tanggal) : "Tanggal belum ditentukan", !ambil && (k.kurir || "kurir belum ditentukan"), !ambil && (formatPhone(k.telepon) || "telepon belum diisi")].filter(Boolean).join(", ")}</span>
      <span>{(k.baris || []).map((b) => `${b.product_name} ${formatQty(b.qty)} ${b.unit || ""}`.trim()).join(", ")}</span>
    </li>
  );
}

/** Rincian PPN (K-03) di balik tanda tanya: subtotal, diskon, DPP, PPN, total. */
function rincianPajak(t) {
  if (isMasked(t.grand_total)) return "";
  const ppn = Number(t.ppn_amount) || 0;
  const diskon = Number(t.discount_total) || 0;
  const baris = [["Subtotal sebelum diskon", t.gross_subtotal], ...(diskon > 0 ? [["Diskon", -diskon]] : []),
    ...(ppn > 0 ? taxBreakdownRows(t).filter((r) => !r.strong).map((r) => [r.label, r.value]) : [])];
  return <span className="grid gap-1">{baris.map(([n, v]) => <span key={n} className="flex justify-between gap-3"><span>{n}</span><span className="tabular-nums">{formatCurrency(v)}</span></span>)}</span>;
}

function Periksa({ c }) {
  const ok = !!c.ok;
  const Ikon = ok ? CheckCircle2 : c.blocking ? XCircle : AlertTriangle;
  const nada = ok ? "text-kn-success-text" : c.blocking ? "text-kn-danger-text" : "text-kn-warning-text";
  return (
    <li data-testid={`verify-check-${c.id}`} title={[c.detail, c.hint].filter(Boolean).join(". ")} className="flex min-w-0 items-start gap-1.5">
      <Ikon size={15} className={`mt-0.5 shrink-0 ${nada}`} aria-label={ok ? "Sudah" : "Belum"} />
      <span className="min-w-0">{pendek(c.label)}{ok ? "" : `: ${c.detail}${c.blocking ? "" : ", boleh dilepas"}`}</span>
    </li>
  );
}

export default function PeriksaPesananRingkas({ data, loading, note, setNote, hold, setHold, bisa }) {
  if (loading && !data) return <EmptyState kind="loading" what="data pesanan" testId="verify-loading" />;
  const pv = data?.order_preview;
  if (!pv) return null;   // galat muat tampil di kaki panel
  const t = pv.totals || {};
  const gaps = Array.isArray(data.blocking_gaps) ? data.blocking_gaps : [];
  const checks = Array.isArray(data.checks) ? data.checks : [];
  const v = data.verification?.status === "verified" ? data.verification : null;
  const alamat = tujuan(pv);
  const kiriman = Array.isArray(pv.kiriman) ? pv.kiriman : [];
  const satu = kiriman[0] || {};
  const ambil = pv.fulfillment_method === "ambil";
  const barang = [...(pv.items || []).map((b) => ({ ...b, kunci: b.product_id })), ...(pv.backorders || []).map((b, i) => ({ ...b, kunci: `kurang-${i}`, kurang: true }))];
  return (
    <div data-testid="verify-preview" aria-busy={loading || undefined}>
      <Blok>
        <Pasangan testId="verify-preview-info" isi={[
          { nama: "Pelanggan", testId: "verify-preview-customer", nilai: <><b>{pv.customer_name || "-"}</b>{pv.customer_city ? `, ${pv.customer_city}` : ""}</> },
          { nama: "Sales", testId: "verify-preview-sales", nilai: pv.sales_name },
          { nama: "Tanggal pesanan", testId: "verify-preview-date", nilai: pv.created_at && formatDate(pv.created_at) },
          kiriman.length <= 1 && { nama: ambil ? "Penyerahan" : "Kirim ke", testId: "verify-preview-address", nilai: alamat, kurang: alamat === "Alamat belum diisi" },
          kiriman.length <= 1 && !ambil && { nama: "Telepon penerima", testId: "verify-preview-phone", nilai: formatPhone(satu.telepon || pv.shipping_address?.phone) || "Belum diisi", kurang: !(satu.telepon || pv.shipping_address?.phone) },
          kiriman.length <= 1 && { nama: ambil ? "Tanggal ambil" : "Tanggal kirim", testId: "verify-preview-kirim", nilai: formatDate(satu.tanggal || (ambil ? pv.pickup_date : "")) || "Belum ditentukan" },
          kiriman.length <= 1 && !ambil && { nama: "Kurir", testId: "verify-preview-kurir", nilai: satu.kurir || "Belum ditentukan" },
          { nama: "Syarat bayar", testId: "verify-preview-term", nilai: pv.payment_term || "Belum dipilih", kurang: !pv.payment_term },
          v && { nama: "Diperiksa", testId: "verify-already", nilai: `${v.by}, ${formatDateTime(v.at)}` },
          { nama: "Catatan", testId: "verify-preview-notes", nilai: pv.notes },
        ]} />
      </Blok>
      {kiriman.length > 1 && (
        <Blok judul={`Dikirim ${kiriman.length} kali`} testId="verify-preview-kiriman">
          <ol className="grid gap-2.5 text-fs-13">{kiriman.map((k) => <Kiriman key={k.rencana_id || k.kiriman_ke} k={k} />)}</ol>
        </Blok>
      )}
      <Blok>
        <ResponsiveTable testId="verify-preview-items" what="barang" empty="Belum ada barang pada pesanan ini." columns={KOLOM} rowKey="kunci" rows={barang}
          footer={(
            <div className="rt-foot flex items-center justify-between gap-3 text-fs-13 font-bold" data-testid="verify-preview-totals">
              <span className="flex items-center gap-1">{Number(t.ppn_amount) > 0 || isMasked(t.ppn_amount) ? "Total termasuk PPN" : "Total"}
                <HelpTip testId="verify-preview-pajak" label="Rincian total" text={rincianPajak(t)} /></span>
              <span className="tabular-nums" data-testid="verify-preview-grand-total">{formatCurrency(t.grand_total)}</span>
            </div>
          )} />
      </Blok>
      <Blok judul="Daftar periksa" testId="verify-checklist" kanan={bisa && (
        <label data-testid="verify-hold" className="flex cursor-pointer items-center gap-2 text-fs-13 max-sm:min-h-touch">
          <input type="checkbox" className="h-4 w-4 shrink-0" checked={hold} onChange={(e) => setHold(e.target.checked)} /> Tahan dulu, jangan dilepas
        </label>
      )}>
        {gaps.length > 0 && (
          <p data-testid="verify-gaps" className="notice-bar danger">Belum bisa dilepas. Lengkapi dulu: {gaps.map(pendek).join(", ")}.</p>
        )}
        <ul className="grid gap-x-5 gap-y-1.5 text-fs-13 sm:grid-cols-2">{checks.map((c) => <Periksa key={c.id} c={c} />)}</ul>
        {!v && bisa && (
          <input data-testid="verify-note" className="field mt-2.5 w-full" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Catatan pemeriksaan"
            placeholder="Catatan pemeriksaan, boleh kosong" />
        )}
      </Blok>
    </div>
  );
}
