/**
 * OrderReleaseSummary — Trial 22 Okt 2026 (E8/E10, keputusan pemilik). Satu ringkasan yang SAMA di HP sales, detail SO
 * desktop, dan meja: di mana pesanan ini sebelum masuk gudang.
 *
 * Aturan tampilan (supaya tidak membingungkan):
 * - satu label status: "Menunggu ACC harga" → "Harga ditolak · pilih langkah" → "Dikirim ke gudang"; kata
 *   "Disetujui/Dikonfirmasi" tidak dipakai selama harga belum diputus;
 * - harga khusus SELALU berpasangan "normal → diminta" + dua total berlabel (harga normal / bila disetujui);
 * - akibatnya ditulis terang (belum masuk gudang, belum dikabarkan ke pelanggan) dan batas booking stok selalu tampil.
 */
import { CheckCircle2, Circle, Clock, Hourglass, Info, PauseCircle, XCircle } from "lucide-react";
import { Kotak } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { memegangRoll } from "./lepasRoll";
import { NOMINAL_MASK_RP, formatCurrency, isMasked } from "../../utils/formatters";
import { getSubStatus, labelAlasan, masaPesanBerjalan, menungguPutusan, sebabKredit } from "../../utils/soStatus";

const PRE_RELEASE = ["reserved", "waiting_approval", "waiting_stock", "draft", "approved"];

