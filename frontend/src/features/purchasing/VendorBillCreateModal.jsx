import { useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";
import useIntentKey from "../../hooks/useIntentKey";
import { Scale, AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import FormModal from "@/components/FormModal";
import { formatCurrency, formatQty, formatDecimal } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import DecimalInput from "../../components/DecimalInput";
import GrnDocVariance from "./GrnDocVariance";
import POReceiptVariancePanel from "../admin/po/POReceiptVariancePanel";
import { teksBaku } from "../../utils/decimalInput";

/**
 * VendorBillCreateModal (Fase 5.2) — buat Tagihan Supplier dari PO + 3-way match LIVE.
 * Preview match dihitung client-side (panduan); kebenaran final = server.
 *
 * Audit UI 24 Okt (031): modal dulu TANPA kaki tombol sebelum PO dipilih (hanya ✕).
 * Sekarang memakai FormModal — kaki Batal / Simpan Draf / Kirim selalu terlihat
 * (nonaktif sampai PO & minimal satu baris tagih terisi) dan galat tampil di dalam modal.
 */
const MATCH_MODES = [
  { value: "received", label: "Barang Diterima (3-way ketat)" },
  { value: "ordered", label: "Jumlah Dipesan (longgar)" },
];

function MatchBadge({ status }) {
  const map = {
    ok: ["pill-success", "Cocok"],
    warning: ["pill-warning", "Selisih"],
    blocked: ["pill-danger", "Lebih tagih"],
  };
  const [cls, label] = map[status] || ["pill-muted", status];
  return <span className={`status-pill ${cls}`} data-testid="vb-row-match">{label}</span>;
}

export default function VendorBillCreateModal({ open, pos, selectedEntity, onClose, onCreated, onError }) {
  const [poId, setPoId] = useState("");
  const [ctx, setCtx] = useState(null);
  const [loadingCtx, setLoadingCtx] = useState(false);
  const [matchMode, setMatchMode] = useState("received");
  const [invNo, setInvNo] = useState("");
  const [billDate, setBillDate] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [notes, setNotes] = useState("");
  const [items, setItems] = useState([]);
  const [priceTol, setPriceTol] = useState(5);
  const [qtyTol, setQtyTol] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fail = (m) => { setErr(m); onError?.(m); };
  // PK-12 — satu isi tagihan = satu Idempotency-Key: klik ganda / kirim ulang setelah koneksi putus = satu tagihan.
  const intent = useIntentKey("vbnew");

  useEffect(() => {
    if (!open) { reset(); return; }
    (async () => {
      try {
        const params = (selectedEntity && selectedEntity !== "all") ? { entity_id: selectedEntity } : {};
        const r = await axios.get(`${API}/settings/effective`, { params });
        const pur = r.data?.purchasing || {};
        setPriceTol(Number(pur.bill_price_tolerance_percent ?? 5));
        setQtyTol(Number(pur.bill_qty_tolerance_percent ?? 0));
      } catch { /* pakai default */ }
    })();
  }, [open, selectedEntity]);

  function reset() {
    setPoId(""); setCtx(null); setItems([]); setInvNo("");
    setBillDate(""); setDueDate(""); setNotes(""); setMatchMode("received"); setErr("");
  }

  async function onSelectPO(id) {
    setPoId(id);
    setErr("");
    if (!id) { setCtx(null); setItems([]); return; }
    setLoadingCtx(true);
    try {
      const r = await axios.get(`${API}/purchase-orders/${id}/billing-context`);
      setCtx(r.data);
      setItems((r.data.items || []).map((it) => ({
        ...it,
        billed_qty: it.billable_received > 0 ? teksBaku(it.billable_received) : "",
        price: teksBaku(it.po_price || ""),
        include: it.billable_received > 0,
      })));
    } catch (e) {
      fail(e.response?.data?.detail || "Gagal memuat konteks penagihan PO.");
    } finally { setLoadingCtx(false); }
  }

  function updateItem(i, patch) {
    setItems((arr) => arr.map((it, idx) => (idx === i ? { ...it, ...patch } : it)));
  }

  // S2 (pelatihan 18 Nov) — ambang dari konteks penagihan = ambang server (`three_way_policy`), termasuk ambang RUPIAH:
  // selisih yang nilainya ≤ ambang rupiah bukan pengecualian (sama dengan `evaluate_match`). Dulu hanya persen → layar
  // menahan "lebih tagih" / meminta persetujuan untuk selisih kecil yang server terima atau posting langsung.
  const tol = ctx?.tolerances || {};
  const qTol = tol.qty_pct ?? qtyTol;
  const pTol = tol.price_pct ?? priceTol;
  const vTol = Number(tol.value_rp || 0);
  const rows = useMemo(() => items.map((it) => {
    const billed = Number(it.billed_qty || 0);
    const price = Number(it.price || 0);
    const remaining = matchMode === "received" ? it.billable_received : it.billable_ordered;
    const overQty = billed > remaining + Math.abs(remaining) * (qTol / 100) + 1e-6
      && Math.max(0, billed - remaining) * price > vTol + 0.01;
    const pvar = it.po_price > 0 ? ((price - it.po_price) / it.po_price) * 100 : 0;
    const priceVar = it.po_price > 0 && Math.abs(pvar) > pTol + 1e-6 && Math.abs(price - it.po_price) * billed > vTol + 0.01;
    const subtotal = billed * price * (1 - Number(it.discount_percent || 0) / 100);   // PP-07 — diskon baris PO-nya ikut
    let status = "ok";
    if (overQty) status = "blocked";
    else if (priceVar || billed > remaining + 1e-6) status = "warning";
    return { ...it, billed, price, remaining, overQty, pvar, priceVar, subtotal, status };
  }), [items, matchMode, pTol, qTol, vTol]);

  const active = rows.filter((r) => r.include && r.billed > 0);
  const grossTotal = active.reduce((s, r) => s + r.subtotal, 0) * (1 - Number(ctx?.order_discount_percent || 0) / 100);
  const hasBlocked = active.some((r) => r.status === "blocked");
  const hasWarning = active.some((r) => r.status === "warning");
  const overall = hasBlocked ? "blocked" : hasWarning ? "warning" : "matched";

  async function submit(now) {
    if (!poId) { fail("Pilih PO terlebih dahulu."); return; }
    const payloadItems = active.map((r) => ({
      product_id: r.product_id, po_line_id: r.po_line_id || undefined,
      billed_qty: r.billed, price: r.price,   // diskon dan dasar PPN-nya mengikuti PO (server)
    }));
    if (payloadItems.length === 0) { fail("Minimal 1 item dengan qty tagih > 0."); return; }
    if (now && hasBlocked) { fail("Ada item yang ditagih melebihi toleransi. Perbaiki qty dulu."); return; }
    setBusy(true);
    try {
      const body = {
        po_id: poId, supplier_invoice_no: invNo, match_mode: matchMode,
        bill_date: billDate || undefined, due_date: dueDate || undefined,
        notes, items: payloadItems, submit_now: now,
        entity_id: ctx?.entity_id || (selectedEntity !== "all" ? selectedEntity : undefined),
      };
      const r = await intent.send(body, (k) => moneyPost(`${API}/vendor-bills`, body, k));
      onCreated?.(r.data, now);
      reset();
    } catch (e) {
      fail(e.response?.data?.detail || "Gagal membuat tagihan pemasok.");
    } finally { setBusy(false); }
  }

  if (!open) return null;
  const overallMap = {
    matched: ["pill-success", "Cocok bersih", CheckCircle2],
    warning: ["pill-warning", "Ada selisih (perlu persetujuan)", AlertTriangle],
    blocked: ["pill-danger", "Lebih tagih (tidak bisa dikirim)", AlertTriangle],
  };
  const [oCls, oLabel, OIcon] = overallMap[overall];

  const canSave = !!poId && !loadingCtx && active.length > 0;
  const submitLabel = hasBlocked ? "Perbaiki Kelebihan Tagih Dulu"
    : overall === "warning" ? "Kirim (minta persetujuan)" : "Kirim & Posting";
  const footer = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {!poId && <span className="mr-auto text-fs-12 text-kn-text-2">Pilih PO dulu untuk memuat baris tagihan.</span>}
      <button type="button" data-testid="vb-create-close" onClick={onClose} disabled={busy}
        className="secondary-button">Batal</button>
      <button type="button" data-testid="vb-save-draft" onClick={() => submit(false)} disabled={busy || !canSave}
        className="secondary-button">Simpan Draf</button>
      <button type="button" data-testid="vb-submit-now" onClick={() => submit(true)} disabled={busy || !canSave || hasBlocked}
        className="primary-button">
        {busy && <Loader2 size={13} className="animate-spin" />} {submitLabel}
      </button>
    </div>
  );

  return (
    <FormModal open={open} onClose={onClose} size="lg" icon={Scale} busy={busy}
      testId="vendor-bill-create-modal"
      title="Buat Tagihan Pemasok"
      subtitle="Tagihan dicocokkan dengan PO dan penerimaan barang (3-way matching) sebelum menjadi hutang."
      error={err} footer={footer}>
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="Pesanan Pembelian" req>
              <KNSelect data-testid="vb-po-select" value={poId} onValueChange={onSelectPO} className="field"
                placeholder="Pilih PO yang akan ditagih"
                options={pos.map((p) => ({ value: p.id, label: `${p.po_number} · ${p.supplier_name}` }))} />
            </Field>
            <Field label="No. Faktur Supplier">
              <input data-testid="vb-invoice-input" value={invNo} onChange={(e) => setInvNo(e.target.value)}
                className="field" placeholder="mis. INV/2026/0456" />
            </Field>
            <Field label="Basis Pencocokan">
              <KNSelect data-testid="vb-match-mode-select" value={matchMode} onValueChange={setMatchMode}
                className="field" options={MATCH_MODES} />
            </Field>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="Tanggal Tagihan">
              <KNDatePicker data-testid="vb-bill-date" value={billDate} onChange={setBillDate} />
            </Field>
            <Field label="Jatuh Tempo">
              <KNDatePicker data-testid="vb-due-date" value={dueDate} onChange={setDueDate} />
            </Field>
            <Field label="Catatan">
              <input value={notes} onChange={(e) => setNotes(e.target.value)} className="field" placeholder="opsional" />
            </Field>
          </div>

          {loadingCtx && <div className="py-6 text-center text-fs-12 text-kn-text-2">Memuat item PO...</div>}

          {ctx && !loadingCtx && (
            <>
              {/* FASE SL — catatan selisih penerimaan dari gudang: finance membacanya SEBELUM menagih */}
              <POReceiptVariancePanel variances={ctx.receipt_variances} testId="vb-receipt-variances" />
              <GrnDocVariance poId={poId} testId="vb-create-grn-variance" />
              {/* HP: grid baris lebar → gulir samping di dalam kotak, bukan memecah halaman. */}
              <div className="rounded-md border border-kn-divider overflow-x-auto">
               <div className="min-w-[760px]">
                <div className="grid kn-kepala-baris grid-cols-[26px_1.6fr_82px_82px_92px_104px_120px_84px] whitespace-nowrap px-2.5 py-2">
                  <span></span><span>Baris PO · Produk</span><span className="text-right">Dipesan</span>
                  <span className="text-right">Diterima</span><span className="text-right">Sisa Tagih</span>
                  <span className="text-right">Qty Tagih</span><span className="text-right">Harga</span><span>Cocok?</span>
                </div>
                {rows.map((r, i) => (
                  <div key={r.po_line_id || `line-${r.line_no}`} data-testid={`vb-item-row-${i}`}
                       className={`grid grid-cols-[26px_1.6fr_82px_82px_92px_104px_120px_84px] gap-1 items-center px-2.5 py-1.5 border-b border-kn-divider last:border-0 ${!r.include ? "opacity-50" : ""}`}>
                    <input type="checkbox" data-testid={`vb-item-include-${i}`} checked={r.include}
                      onChange={(e) => updateItem(i, { include: e.target.checked })} />
                    <div className="min-w-0">
                      <p className="text-fs-12 font-semibold truncate">
                        <span data-testid={`vb-item-line-${i}`} className="mr-1 rounded bg-kn-action-soft px-1 text-fs-12 font-bold text-kn-action">
                          Baris #{r.line_no}</span>
                        {r.product_name}</p>
                      <p className="text-fs-12 text-kn-text-2 truncate">{r.sku}{r.line_code ? ` · lini ${r.line_code}` : ""} · harga PO {formatCurrency(r.po_price)}{Number(r.discount_percent) > 0 ? `, diskon ${formatDecimal(r.discount_percent)}%` : ""} · sudah ditagih {formatQty(r.already_billed_qty)}</p>
                      {r.same_product_lines > 1 && (
                        <p data-testid={`vb-item-dup-${i}`} className="text-fs-12 font-semibold text-kn-warning-text">
                          Produk ini ada di {r.same_product_lines} baris PO — tagihan dicocokkan ke baris #{r.line_no}</p>)}
                    </div>
                    <span className="text-fs-12 tabular-nums text-right">{formatQty(r.ordered_qty)}</span>
                    <span className="text-fs-12 tabular-nums text-right">{formatQty(r.received_qty)}</span>
                    <span data-testid={`vb-item-remaining-${i}`} className="text-fs-12 tabular-nums text-right font-semibold">{formatQty(r.remaining)}</span>
                    <DecimalInput data-testid={`vb-item-billed-${i}`} value={r.billed_qty}
                      onChange={(v) => updateItem(i, { billed_qty: v })}
                      className="field text-right" placeholder="0" disabled={!r.include} />
                    <MoneyInput testId={`vb-item-price-${i}`} value={r.price}
                      onChange={(v) => updateItem(i, { price: v })}
                      className="field text-right" placeholder="harga" disabled={!r.include} />
                    <div className="flex flex-col gap-0.5">
                      <MatchBadge status={r.include && r.billed > 0 ? r.status : "ok"} />
                      {r.include && r.priceVar && <span className="text-fs-12 text-kn-warning-text tabular-nums">{r.pvar > 0 ? "+" : ""}{formatDecimal(r.pvar, 1)}%</span>}
                    </div>
                  </div>
                ))}
               </div>
              </div>

              {/* Match summary + totals */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-kn-divider px-3 py-2.5 bg-kn-neutral-soft">
                <div className="flex flex-wrap items-center gap-2" data-testid="vb-overall-match">
                  <OIcon size={15} className={overall === "matched" ? "text-kn-success-text" : overall === "warning" ? "text-kn-warning-text" : "text-kn-danger"} />
                  <span className={`status-pill ${oCls}`}>{oLabel}</span>
                  <span className="text-fs-12 text-kn-text-2" data-testid="vb-tolerance-note">toleransi qty {formatDecimal(qTol)}% · harga ±{formatDecimal(pTol)}%{vTol > 0 ? ` · selisih ≤ ${formatCurrency(vTol)} diabaikan` : ""}</span>
                </div>
                <div className="text-right">
                  <p className="text-fs-12 font-bold text-kn-text-2" data-testid="vb-gross-label">{ctx.price_includes_ppn ? "Total (sudah termasuk PPN)" : "Subtotal (sebelum PPN)"}
                    {Number(ctx.order_discount_percent) > 0 ? `, sesudah diskon pesanan ${formatDecimal(ctx.order_discount_percent)}%` : ""}</p>
                  <p className="text-fs-16 font-bold tabular-nums" data-testid="vb-gross-total">{formatCurrency(grossTotal)}</p>
                </div>
              </div>
            </>
          )}
        </div>
    </FormModal>
  );
}

function Field({ label, req, children }) {
  return (
    <div>
      <label className="field-label">{label} {req && <span className="req">*</span>}</label>
      {children}
    </div>
  );
}
