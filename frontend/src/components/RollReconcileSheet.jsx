import { useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";
import { Check } from "lucide-react";
import { apiErrorText } from "../utils/apiError";
import Button from "./Button";
import { teksDraf } from "./DrafPerbaikan";
import EmptyState from "./EmptyState";
import FormModal from "./FormModal";
import { formatCurrency, formatQty } from "../utils/formatters";

const META = {
  exact_whole: { label: "Roll utuh, pas" },
  round_up: { label: "Genapkan ke atas" },
  round_down: { label: "Genapkan ke bawah" },
  exact_cut: { label: "Potong roll supaya pas" },
  take_all: { label: "Ambil semua, sisanya Pending" },
};
/** G1-D — `lot_short`: kainnya ada, tetapi tidak dalam satu lot (aturan toko). Jumlah tetap; pilihan lot ditanya di checkout. */
const labelOpsi = (k, opt, unit) => (opt.lot_short ? `Tetap ${formatQty(opt.total_qty)} ${unit}, pilih lot saat checkout` : META[k].label);
const rincianOpsi = (k, opt, unit) => (opt.lot_short
  ? `Toko ini wajib satu lot per kiriman; lot terbesar ${formatQty(opt.lot_short.largest_lot_qty)} ${unit}`
  : `${opt.roll_count} roll${k === "exact_cut" ? `, potong ${formatQty(opt.cut_qty)} dari ${opt.cut_roll_no}` : ""}${k === "take_all" ? `, Pending ${formatQty(opt.backorder_qty)}` : ""}`);
const ORDER = ["exact_whole", "round_up", "round_down", "exact_cut", "take_all"];

/**
 * RollReconcileSheet — SALES REVAMP V2 (C2). Genapkan pesanan per-yard ke roll utuh.
 * Tampilkan opsi genapkan ke atas/bawah + potong (opsi terakhir). onConfirm(rollLines, totalQty, snapshot, key).
 */
export default function RollReconcileSheet({ open, productId, entityId, targetQty, unitPrice = 0, baseUnit = "meter", customerId = "", city = "", onConfirm, onClose }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);
  const [pick, setPick] = useState("");

  useEffect(() => {
    if (!open || !productId) return;
    let cancel = false;
    setLoading(true); setError(""); setData(null); setPick("");
    const eff = entityId && entityId !== "all" ? entityId : "";
    // Roll PT lain hanya untuk peran lintas-entitas (FASE E-0 L21); peran lain → roll entitas sendiri.
    const cross = !!JSON.parse(localStorage.getItem("kn_entity_ctx") || "null")?.is_cross_entity;
    axios.post(`${API}/sales-orders/preview-roll-reconcile`, {
      items: [{ product_id: productId, quantity: Number(targetQty) }],
      entity_id: eff, all_entities: cross,
      customer_id: customerId, fulfillment_city: city,   // G1-D — saran mengikuti aturan lot toko & kota pilihan
    }).then((r) => {
      if (cancel) return;
      const rec = (r.data || [])[0] || null;
      setData(rec);
      // W2-REQ-09 — pembulatan wajib dipilih eksplisit; hanya kombinasi pas yang dipilih otomatis.
      if (rec?.options?.exact_whole) setPick("exact_whole");
    }).catch((e) => { if (!cancel) setError(apiErrorText(e, "Pilihan roll gagal dihitung.")); })
      .finally(() => { if (!cancel) setLoading(false); });
    return () => { cancel = true; };
  }, [open, productId, targetQty, entityId, customerId, city]);

  if (!open) return null;
  const options = data?.options || {};
  const keys = ORDER.filter((k) => options[k]);
  const chosen = options[pick];

  const confirm = () => {
    if (!chosen) return;
    onConfirm?.(chosen.roll_lines || [], Number(chosen.total_qty || 0), chosen.snapshot || [], pick === "exact_whole" ? "exact" : pick);
  };

  return (
    <FormModal open onClose={onClose} testId="roll-reconcile-sheet" size="sm" dirty={false} title="Genapkan ke roll utuh"
      subtitle={`Diminta ${formatQty(targetQty)} ${baseUnit}. Jumlah di faktur mengikuti pilihan ini.`}
      footer={(
        <div className="kn-modal-actions items-center">
          <span data-testid="reconcile-summary" className="mr-auto text-fs-13 text-kn-text-2">
            {chosen?.lot_short ? `Jumlah tetap ${formatQty(chosen.total_qty)} ${baseUnit}. Bagi kiriman, campur lot, atau tunggu dipilih saat checkout.`
              : chosen ? `${chosen.roll_count} roll, ${formatQty(chosen.total_qty)} ${baseUnit}, selisih ${chosen.delta > 0 ? "+" : ""}${formatQty(chosen.delta || 0)}`
                : "Pilih salah satu."}
          </span>
          <Button jenis="utama" testId="reconcile-confirm" disabled={!chosen} onClick={confirm}>Pakai pilihan ini</Button>
        </div>
      )}>
      {loading ? <EmptyState kind="loading" what="pilihan roll" testId="reconcile-loading" />
        : error ? <EmptyState kind="error" text={error} testId="reconcile-error" />
          : keys.length === 0 ? <EmptyState compact title="Tidak ada roll tersedia untuk barang ini" testId="reconcile-empty" /> : (
            <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider">
              {keys.map((k) => {
                const opt = options[k]; const on = pick === k;
                const locked = k === "exact_cut" && data?.can_exact_cut === false;
                const subtotal = Math.round(Number(opt.total_qty || 0) * unitPrice * 100) / 100;
                const roll = opt.snapshot || [];
                return (
                  <li key={k}>
                    <button type="button" role="radio" aria-checked={on} data-testid={`reconcile-option-${k}`} onClick={() => !locked && setPick(k)} disabled={locked}
                      className={`flex min-h-touch w-full items-start gap-3 px-3 py-2.5 text-left text-fs-13 ${locked ? "bg-kn-neutral-soft" : on ? "bg-kn-info-soft" : "hover:bg-kn-app"}`}>
                      <span aria-hidden="true" className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${on ? "border-kn-action bg-kn-action text-white" : "border-kn-divider-strong bg-kn-surface"}`}>{on && <Check size={14} />}</span>
                      <span className="min-w-0 flex-1 text-kn-text-2">
                        <span className="block font-semibold text-kn-text">{labelOpsi(k, opt, baseUnit)}</span>
                        <span className="block">{rincianOpsi(k, opt, baseUnit)}</span>
                        {locked && <span className="block text-kn-warning-text" data-testid={`reconcile-locked-${k}`}>Potong roll hanya untuk yang berwenang.</span>}
                        {roll.length > 0 && <span className="block text-fs-12">
                          {roll.slice(0, 8).map((r) => `${r.roll_no} ${r.cut ? `dipotong ${formatQty(r.length)}` : formatQty(r.length)}${r.is_cross_entity ? " (PT lain)" : ""}`).join(", ")}
                          {roll.length > 8 ? `, dan ${roll.length - 8} roll lagi` : ""}
                        </span>}
                        {roll.some(teksDraf) && <span className="block text-fs-12 font-semibold text-kn-warning-text" data-testid={`reconcile-draf-${k}`}>
                          {roll.filter(teksDraf).map((r) => `${r.roll_no}: ${teksDraf(r)[0].toLowerCase()}${teksDraf(r).slice(1)}`).join(", ")}</span>}
                      </span>
                      <span className="shrink-0 text-right tabular-nums">
                        <span className="block font-semibold">{formatQty(opt.total_qty)} {baseUnit}</span>
                        {typeof opt.delta === "number" && Math.abs(opt.delta) > 0.01 && <span className="block text-fs-12 text-kn-text-2">{opt.delta > 0 ? "+" : ""}{formatQty(opt.delta)}</span>}
                        <span className="block text-fs-12 text-kn-text-2">{formatCurrency(subtotal)}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
    </FormModal>
  );
}
