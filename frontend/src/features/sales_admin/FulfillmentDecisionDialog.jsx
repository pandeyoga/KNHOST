/**
 * FulfillmentDecisionDialog — 2026-10 · RENCANA PEMENUHAN per baris (keputusan pemilik).
 * Admin Sales membagi kekurangan tiap baris: stok sendiri · transfer dari PT lain (bisa >1) ·
 * PO ke supplier (lewat PR) · tunggu barang datang. Penuh atau sebagian; sisanya tetap Pending.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, PackageSearch } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import { formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { fulfillmentPlan, fulfillmentPlanDecide } from "./workDeskApi";
import FulfillmentLineCard from "./FulfillmentLineCard";
import InternalPriceModal from "../interco_prices/InternalPriceModal";
import { internalPriceRequest } from "../interco_prices/internalPriceApi";
import useIntentKey from "../../hooks/useIntentKey";
import { JendelaBiasa, useFormDiPanel } from "../../context/FormDiPanelContext";

const initLine = (ln) => {
  const ic = {};
  const ready = new Set((ln.other_entities || []).filter((o) => o.price_ready !== false).map((o) => o.entity_id));
  (ln.proposal || []).forEach((p) => { if (ready.has(p.entity_id)) ic[p.entity_id] = Math.min(p.qty, ln.backorder_qty); });
  return { stock: 0, reorder: 0, wait: 0, ic, stockRolls: [], icRolls: {} };
};

export default function FulfillmentDecisionDialog({ orderId, orderNumber, customerName, onClose, onDecided, onOpenFull, onGagal }) {
  const panel = useFormDiPanel();   // di Meja Admin Sales form ini tampil di panel pekerjaan, bukan jendela
  const [data, setData] = useState(null);
  const [plan, setPlan] = useState({});
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [priceTarget, setPriceTarget] = useState(null);
  const [requested, setRequested] = useState({});
  // PK-12 — minta harga internal (jalur /interco/): satu niat = satu Idempotency-Key; klik kedua selama menunggu
  // jawaban diabaikan (tombolnya milik kartu baris).
  const priceReqIntent = useIntentKey("icp-minta");
  const priceReqPending = useRef(new Set());
  const niat = useIntentKey("rencana-pemenuhan");   // satu rencana = satu Idempotency-Key, juga saat jaringan putus di tengah

  // G3 D4-PLAN-04 — error MUAT terpisah dari error EKSEKUSI; refresh tidak menghapus pesan eksekusi.
  const [execError, setExecError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fulfillmentPlan(orderId);
      setData(res);
      setPlan(Object.fromEntries((res.lines || []).map((ln) => [ln.product_id, initLine(ln)])));
      setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat rencana pemenuhan.")); }
    finally { setLoading(false); }
  }, [orderId]);

  async function onPrice(kind, ln, o) {
    const target = { productId: ln.product_id, sku: ln.sku, productName: ln.product_name, unit: ln.unit,
      sellerId: o.entity_id, sellerName: o.entity_name, buyerId: data?.entity_id, buyerName: data?.entity_name,
      note: `Dari rencana pemenuhan ${orderNumber}` };
    if (kind === "create") { setPriceTarget(target); return; }
    const tag = `${ln.product_id}-${o.entity_id}`;
    if (priceReqPending.current.has(tag)) return;
    priceReqPending.current.add(tag);
    try {
      const body = { seller_entity_id: o.entity_id, buyer_entity_id: data?.entity_id,
        product_id: ln.product_id, order_id: orderId };
      const res = await priceReqIntent.send(body, (k) => internalPriceRequest(body, k));
      setRequested((cur) => ({ ...cur, [tag]: true }));
      setNotice(res.message);
    } catch (e) { setError(apiErrorText(e, "Gagal mengirim permintaan harga internal.")); }
    finally { priceReqPending.current.delete(tag); }
  }
  useEffect(() => { load(); }, [load]);

  const lines = data?.lines || [];
  const history = data?.decisions || [];
  const total = (p) => (p ? p.stock + p.reorder + p.wait + Object.values(p.ic).reduce((s, v) => s + v, 0) : 0);
  const anyQty = lines.some((ln) => total(plan[ln.product_id]) > 0);
  const over = lines.find((ln) => total(plan[ln.product_id]) > ln.backorder_qty + 0.01);

  async function submit() {
    setBusy(true); setExecError("");
    try {
      const body = {
        note,
        // Angka yang sedang tampil: bila kekurangannya sudah lain di server, rencana ini ditolak, bukan dijalankan dua kali.
        dilihat: Object.fromEntries(lines.map((ln) => [ln.product_id, { kurang: ln.backorder_qty, direncanakan: ln.planned_qty || 0, keputusan: history.length }])),
        lines: lines.map((ln) => {
          const p = plan[ln.product_id];
          // Trial 22 Okt (E5) — roll pilihan ikut terkirim (stok sendiri: dicadangkan persis; PT lain: roll pilihan untuk gudang penjual).
          return { product_id: ln.product_id, stock_qty: p.stock, reorder_qty: p.reorder, wait_qty: p.wait,
            stock_roll_ids: p.stock > 0 ? (p.stockRolls || []) : [],
            interco: Object.entries(p.ic).filter(([, q]) => q > 0).map(([entity_id, qty]) => ({ entity_id, qty, roll_ids: (p.icRolls || {})[entity_id] || [] })) };
        }),
      };
      const res = await niat.send(body, (kunci) => fulfillmentPlanDecide(orderId, body, kunci));
      onDecided?.(`${res?.order_number || orderNumber}: ${res?.decision?.summary || "rencana pemenuhan tercatat."}`);
    } catch (e) {
      const done = e?.response?.data?.processed || e?.response?.data?.detail?.processed;
      const base = apiErrorText(e, "Gagal menjalankan rencana pemenuhan.");
      setExecError(`${base}${Array.isArray(done) && done.length ? ` · Sudah diproses: ${done.map((d) => d.summary || d.product_name || d.product_id || d).join(", ")}` : ""} · Data di bawah dimuat ulang. Periksa sisa kekurangan sebelum mencoba lagi.`);
      load();
      onGagal?.(e);
    }
    finally { setBusy(false); }
  }

  // Galat eksekusi menempel di kaki (di atas tombol) supaya tetap terlihat saat badan di-scroll.
  const footer = (lines.length > 0 || execError) ? (
    <>
    {execError && (
      <div data-testid="fulfill-exec-error" className="mb-2 rounded-lg border border-kn-danger-soft bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text">
        <p className="font-semibold">Proses pemenuhan belum tuntas</p>
        <p>{execError}</p>
        <button data-testid="fulfill-exec-error-dismiss" className="mt-1 text-fs-12 font-semibold underline" onClick={() => setExecError("")}>Saya mengerti</button>
      </div>
    )}
    {lines.length > 0 && (
    <div className="flex items-center justify-end gap-2">
      {!panel && <button type="button" className="secondary-button" data-testid="fulfill-cancel" onClick={onClose} disabled={busy}>Batal</button>}
      <button type="button" className="primary-button" data-kerja-utama data-testid="fulfill-submit" disabled={busy || loading || !anyQty || !!over} onClick={submit}>
        {busy ? "Menjalankan…" : "Jalankan rencana"}
      </button>
    </div>
    )}
    </>
  ) : null;

  return (
    <>
      <FormModal open onClose={onClose} size="xl" icon={PackageSearch} testId="fulfill-dialog"
        title={`Rencana pemenuhan ${orderNumber}`}
        subtitle={`${customerName} · entitas penjual ${data?.entity_name || "—"}. Bagi kekurangan tiap baris, penuh atau sebagian; sisanya tetap Pending.`}
        busy={busy} footer={footer}>
        {onOpenFull && !panel && (
          <div className="flex justify-end">
            <button type="button" data-testid="fulfill-open-full" onClick={onOpenFull}
              className="link-button btn-sm inline-flex shrink-0 items-center gap-1">
              <ExternalLink size={11} /> Buka Pesanan Lengkap
            </button>
          </div>
        )}
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fulfill-error" />
        {notice && <p data-testid="fulfill-notice" className="mt-2 rounded-lg bg-kn-success-soft px-3 py-2 text-fs-12 font-semibold text-kn-success-text">{notice}</p>}
        {loading ? (
          <div className="py-10 text-center text-fs-12 text-kn-text-2" data-testid="fulfill-loading">Menghitung kekurangan & sumber…</div>
        ) : !lines.length ? (
          <p className="py-8 text-center text-fs-12 text-kn-text-2" data-testid="fulfill-no-shortage">Tidak ada kekurangan aktif pada pesanan ini.</p>
        ) : (
          <div className={panel ? "space-y-3" : "mt-3 space-y-3"}>
            {lines.map((ln) => (
              <FulfillmentLineCard key={ln.product_id} line={ln} value={plan[ln.product_id]}
                canSetPrice={!!data?.can_set_internal_price} onPrice={onPrice} requested={requested}
                onChange={(v) => setPlan((cur) => ({ ...cur, [ln.product_id]: v }))} />
            ))}
            <textarea data-testid="fulfill-note" className="field w-full text-fs-12" rows={2} placeholder="Catatan (opsional)"
              value={note} onChange={(e) => setNote(e.target.value)} />
            {over && <p data-testid="fulfill-over" className="text-fs-12 font-semibold text-kn-danger-text">{over.product_name}: total rencana melebihi kekurangan {formatQty(over.backorder_qty)}.</p>}
          </div>
        )}
        {history.length > 0 && (
          <div className="mt-3 rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5" data-testid="fulfill-history">
            <p className="text-fs-12 font-semibold text-kn-text-2">Riwayat keputusan</p>
            {history.slice().reverse().map((d, i) => (
              <p key={i} className="mt-1 text-fs-12 text-kn-neutral">{(d.at || "").slice(0, 16).replace("T", " ")} · {d.by || "—"} · {d.summary}</p>
            ))}
          </div>
        )}
      </FormModal>
      {priceTarget && (
        <JendelaBiasa><InternalPriceModal target={priceTarget} onClose={() => setPriceTarget(null)}
          onSaved={() => { setPriceTarget(null); setNotice(`Harga internal ${priceTarget.sku} tersimpan, transfer sekarang bisa dijalankan.`); load(); }} /></JendelaBiasa>
      )}
    </>
  );
}
