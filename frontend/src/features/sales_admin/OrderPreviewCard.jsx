/**
 * OrderPreviewCard — ringkasan DATA pesanan di dalam dialog Verifikasi & Pemenuhan.
 *
 * Checklist tanpa datanya memaksa Admin membuka dua layar. Kartu ini menaruh
 * pelanggan, alamat kirim, termin, baris barang + kondisi stok, dan total
 * TEPAT di samping daftar periksa — sumber datanya `order_preview` dari server.
 */
import { CalendarDays, MapPin, Package, StickyNote, UserRound, Wallet } from "lucide-react";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { NOMINAL_MASK, formatCurrency, formatDate, formatQty, isMasked } from "../../utils/formatters";
import { taxBreakdownRows } from "../../utils/taxBreakdown";   // K-03 (26 Okt) — rincian PPN seragam layar & PDF

// Satu baris per barang (di HP satu kartu): nama, jumlah, dan tanda stoknya cukup atau kurang.
const KOLOM_BARANG = [
  { key: "barang", header: "Barang", mobile: "title", wrap: true, render: (b) => b.product_name },
  { key: "sku", header: "SKU", mobile: "subtitle", render: (b) => `${b.sku || ""}${b.discount_percent > 0 ? `, diskon ${formatQty(b.discount_percent)}%` : ""}` },
  { key: "jumlah", header: "Jumlah", align: "right", mobile: "amount", render: (b) => `${formatQty(b.kurang ? b.backorder_qty : b.quantity)} ${b.unit || ""}` },
  { key: "stok", header: "Stok", mobile: "badge", render: (b) => (b.kurang ? <StatusBadge status="waiting_stock" tone="warning" label="Menunggu barang" />
    : b.stock_ok ? <StatusBadge status="ok" tone="success" label="Cukup" />
      : <StatusBadge status="kurang" tone="danger" label={`Kurang, sisa ${formatQty(b.available_qty)} ${b.unit || ""}`.trim()} />) },
  { key: "harga", header: "Harga", align: "right", render: (b) => (b.kurang ? "" : formatCurrency(b.price)) },
  { key: "subtotal", header: "Subtotal", align: "right", render: (b) => (b.kurang ? "" : formatCurrency(b.line_total)) },
];

