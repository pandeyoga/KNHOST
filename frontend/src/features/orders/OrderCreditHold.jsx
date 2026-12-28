/**
 * CR-T3 — kartu kredit di detail pesanan: lencana **Tahan kredit** + alasan + tombol **Periksa ulang kredit**
 * (`POST /api/sales-orders/{id}/credit-recheck`, izin `order.update`), "Izin kredit dipakai", dan "Bayar penuh sebelum
 * kirim" untuk pesanan yang lolos gerbang karena termin bayar dulu (K-27). Tidak tampil bila tidak ada yang perlu dikatakan.
 *
 * C5 — juga barang yang sudah dipesan tetapi tugas gudangnya menunggu syarat bayar (`tugas_tertahan`). Pemegang izin memutus
 * (`credit_override.approve`, bawaan Finance) memberi izinnya langsung dari sini; yang lain mengajukan. Dipakai komputer dan HP.
 */
import { lazy, Suspense, useState } from "react";
import { Loader2, PackageCheck, RefreshCw, ShieldCheck, Wallet } from "lucide-react";
import { Kotak } from "../../components/Kotak";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { formatCurrency, formatDateTime, formatQty, isMasked } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import StatusBadge from "../../components/StatusBadge";
const CreditOverrideModal = lazy(() => import("../crm/CreditOverrideModal"));   // dimuat saat dibuka

const TITIK = { pesanan_dibuat: "saat pesanan dibuat", pesanan_diubah: "saat nilai pesanan naik",
  lepas_gudang: "saat dilepas ke gudang", surat_jalan: "saat barang akan dikirim", periksa_ulang: "saat diperiksa ulang" };

/** Barang yang sudah dipesan untuk pesanan ini tetapi tugas gudangnya belum turun: "40 meter Kain Linen". */
export function barangTertahan(order) {
  const ids = order?.tugas_tertahan?.alokasi || [];
  const per = new Map();
  (order?.allocations || []).filter((a) => ids.includes(a.id)).forEach((a) => {
    const it = (order.items || []).find((x) => x.product_id === a.product_id) || {};
    const k = `${it.base_unit || it.unit || ""} ${it.product_name || it.sku || "barang"}`.trim();
    per.set(k, (per.get(k) || 0) + Number(a.quantity || 0));
  });
  return [...per].map(([k, n]) => `${formatQty(n)} ${k}`).join(", ");
}

