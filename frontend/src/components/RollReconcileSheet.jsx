import { useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";
import { X, ArrowUp, ArrowDown, Scissors, Check, Loader2, AlertTriangle, Layers } from "lucide-react";
import { formatCurrency, formatQty } from "../utils/formatters";

const META = {
  exact_whole: { label: "Pas (roll utuh)", icon: Layers, tone: "#126E2C", bg: "#E7F6EC", desc: "Kebetulan kombinasi roll utuh pas dengan permintaan." },
  round_up:    { label: "Genapkan ke atas", icon: ArrowUp, tone: "#0058CC", bg: "#EAF2FF", desc: "Tambah roll — qty & harga naik." },
  round_down:  { label: "Genapkan ke bawah", icon: ArrowDown, tone: "#9A5B00", bg: "#FFF6E9", desc: "Kurangi roll — qty & harga turun." },
  exact_cut:   { label: "Potong roll (pas)", icon: Scissors, tone: "#A8221A", bg: "#FBEAE8", desc: "Opsi terakhir — potong sebagian 1 roll agar pas. Minimalkan." },
  take_all:    { label: "Ambil semua, sisanya Pending", icon: AlertTriangle, tone: "#A8221A", bg: "#FBEAE8", desc: "Stok roll kurang dari permintaan." },
};
/** G1-D — `lot_short`: kainnya ada, tetapi tidak dalam satu lot (aturan toko). Jumlah tetap; pilihan lot ditanya di checkout. */
const labelOpsi = (k, opt, unit) => (opt.lot_short ? `Tetap ${formatQty(opt.total_qty)} ${unit}, pilih lot saat checkout` : META[k].label);
const rincianOpsi = (k, opt, unit) => (opt.lot_short
  ? `Toko ini wajib satu lot per kiriman; lot terbesar ${formatQty(opt.lot_short.largest_lot_qty)} ${unit}`
  : `${opt.roll_count} roll${k === "exact_cut" ? ` · potong ${formatQty(opt.cut_qty)} dari ${opt.cut_roll_no}` : ""}${k === "take_all" ? ` · Pending ${formatQty(opt.backorder_qty)}` : ""}`);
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
    }).catch((e) => { if (!cancel) setError(e.response?.data?.detail || "Gagal menghitung opsi roll."); })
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
    <div className="fixed inset-x-0 top-0 z-[150] flex items-end justify-center sm:items-center" style={{ height: "var(--kn-vvh, 100dvh)" }} data-testid="roll-reconcile-sheet">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative z-10 flex w-full max-w-md flex-col rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl" style={{ maxHeight: "calc(var(--kn-vvh, 100dvh) * 0.92)" }}>
        <div className="flex items-center justify-between border-b border-kn-divider px-4 py-3">
          <div>
            <h3 className="text-fs-14 font-bold text-kn-text">Genapkan ke Roll Utuh</h3>
            <p className="text-fs-12 text-kn-text-2">Diminta <b className="tabular-nums">{formatQty(targetQty)} {baseUnit}</b> — pilih pembulatan roll.</p>
          </div>
          <button data-testid="reconcile-close" onClick={onClose} className="text-kn-text-2" aria-label="Tutup"><X size={18} /></button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-3">
          {loading && <div data-testid="reconcile-loading" className="flex items-center justify-center gap-2 py-8 text-fs-12 text-kn-text-2"><Loader2 size={15} className="animate-spin" /> Menghitung opsi roll…</div>}
          {error && <div data-testid="reconcile-error" className="py-6 text-center text-fs-12 text-kn-danger-text">{error}</div>}
          {!loading && !error && keys.length === 0 && <div data-testid="reconcile-empty" className="py-6 text-center text-fs-12 text-kn-text-2">Tidak ada roll tersedia untuk produk ini.</div>}

          {!loading && !error && keys.map((k) => {
            const opt = options[k]; const m = META[k]; const Icon = m.icon; const on = pick === k;
            const locked = k === "exact_cut" && data?.can_exact_cut === false;
            const subtotal = Math.round(Number(opt.total_qty || 0) * unitPrice * 100) / 100;
            return (
              <button key={k} type="button" data-testid={`reconcile-option-${k}`} onClick={() => !locked && setPick(k)} disabled={locked}
                title={locked ? "Potong roll hanya untuk peran ber-izin order.exact_cut" : undefined}
                className={`mb-2 block w-full rounded-lg border px-3 py-2.5 text-left transition disabled:opacity-50 ${on ? "border-kn-action ring-1 ring-kn-action" : "border-kn-divider hover:border-kn-field-border"}`}>
                <div className="flex items-center gap-2">
                  <span className="flex h-6 w-6 items-center justify-center rounded-full" style={{ background: m.bg, color: m.tone }}><Icon size={13} /></span>
                  <span className="text-fs-13 font-bold text-kn-text">{labelOpsi(k, opt, baseUnit)}</span>
                  {k === "exact_cut" && <span className="rounded-full bg-kn-danger-soft px-1.5 py-0.5 text-fs-12 font-bold text-kn-danger-text">opsi terakhir</span>}
                  <span className="ml-auto text-right">
                    <span className="block text-fs-13 font-bold tabular-nums" style={{ color: m.tone }}>{formatQty(opt.total_qty)} {baseUnit}</span>
                    {typeof opt.delta === "number" && Math.abs(opt.delta) > 0.01 && (
                      <span className="block text-fs-12 tabular-nums text-kn-text-2">{opt.delta > 0 ? "+" : ""}{formatQty(opt.delta)} vs minta</span>
                    )}
                  </span>
                </div>
                <div className="mt-1 flex items-center justify-between pl-8">
                  <span className="text-fs-12 text-kn-text-2">{rincianOpsi(k, opt, baseUnit)}</span>
                  <span className="text-fs-12 font-semibold tabular-nums text-kn-text">{formatCurrency(subtotal)}</span>
                </div>
                {/* roll chips */}
                <div className="mt-1.5 flex flex-wrap gap-1 pl-8">
                  {(opt.snapshot || []).slice(0, 8).map((r) => (
                    <span key={r.roll_id} className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-fs-12 ${r.cut ? "bg-kn-danger-soft text-kn-danger-text" : r.is_cross_entity ? "bg-kn-warning-soft text-kn-warning-text" : "bg-kn-neutral-soft text-kn-neutral"}`}>
                      {r.roll_no}{r.cut ? ` (potong ${formatQty(r.length)})` : ` ${formatQty(r.length)}`}{r.is_cross_entity ? " ⇄" : ""}
                    </span>
                  ))}
                  {(opt.snapshot || []).length > 8 && <span className="text-fs-12 text-kn-text-2">+{opt.snapshot.length - 8} lagi</span>}
                </div>
              </button>
            );
          })}
        </div>

        <div className="flex-shrink-0 border-t border-kn-divider px-4 pt-3" style={{ paddingBottom: "calc(12px + env(safe-area-inset-bottom))" }}>
          <p data-testid="reconcile-summary" className="mb-2 text-fs-12 text-kn-text-2">
            {chosen?.lot_short ? <>Jumlah tetap <b className="tabular-nums">{formatQty(chosen.total_qty)} {baseUnit}</b>. Bagi kiriman, campur lot, atau tunggu dipilih saat checkout.</> : chosen ? <>Final <b className="tabular-nums">{chosen.roll_count} roll · {formatQty(chosen.total_qty)} {baseUnit}</b> · selisih <b className="tabular-nums">{chosen.delta > 0 ? "+" : ""}{formatQty(chosen.delta || 0)}</b> vs diminta {formatQty(targetQty)}</> : "Pilih salah satu opsi pembulatan — qty faktur mengikuti hasil final."}
          </p>
          <button data-testid="reconcile-confirm" disabled={!chosen} onClick={confirm} className="primary-button w-full justify-center py-2.5 disabled:opacity-50">
            <Check size={15} /> Pakai Opsi Ini
          </button>
        </div>
      </div>
    </div>
  );
}