export default function OrderPreviewCard({ preview, testPrefix = "order-preview" }) {
  if (!preview) return null;
  const items = Array.isArray(preview.items) ? preview.items : [];
  const backs = Array.isArray(preview.backorders) ? preview.backorders : [];
  const t = preview.totals || {};
  // Keputusan pemilik K-03 (26 Okt) — Subtotal (bruto) · Diskon · DPP (harga sebelum PPN) · DPP nilai lain (11/12) ·
  // PPN · Total (termasuk PPN), sama dengan detail pesanan & PDF SO. Dulu "Subtotal" = net_subtotal (sudah dipotong
  // diskon) lalu baris "Diskon" lagi → pembaca menghitung diskon dua kali (Subtotal − Diskon + PPN ≠ Total).
  // G3-C (M36) — total tersamar server ("••••") tidak dihitung ulang dan tidak jatuh ke "Rp 0": barisnya tetap,
  // nilainya "Rp ••••". Diskon % dan tarif PPN tetap terlihat.
  const samar = [t.discount_total, t.ppn_amount, t.net_subtotal, t.gross_subtotal, t.grand_total].some(isMasked);
  const disc = samar ? (items.some((it) => Number(it.discount_percent) > 0) ? 1 : 0) : Number(t.discount_total) || 0;
  const ppn = samar ? 0 : Number(t.ppn_amount) || 0;
  const net = samar ? NOMINAL_MASK : Number(t.net_subtotal) || 0;
  const gross = samar ? NOMINAL_MASK : t.gross_subtotal != null ? Number(t.gross_subtotal) || 0 : net + disc;   // server lama tanpa bruto
  const taxRows = ppn > 0 ? taxBreakdownRows(t) : [];
  const addr = preview.shipping_address || {};
  const isPickup = (preview.fulfillment_method || "kirim") === "ambil";
  // Cek UI UAT v3 (S15) — dulu potongan ISO UTC: pesanan 22 Okt dini hari tertulis 21 Okt. 15 Nov: tanggal WIB
  // (dulu zona perangkat — salah lagi di perangkat yang tidak berzona WIB).
  const tanggal = preview.created_at ? formatDate(preview.created_at) : "";
  const kiriman = (preview.kiriman || []).length > 1 ? preview.kiriman : [];      // P1-B — pesanan dipecah: semua kirimannya disebut

  return (
    <div className="rounded-lg border border-kn-divider" data-testid={testPrefix}>
      <div className="flex items-center gap-1.5 border-b border-kn-divider bg-kn-neutral-soft px-3 py-2">
        <Package size={13} className="text-kn-action" />
        <p className="text-fs-12 font-semibold text-kn-text-2">
          Data Pesanan
        </p>
      </div>

      <div className="grid grid-cols-1 gap-x-4 gap-y-2 px-3 py-2.5 sm:grid-cols-2"
           data-testid={`${testPrefix}-info`}>
        <InfoRow icon={UserRound} label="Pelanggan"
                 value={`${preview.customer_name || "—"}${preview.customer_city ? `, ${preview.customer_city}` : ""}`}
                 testId={`${testPrefix}-customer`} />
        {kiriman.length > 0 ? null : isPickup ? (
          <InfoRow icon={MapPin} label="Pemenuhan"
                   value={`Ambil sendiri di gudang${preview.pickup_date ? `, ${formatDate(preview.pickup_date)}` : ""}`}
                   testId={`${testPrefix}-pickup`} />
        ) : (<>
        <InfoRow icon={UserRound} label="Penerima"
                 value={addr.recipient_name
                   ? `${addr.recipient_name}${addr.phone ? `, ${addr.phone}` : ""}`
                   : "Belum diisi"}
                 warn={!addr.recipient_name}
                 testId={`${testPrefix}-recipient`} />
        <InfoRow icon={MapPin} label="Alamat kirim"
                 value={addr.address
                   ? `${addr.address}${addr.city ? `, ${addr.city}` : ""}`
                   : "Belum diisi"}
                 warn={!addr.address}
                 testId={`${testPrefix}-address`} />
        {preview.kiriman?.[0] && (
          <InfoRow icon={CalendarDays} label="Tanggal kirim dan kurir" testId={`${testPrefix}-kirim`}
                   value={`${preview.kiriman[0].tanggal ? formatDate(preview.kiriman[0].tanggal) : "Belum ditentukan"}, ${preview.kiriman[0].kurir || "kurir ditentukan logistik"}`} />)}
        </>)}
        <InfoRow icon={Wallet} label="Termin bayar"
                 value={preview.payment_term || "Belum dipilih"}
                 warn={!preview.payment_term}
                 testId={`${testPrefix}-term`} />
        <InfoRow icon={CalendarDays} label="Tanggal pesanan" value={tanggal || "—"}
                 testId={`${testPrefix}-date`} />
        <InfoRow icon={UserRound} label="Sales pembuat" value={preview.sales_name || "—"}
                 testId={`${testPrefix}-sales`} />
      </div>

      {kiriman.length > 0 && (
        <div className="grid gap-3 border-t border-kn-divider px-3 py-2.5" data-testid={`${testPrefix}-kiriman`}>
          <p className="text-fs-14 font-semibold">{kiriman.length} kiriman</p>
          {kiriman.map((k) => (
            <div key={k.rencana_id} className="text-fs-14" data-testid={`${testPrefix}-kiriman-${k.kiriman_ke}`}>
              <p className="font-medium">{k.kiriman_ke}. {k.cara === "ambil" ? "Diambil sendiri" : k.alamat_tujuan || <span className="text-kn-danger-text">Alamat belum diisi</span>}</p>
              {k.cara !== "ambil" && <p className={k.penerima ? "text-kn-text" : "font-semibold text-kn-danger-text"}>{k.penerima ? [k.penerima, k.telepon].filter(Boolean).join(", ") : "Penerima belum diisi"}</p>}
              <p className="text-fs-12 text-kn-text-2">{[k.tanggal ? formatDate(k.tanggal) : "Tanggal belum ditentukan", k.cara === "ambil" ? "" : k.kurir || "kurir ditentukan logistik"].filter(Boolean).join(" · ")}</p>
              <p className="text-fs-12 text-kn-text-2">{(k.baris || []).map((b) => `${b.product_name} ${formatQty(b.qty)} ${b.unit}`).join(", ")}</p>
            </div>
          ))}
        </div>
      )}

      <div className="border-t border-kn-divider">
        <ResponsiveTable testId={`${testPrefix}-items`} what="barang" empty="Belum ada barang pada pesanan ini." columns={KOLOM_BARANG} rowKey={(b) => b.kunci}
          rowTestId={(b) => `${testPrefix}-${b.kurang ? "backorder" : "item"}-${b.kunci}`}
          rows={[...items.map((it) => ({ ...it, kunci: it.product_id })), ...backs.map((b, i) => ({ ...b, kunci: i, kurang: true }))]} />
      </div>

      <div className="border-t border-kn-divider px-3 py-2" data-testid={`${testPrefix}-totals`}>
        <TotalRow label="Subtotal (bruto)" value={formatCurrency(gross)} testId={`${testPrefix}-gross`} />
        {disc > 0 && (
          <TotalRow label="Diskon" value={`− ${formatCurrency(samar ? NOMINAL_MASK : disc)}`} testId={`${testPrefix}-discount`} />
        )}
        {ppn > 0 ? (
          taxRows.filter((r) => !r.strong).map((r) => (
            <TotalRow key={r.key} label={r.label} value={formatCurrency(r.value)} testId={`${testPrefix}-${r.key}`} />
          ))
        ) : (
          <>
            {disc > 0 && <TotalRow label="Subtotal netto (DPP)" value={formatCurrency(net)} testId={`${testPrefix}-net`} />}
            <TotalRow
              label={t.is_pkp ? `PPN ${formatQty(t.ppn_rate)}%` : "PPN (non-PKP)"}
              value={formatCurrency(t.ppn_amount)} />
          </>
        )}
        <div className="mt-1 flex items-center justify-between border-t border-kn-divider pt-1.5">
          <span className="text-fs-12 font-semibold text-kn-text-2" data-testid={`${testPrefix}-total-label`}>
            {ppn > 0 ? taxRows[taxRows.length - 1].label : "Total Pesanan"}
          </span>
          <span className="text-fs-14 font-semibold tabular-nums" data-testid={`${testPrefix}-grand-total`}>
            {formatCurrency(t.grand_total)}
          </span>
        </div>
      </div>

      {preview.notes && (
        <div className="flex items-start gap-1.5 border-t border-kn-divider px-3 py-2"
             data-testid={`${testPrefix}-notes`}>
          <StickyNote size={11} className="mt-0.5 shrink-0 text-kn-text-2" />
          <p className="text-fs-12 text-kn-text-2">{preview.notes}</p>
        </div>
      )}
    </div>
  );
}

function InfoRow({ icon: Icon, label, value, warn = false, testId }) {
  return (
    <div className="flex items-start gap-1.5" data-testid={testId}>
      <Icon size={12} className="mt-0.5 shrink-0 text-kn-text-2" />
      <div className="min-w-0">
        <p className="text-fs-12 text-kn-text-2">{label}</p>
        <p className={`text-fs-14 ${warn ? "font-semibold text-kn-danger-text" : "text-kn-text"}`}>
          {value}
        </p>
      </div>
    </div>
  );
}

function TotalRow({ label, value, testId }) {
  return (
    <div className="flex items-center justify-between py-0.5" data-testid={testId}>
      <span className="text-fs-14 text-kn-text-2">{label}</span>
      <span className="text-fs-14 tabular-nums">{value}</span>
    </div>
  );
}
