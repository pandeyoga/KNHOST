import { useEffect, useState } from "react";
import FilterChips from "../../components/FilterChips";
import Button from "../../components/Button";
import MoneyInput from "../../components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { SAMPLE_KINDS, sampleLimit } from "../../utils/sampleOrder";
import { tampilAngka } from "../../utils/decimalInput";

const SRC = { master_sampel: "master harga sample", harga_daftar: "harga jual toko ini", manual_sampel: "harga manual" };

/** §3-C — baris "Jual sebagai sample" di checkout: quote harga sample + saran roll FIFO + harga manual. */
export function SampleLineFields({ item, onUpdateSample, billing = "", onToggleSample, customerId = "", entityId = "" }) {
  const pid = item.product.id;
  const unit = item.product.base_unit || "meter";
  const len = Number(item.quantity || 0);
  const [quote, setQuote] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!(len > 0)) { setQuote(null); return undefined; }
    let cancelled = false;
    const t = setTimeout(() => axios.get(`${API}/sample-quote`, { params: { product_id: pid, length: len, customer_id: customerId, entity_id: entityId } })
      .then((r) => { if (cancelled) return; setQuote(r.data); setErr(""); onUpdateSample(pid, { sample_unit_price: Number(r.data.price_per_unit || 0), sample_source: r.data.source, suggested_roll_no: r.data.suggested_roll?.roll_no || "" }); })
      .catch(() => { if (!cancelled) setErr("Harga sample tidak bisa dimuat."); }), 300);
    return () => { cancelled = true; clearTimeout(t); };
  }, [pid, len, customerId, entityId]); // eslint-disable-line
  const manual = item.sample_price;
  const effective = Number(manual) > 0 ? Number(manual) : Number(quote?.price_per_unit || 0);
  const isFree = billing === "free";
  return (
    <div data-testid={`sample-fields-${pid}`} className="mt-2 rounded-md bg-kn-warning-soft p-2.5 text-fs-13">
      <p className="font-semibold text-kn-warning-text">Sample{isFree ? " gratis" : billing === "paid" ? " berbayar" : ""}, dipotong gudang</p>
      {quote && (
        <p data-testid={`sample-quote-${pid}`} className="mt-1 text-kn-neutral">
          {!isFree && <>{SRC[quote.source] || quote.source}: <b>{formatCurrency(quote.price_per_unit)}</b>/{unit} · </>}
          {quote.suggested_roll ? <>saran roll <b>{quote.suggested_roll.roll_no}</b> (sisa {formatQty(quote.suggested_roll.length_remaining)})</> : <><b className="text-kn-danger-text">belum ada roll cukup panjang</b> (gudang memilih)</>}
        </p>
      )}
      <SampleKindPicker item={item} onUpdateSample={onUpdateSample} onToggleSample={onToggleSample} />
      {err && <p className="mt-1 text-kn-danger-text">{err}</p>}
      {isFree ? (
        <p data-testid={`sample-free-note-${pid}`} className="mt-1.5 text-kn-success-text">Gratis, tidak ditagihkan.</p>
      ) : (
      <div className="mt-1.5 grid grid-cols-[1fr_auto] items-end gap-2">
        <div>
          <label className="field-label" htmlFor={`harga-sample-${pid}`}>Harga sendiri per {unit} (boleh kosong)</label>
          <MoneyInput id={`harga-sample-${pid}`} testId={`sample-price-input-${pid}`} showPreview={false} className="field" placeholder={quote ? tampilAngka(quote.price_per_unit) : "0"}
            value={manual ?? ""} onChange={(v) => onUpdateSample(pid, { sample_price: v === "" ? null : Math.max(0, Number(v) || 0) })} />
        </div>
        <div className="text-right">
          <p className="text-fs-12 text-kn-text-2">Subtotal</p>
          <p data-testid={`sample-subtotal-${pid}`} className="font-semibold tabular-nums">{formatCurrency(effective * len)}</p>
        </div>
      </div>
      )}
    </div>
  );
}

/** L06 LN-060 — jenis sample (batas maksimal, tidak memaksa naik) + jalur ecer berbayar bila melebihi batas. */
function SampleKindPicker({ item, onUpdateSample, onToggleSample }) {
  const pid = item.product.id;
  const kind = item.sample_kind || "standard";
  const lim = sampleLimit(item.product, kind);
  const over = Number(item.quantity || 0) > lim.max_qty + 1e-6;
  return (
    <div className="mt-1.5" data-testid={`sample-kind-${pid}`}>
      <FilterChips className="chips-isian" ariaLabel="Jenis sample" value={kind} onChange={(k) => onUpdateSample(pid, { sample_kind: k })}
        options={Object.entries(SAMPLE_KINDS).map(([k, v]) => ({ key: k, testId: `sample-kind-${pid}-${k}`,
          label: `${v.label}, paling banyak ${formatQty(sampleLimit(item.product, k).max_qty)} ${lim.limit_unit || lim.unit}` }))} />
      {over && (
        <p data-testid={`sample-over-limit-${pid}`} className="mt-1 text-kn-danger-text">
          Melebihi batas sample {SAMPLE_KINDS[kind].label.toLowerCase()}. Kurangi, atau jual sebagai <b>ecer berbayar</b> (pesanan biasa terpisah).
          {onToggleSample && <Button kecil jenis="teks" testId={`sample-to-retail-${pid}`} onClick={() => onToggleSample(pid)}>Jadikan ecer</Button>}
        </p>
      )}
    </div>
  );
}
