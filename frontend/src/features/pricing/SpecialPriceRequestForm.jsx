import { useEffect, useRef, useState } from "react";
import { Paperclip, Send, ChevronDown, ChevronUp, Info } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatPct } from "../../utils/formatters";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal } from "../../utils/decimalInput";
import { apiErrorText } from "../../utils/apiError";
import { ajukanHargaPelanggan, alasanKurang } from "./ajukanHarga";

/**
 * §3-B — permintaan harga khusus dari satu pesanan (harga + bukti WAJIB, ditegakkan backend).
 *   untuk pesanan ini saja   POST /price-approvals (draf) → attachments → /submit
 *   harga langganan toko     `ajukanHargaPelanggan` (PP-08, A14): pintunya Harga per Pelanggan, dan alasannya wajib
 */
export default function SpecialPriceRequestForm({ product, customer, entityId = "", soId = "", defaultQty = 0, onSubmitted, onCancel, compact = false }) {
  const [hargaToko, setHargaToko] = useState(null);   // PG-014 — yang dibayar toko itu sekarang, bukan harga umum
  const normalPrice = Number(hargaToko ?? product?.price ?? 0);
  const [price, setPrice] = useState("");
  const [file, setFile] = useState(null);
  const [more, setMore] = useState(false);
  const [minQty, setMinQty] = useState(defaultQty ? String(Math.round(defaultQty)) : "");
  const [validUntil, setValidUntil] = useState("");
  const [standing, setStanding] = useState(!soId);
  const [reason, setReason] = useState("");
  const [hint, setHint] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState(null);
  const fileRef = useRef(null);
  const priceNum = parseDecimal(price);

  useEffect(() => {
    if (!(priceNum > 0) || !product?.id) { setHint(null); return undefined; }
    const t = setTimeout(() => {
      axios.get(`${API}/price-approvals/hint`, { params: { product_id: product.id, price: priceNum, entity_id: entityId || "", customer_id: customer?.id || "" } })
        .then((r) => { setHint(r.data); setHargaToko(r.data?.list_price ?? null); }).catch(() => setHint(null));
    }, 350);
    return () => clearTimeout(t);
  }, [priceNum, product?.id, entityId, customer?.id]);

  const submit = async () => {
    setErr("");
    if (!customer?.id) { setErr("Pilih pelanggan dulu."); return; }
    if (!product?.id) { setErr("Pilih produk dulu."); return; }
    if (!(priceNum > 0)) { setErr("Harga khusus harus lebih dari 0."); return; }
    if (normalPrice > 0 && priceNum >= normalPrice) { setErr("Harga khusus harus lebih rendah dari harga toko ini sekarang."); return; }
    if (!file) { setErr("Bukti (tangkapan chat/penawaran) wajib dilampirkan."); return; }
    if (standing && alasanKurang(reason)) { setErr("Alasan harga langganan wajib diisi."); setMore(true); return; }
    setBusy(true);
    try {
      if (standing) {
        const rec = await ajukanHargaPelanggan({ customer_id: customer.id, product_id: product.id, sell_price: priceNum, entity_id: entityId || "",
          valid_until: validUntil || "", note: reason }, file);
        setDone({ requested_price: rec.sell_price, langganan: true, berlaku: !rec.approval_required });
        onSubmitted?.(rec);
        return;
      }
      const { data: draft } = await axios.post(`${API}/price-approvals`, {
        customer_id: customer.id, product_id: product.id, requested_price: priceNum,
        min_quantity: parseDecimal(minQty) || 0, valid_until: "",
        reason: reason || "", submit_now: false, entity_id: entityId || "", scope: "order", so_id: soId || "",
      });
      const fd = new FormData(); fd.append("file", file);
      await axios.post(`${API}/price-approvals/${draft.id}/attachments`, fd, { headers: { "Content-Type": "multipart/form-data" } });
      const { data: sent } = await axios.post(`${API}/price-approvals/${draft.id}/submit`);
      setDone(sent);
      onSubmitted?.(sent);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal mengajukan harga khusus."));
    } finally { setBusy(false); }
  };

  if (done) {
    return (
      <div className="notice-bar success" data-testid="spr-submitted">
        {done.berlaku ? <span>Harga langganan {formatCurrency(done.requested_price)} berlaku sekarang.</span>
          : <span>Terkirim, menunggu persetujuan {hint?.approver_label || "Manajer / Admin"}: {formatCurrency(done.requested_price)}
            {done.langganan ? " sebagai harga langganan toko ini." : " untuk pesanan ini saja."}</span>}
      </div>
    );
  }
  const pct = normalPrice > 0 && priceNum > 0 ? Math.round((1 - priceNum / normalPrice) * 1000) / 10 : 0;
  return (
    <div className={`space-y-3 ${compact ? "text-sm" : ""}`} data-testid="special-price-request-form">
      {product?.id ? (
        <div className="text-xs text-kn-text-2" data-testid="spr-product-line">{product?.name} · {hargaToko != null ? "harga toko ini" : "harga umum"} <b className="tabular-nums">{formatCurrency(normalPrice)}</b>{customer?.name ? ` · ${customer.name}` : ""}</div>
      ) : (
        <div className="text-xs text-kn-text-2" data-testid="spr-pick-hint">Pilih pelanggan dan produk dulu — harganya tampil di sini sebagai pembanding.</div>
      )}
      <label className="grid gap-1"><span className="field-label">Harga yang diminta pelanggan *</span>
        <MoneyInput value={price} onChange={setPrice} placeholder="0" testId="spr-price-input" /></label>
      {priceNum > 0 && (
        <div className={`notice-bar ${hint?.needs_manager ? "danger" : "success"} flex items-center gap-2`} data-testid="spr-hint">
          <Info size={14} /> <span>{formatPct(pct, 1, { trim: true })} di bawah harga toko ini{hint ? ` — ${hint.verdict}` : ""}</span>
        </div>
      )}
      <div className="grid gap-1">
        <span className="field-label">Bukti chat / penawaran *</span>
        <input ref={fileRef} type="file" accept="image/*,.pdf" className="hidden" data-testid="spr-file-input"
          onChange={(e) => setFile(e.target.files?.[0] || null)} />
        <button type="button" className="secondary-button w-full flex items-center justify-center gap-2" onClick={() => fileRef.current?.click()} data-testid="spr-file-btn">
          <Paperclip size={14} /> <span className="truncate">{file ? file.name : "Lampirkan bukti chat / penawaran"}</span>
        </button>
      </div>
      <button type="button" className="text-xs text-kn-action flex items-center gap-1" onClick={() => setMore((m) => !m)} data-testid="spr-more-toggle">
        {more ? <ChevronUp size={12} /> : <ChevronDown size={12} />} Atur lebih lanjut
      </button>
      {more && (
        <div className="space-y-2 rounded-md border border-kn-divider p-2">
          <label className="grid gap-1"><span className="field-label">{standing ? "Alasan harga langganan *" : "Catatan / alasan"}</span><input className="field" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="spr-reason-input" /></label>
          {!standing && <label className="grid gap-1"><span className="field-label">Jumlah minimum</span><DecimalInput className="field tabular-nums" min="0" value={minQty} onChange={(v) => setMinQty(v)} data-testid="spr-minqty-input" /></label>}
          {soId && (
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={standing} onChange={(e) => setStanding(e.target.checked)} data-testid="spr-standing-toggle" />
              Jadikan harga langganan pelanggan ini (berlaku untuk pesanan berikutnya)</label>
          )}
          {standing && <div className="grid gap-1"><span className="field-label">Berlaku sampai</span><KNDatePicker value={validUntil} onChange={setValidUntil} data-testid="spr-valid-until" /></div>}
        </div>
      )}
      {err && <div className="notice-bar danger" data-testid="spr-error">{String(err)}</div>}
      <div className="flex flex-wrap gap-2">
          {onCancel && <button type="button" className="secondary-button flex-1" disabled={busy} onClick={onCancel} data-testid="spr-cancel">Batal</button>}
          <button type="button" className="primary-button flex-1 flex items-center justify-center gap-2 whitespace-nowrap" disabled={busy} onClick={submit} data-testid="spr-submit">
            <Send size={14} /> {busy ? "Mengirim…" : "Ajukan"}
          </button>
        </div>
    </div>
  );
}
