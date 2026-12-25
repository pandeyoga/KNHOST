// Banner peringatan CartPanel (backorder / mixed-lot / status kredit) dipisah agar
// file utama di bawah batas guardrail. Pure — render dari props.
import { AlertTriangle, Layers, ShieldAlert, ShieldCheck } from "lucide-react";
import { formatCurrency, formatQty } from "../utils/formatters";

export default function CartPanelBanners({
  cartLength, hasBackorderLine, backorderQtyTotal, allowBackorder, setAllowBackorder,
  requiresLotConfirmation, mixedLotLines, credit, creditBlocked,
}) {
  if (!cartLength) return null;
  return (
    <>
      {/* Sub-fase 1.6 — opsi backorder bila stok entitas tak cukup */}
      {hasBackorderLine && (
        <div data-testid="backorder-option-card" className="mt-2 rounded-md border border-kn-warning-text bg-kn-warning-soft p-2.5">
          <div className="flex items-start gap-2">
            <AlertTriangle size={14} className="mt-0.5 shrink-0 text-kn-danger-text" />
            <div className="min-w-0">
              <p className="text-fs-12 font-semibold text-kn-warning-text">
                Stok entitas tidak cukup untuk {formatQty(backorderQtyTotal)} unit.
              </p>
              <label className="mt-1.5 flex cursor-pointer items-center gap-2">
                <input data-testid="allow-backorder-checkbox" type="checkbox" className="h-3.5 w-3.5 accent-kn-action"
                  checked={allowBackorder} onChange={(e) => setAllowBackorder(e.target.checked)} />
                <span className="text-fs-12 font-medium text-kn-text">
                  Tetap pesan: yang ada ditahan (Keep), sisanya Pending menunggu barang datang
                </span>
              </label>
            </div>
          </div>
        </div>
      )}

      {/* Sub-fase 1.7 — peringatan pemenuhan lintas-lot (mixed lot) */}
      {requiresLotConfirmation && (
        <div data-testid="mixed-lot-warning-card" className="mt-2 rounded-md border border-kn-special-text bg-kn-special-soft p-2.5">
          <div className="flex items-start gap-2">
            <Layers size={14} className="mt-0.5 shrink-0 text-kn-special-text" />
            <div className="min-w-0">
              <p className="text-fs-12 font-semibold text-kn-special-text">
                {mixedLotLines.length} item akan dipenuhi dari beberapa lot (mixed lot).
              </p>
              <p className="mt-0.5 text-fs-12 text-kn-special-text">
                Konfirmasi diperlukan saat membuat pesanan — warna/dye-lot bisa berbeda antar lot.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* KN_17 — banner status kredit customer (gate SO/POS) */}
      {credit && credit.level !== "ok" && (
        <div data-testid="credit-status-banner"
          className={`mt-2 rounded-md border p-2.5 ${creditBlocked
            ? "border-kn-danger-text bg-kn-danger-soft"
            : credit.has_approved_override
              ? "border-kn-success-text bg-kn-success-soft"
              : "border-kn-warning-text bg-kn-warning-soft"}`}>
          <div className="flex items-start gap-2">
            {creditBlocked ? <ShieldAlert size={14} className="mt-0.5 shrink-0 text-kn-danger-text" />
              : <ShieldCheck size={14} className="mt-0.5 shrink-0 text-kn-warning-text" />}
            <div className="min-w-0 text-fs-12">
              <p className={`font-semibold ${creditBlocked ? "text-kn-danger-text" : "text-kn-warning-text"}`}>
                {creditBlocked ? "Kredit terblokir — order tidak bisa dibuat"
                  : credit.has_approved_override ? "Kredit terblokir, tapi ada Override yang disetujui"
                  : "Peringatan kredit (mendekati limit / ada tunggakan)"}
              </p>
              {(credit.reasons || []).map((r, i) => (
                <p key={i} className="text-fs-12 text-kn-text-2">• {r}</p>
              ))}
              <p className="text-fs-12 text-kn-text-2 mt-0.5 tabular-nums">
                AR {formatCurrency(credit.credit?.ar_outstanding)} / limit {credit.credit?.credit_limit > 0 ? formatCurrency(credit.credit.credit_limit) : "∞"} · proyeksi {formatCurrency(credit.projected_ar)}
              </p>
              {creditBlocked && (
                <p className="text-fs-12 text-kn-danger-text mt-1">Ajukan <b>Override Kredit</b> di menu Pelanggan / CRM dan minta persetujuan manager.</p>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