export default function OrderCreditHold({ order, user, onRefresh }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [izin, setIzin] = useState(false);
  if (!order) return null;
  const held = !!order.credit_hold;
  const used = order.credit_override_used || null;
  const payFirst = !!order.pay_before_ship;
  const tunggu = order.tugas_tertahan || null;
  if (!held && !used && !payFirst && !tunggu) return null;
  const info = order.credit_hold_info || {};
  const canRecheck = can(user?.permissions, "order", "update");
  const blokir = (info.reasons || []).some((r) => r.code === "BLOKIR_MANUAL");   // izin kredit tidak melepas blokir manual
  const canAsk = can(user?.permissions, "credit_override", "create") && !blokir;
  const bisaIzin = canAsk && can(user?.permissions, "credit_override", "approve");
  const barang = tunggu ? barangTertahan(order) : "";

  async function recheck() {
    setBusy(true); setErr(""); setMsg("");
    try {
      const r = await axios.post(`${API}/sales-orders/${order.id}/credit-recheck`, {});
      setMsg(r.data?.released ? "Kredit kini memenuhi syarat — tahanan dilepas." : `Masih ditahan: ${r.data?.message || "kredit belum memenuhi syarat."}`);
      await onRefresh?.();
    } catch (e) {
      setErr(apiErrorText(e, "Periksa ulang kredit gagal."));
    } finally { setBusy(false); }
  }

  return (
    <Kotak testId="order-credit-card">
      {held && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone="danger" icon="shield" label="Tahan kredit" testId="order-credit-hold-badge" />
            <span className="text-fs-12 text-kn-text-2">
              sejak {formatDateTime(info.since)}{info.checkpoint ? ` · ${TITIK[info.checkpoint] || "diperiksa"}` : ""}
            </span>
          </div>
          <ul className="mt-1.5 space-y-0.5 text-fs-12 text-kn-text" data-testid="order-credit-hold-reasons">
            {(info.reasons || []).map((r, i) => <li key={i}>• {r.message}</li>)}
            {!(info.reasons || []).length && <li>• Menunggu keputusan izin kredit.</li>}
          </ul>
          <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="order-credit-jalan">Barangnya belum disiapkan atau dikirim. {blokir
            ? "Minta Finance atau Manajer membuka blokir pelanggan ini di Meja Kredit; sesudah itu pesanan jalan sendiri."
            : "Begitu tagihannya dibayar atau Finance memberi izin kredit, pesanan jalan sendiri."}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {canRecheck ? (
              <button type="button" className="secondary-button btn-sm whitespace-nowrap" disabled={busy} onClick={recheck}
                data-testid="order-credit-recheck">
                {busy ? <Loader2 size={12} className="animate-spin" aria-hidden="true" /> : <RefreshCw size={12} aria-hidden="true" />}
                Periksa ulang kredit
              </button>
            ) : (
              <span className="text-fs-12 text-kn-text-2" data-testid="order-credit-recheck-none">Periksa ulang dilakukan pemegang akses mengubah pesanan.</span>
            )}
            {canAsk && (
              <button type="button" className="secondary-button btn-sm whitespace-nowrap" onClick={() => setIzin(true)}
                data-testid="order-credit-ask">
                <ShieldCheck size={12} aria-hidden="true" /> {bisaIzin ? "Beri izin kredit" : "Ajukan izin kredit"}
              </button>
            )}
          </div>
          {msg && <p className="mt-1.5 text-fs-12 text-kn-text" role="status" data-testid="order-credit-msg">{msg}</p>}
          {err && <p className="mt-1.5 text-fs-12 text-kn-danger-text" role="alert" data-testid="order-credit-err">{err}</p>}
        </>
      )}
      {tunggu && (
        <p className={`${held ? "mt-2 " : ""}flex items-start gap-1.5 text-fs-12 text-kn-text`} data-testid="order-tugas-tertahan">
          <PackageCheck size={12} className="mt-0.5 shrink-0 text-kn-warning-text" aria-hidden="true" />
          <span><b>{barang || "Barangnya"}</b> sudah dipesan untuk pesanan ini, belum disiapkan gudang: {(tunggu.sebab || []).includes("bayar")
            ? "menunggu pembayaran atau izin kirim tanpa lunas" : "menunggu tagihan yang telat dibayar atau izin kredit"}. Turun ke gudang sendiri sesudah itu.</span>
        </p>
      )}
      {used && (
        <p className={`${held || tunggu ? "mt-2 " : ""}flex items-center gap-1.5 text-fs-12 text-kn-text`} data-testid="order-credit-used">
          <ShieldCheck size={12} className="text-kn-success-text" aria-hidden="true" />
          Izin kredit dipakai: {used.reason_label || "izin kredit"} · {formatCurrency(used.amount)}
          {used.decided_by ? ` · disetujui ${used.decided_by}` : ""}
        </p>
      )}
      {payFirst && (
        <p className={`${held || used || tunggu ? "mt-2 " : ""}flex items-center gap-1.5 text-fs-12 text-kn-warning-text`} data-testid="order-pay-before-ship">
          <Wallet size={12} aria-hidden="true" /> Bayar penuh sebelum kirim (pelanggan sedang ditahan)
        </p>
      )}
      {izin && (
        <Suspense fallback={null}>
          <CreditOverrideModal open customer={{ id: order.customer_id, name: order.customer_name }}
            entityId={order.entity_id || ""} order={{ id: order.id, number: order.number }} langsung={bisaIzin}
            amount={isMasked(order.grand_total) ? order.grand_total : Number(order.grand_total || 0)}
            onClose={() => setIzin(false)} onSaved={(t) => { setIzin(false); setMsg(t); onRefresh?.(); }} />
        </Suspense>
      )}
    </Kotak>
  );
}