const fmtWib = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("id-ID", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

export function releaseView(order) {
  const pa = order?.pending_approvals || [];
  const sp = pa.filter((p) => p.type === "special_price" && ["pending", "rejected", "approved"].includes(p.status));
  const rel = order?.release || {};
  const pending = pa.filter((p) => p.status === "pending");
  const rejected = pa.filter((p) => p.status === "rejected");
  let label = "Menunggu diperiksa Admin Sales"; let tone = "warn";
  if (rejected.length) { label = "Harga ditolak · pilih langkah"; tone = "danger"; }
  else if (rel.requested && rel.hold) { label = "Ditahan Admin Sales"; tone = "warn"; }
  else if (pending.some((p) => p.type === "special_price")) label = "Menunggu ACC harga";
  else if (pending.length) label = "Menunggu ACC Manajer";
  else if (order?.status === "draft") label = "Barangnya sudah dilepas";
  else if (order?.status === "waiting_stock" || (order?.status === "approved" && getSubStatus(order).includes("menunggu_stok"))) label = "Pending (menunggu barang)";
  else if (order?.credit_hold) label = "Ditahan kredit";                  // C5 — menunggak sesudah dibuat
  else if (order?.pay_hold && order?.status === "approved") label = labelAlasan(order, "menunggu_bayar");
  else if (rel.requested) label = "Sudah diperiksa · siap dilepas";
  return { sp, pending, rejected, rel, label, tone };
}

function Step({ state, children, testId }) {
  const Icon = state === "done" ? CheckCircle2 : state === "wait" ? Clock : state === "bad" ? XCircle : state === "hold" ? PauseCircle : Circle;
  const warna = state === "done" ? "text-kn-success-text" : state === "wait" || state === "hold" ? "text-kn-warning-text" : state === "bad" ? "text-kn-danger-text" : "text-kn-field-border";
  return (
    <p data-testid={testId} className={`flex items-start gap-1.5 text-fs-13 ${state === "todo" ? "text-kn-text-2" : "text-kn-text"}`}>
      <Icon size={14} className={`mt-0.5 shrink-0 ${warna}`} aria-hidden="true" /> <span>{children}</span>
    </p>
  );
}

export default function OrderReleaseSummary({ order }) {
  if (!order || order.order_type === "sample" || !PRE_RELEASE.includes(order.status)) return null;
  const { sp, pending, rejected, rel, label, tone } = releaseView(order);
  const items = order.items || [];
  const qtyOf = (pid) => items.filter((it) => it.product_id === pid).reduce((s, it) => s + Number(it.quantity || 0), 0);
  const openSp = sp.filter((p) => p.status !== "approved");
  const saving = openSp.reduce((s, p) => s + (Number(p.normal_price || 0) - Number(p.requested_price || 0)) * qtyOf(p.product_id), 0);
  const ratio = Number(order.total_amount || 0) > 0 ? Number(order.grand_total || 0) / Number(order.total_amount) : 1;
  const grand = Number(order.grand_total ?? order.total_amount ?? 0);
  // Tinjauan akhir G3 (I-5) — nominal tersamar untuk peran pembaca ("••••"): `Number("••••")` = NaN dan dulu
  // `formatCurrency(NaN)` menulis "Rp 0" (angka palsu). Total ditulis "Rp ••••"; harga normal/diminta per baris tetap
  // lewat `formatCurrency` (penanda → "Rp ••••").
  const tersamar = [order.grand_total, order.total_amount].some(isMasked)
    || openSp.some((p) => isMasked(p.normal_price) || isMasked(p.requested_price));
  const spState = rejected.some((p) => p.type === "special_price") ? "bad" : openSp.length ? "wait" : "done";
  return (
    <Kotak testId="order-release-summary" className="mb-3" judul="Sebelum masuk gudang"
      kanan={<StatusBadge tone={tone === "danger" ? "danger" : "warning"} icon={tone === "danger" ? "x" : "clock"} label={label} testId="order-release-label" />}>
      <div className="space-y-0.5">
        <Step state={memegangRoll(order) ? "done" : "wait"} testId="order-release-step-created">
          {memegangRoll(order) ? "Pesanan dibuat, barangnya ditahan" : "Pesanan dibuat, belum ada barang yang ditahan"}</Step>
        {sp.length > 0 && (
          <Step state={spState} testId="order-release-step-price">
            Harga khusus · {spState === "bad" ? "ditolak, sales memilih langkah" : spState === "wait" ? "menunggu Manajer" : "disetujui"}
          </Step>
        )}
        {pending.some((p) => p.type !== "special_price") && <Step state="wait">Persetujuan Manajer (nilai/makloon) · menunggu</Step>}
        <Step state={rel.requested ? (rel.hold ? "hold" : "done") : "wait"} testId="order-release-step-review">
          {rel.requested ? (rel.hold ? `Diperiksa ${rel.by || ""} · ditahan` : `Diperiksa ${rel.by || "Admin Sales"}`) : "Diperiksa Admin Sales · menunggu"}
        </Step>
        {(order.credit_hold || (order.pay_hold && order.status === "approved")) && (
          <Step state="wait" testId="order-release-step-pay">
            Syarat bayar · {order.credit_hold ? `${sebabKredit(order)}, menunggu pembayaran atau izin Finance` : "menunggu pembayaran dicek Finance"}
          </Step>
        )}
        <Step state="todo" testId="order-release-step-warehouse">
          Dikirim ke gudang {rel.requested && !rel.hold ? "(otomatis sesudah semua syaratnya beres)" : ""}
        </Step>
      </div>
      {openSp.length > 0 && (
        <div data-testid="order-release-prices" className="mt-2 space-y-1 rounded-md bg-kn-neutral-soft p-2.5">
          {openSp.map((p) => (
            <p key={p.id} className="flex flex-wrap items-center justify-between gap-1 text-fs-12 tabular-nums">
              <span className="min-w-0 truncate">{p.product_name} · {qtyOf(p.product_id)} {items.find((it) => it.product_id === p.product_id)?.unit || ""}</span>
              <span>Normal {formatCurrency(p.normal_price)} → diminta <b className="text-kn-warning-text">{formatCurrency(p.requested_price)}</b>
                <span className={`ml-1 rounded px-1 text-fs-12 font-bold ${p.status === "rejected" ? "bg-kn-danger-soft text-kn-danger-text" : "bg-kn-warning-soft text-kn-warning-text"}`}>
                  {p.status === "rejected" ? "ditolak" : "menunggu"}</span></span>
            </p>
          ))}
          <p className="flex justify-between border-t border-kn-divider pt-1 text-fs-12"><span>Total harga normal</span><b className="tabular-nums" data-testid="order-release-total-normal">{tersamar ? NOMINAL_MASK_RP : formatCurrency(grand)}</b></p>
          <p className="flex justify-between text-fs-12"><span>Total bila disetujui</span><b className="tabular-nums text-kn-warning-text" data-testid="order-release-total-requested">{tersamar ? NOMINAL_MASK_RP : `≈ ${formatCurrency(Math.max(grand - saving * ratio, 0))}`}</b></p>
        </div>
      )}
      <p className="mt-1.5 flex items-start gap-1 text-fs-12 text-kn-text-2">
        <Info size={11} className="mt-0.5 shrink-0" />
        Belum masuk gudang dan belum dikabarkan ke pelanggan sampai semua keputusan beres.
      </p>
      {masaPesanBerjalan(order) && (
        <p data-testid="order-release-booking" className="mt-0.5 flex items-start gap-1 text-fs-12 font-semibold text-kn-warning-text">
          <Hourglass size={11} className="mt-0.5 shrink-0" /> Barang ditahan sampai {fmtWib(order.reservation_expires_at)} {menungguPutusan(order) ? "selama menunggu keputusan manajer" : "bila belum dilepas ke gudang"}
        </p>
      )}
    </Kotak>
  );
}
