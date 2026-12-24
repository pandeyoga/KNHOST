/** P05 IMP-17 + L03 LN-034 — uji ulang SKU aktif per supplier: SKU tetap, histori & kelayakan per supplier terlihat. */
import { useEffect, useState } from "react";
import ProductSelect from "../../components/ProductSelect";
import KNSelect from "../../components/KNSelect";
import { Bagian } from "../purchasing/daftarBagian";
import { labdipHistory } from "./rndApi";
import { Field } from "./RndField";
import { revalPartners } from "./rndRevalidationApi";
import SupplierEligibilityPanel from "./SupplierEligibilityPanel";
import { REASON_MIN_LENGTH } from "../../services/confirmService";

const RESULT = { acc: "ACC", revisi: "Revisi", tolak: "Tolak" };

function HistoryList({ data }) {
  if (!data) return null;
  if (!data.items.length) return <p className="text-fs-14 text-kn-text-2" data-testid="existing-sku-history-empty">Barang ini belum pernah diuji.</p>;
  return (
    <Bagian judul="Uji sebelumnya">
      <ul className="max-h-40 divide-y divide-kn-row overflow-y-auto border-y border-kn-divider text-fs-14" data-testid="existing-sku-history">
        {data.items.slice(0, 12).map((r) => (
          <li key={r.round_id || `${r.sample_id}-${r.round_no}`} className="flex flex-wrap justify-between gap-x-3 py-1.5" data-testid={`existing-sku-history-${r.round_id}`}>
            <span className="min-w-0"><b>{r.sample_number}</b> {[r.type_code, r.supplier_name, r.performed_by || r.recorded_by].filter(Boolean).join(", ")}</span>
            <span className="font-semibold">{RESULT[r.result] || "Berjalan"}{r.score != null ? `, nilai ${r.score}` : ""}</span>
          </li>
        ))}
      </ul>
    </Bagian>
  );
}

function PartnerFields({ productId, supplierId, reason, onChange }) {
  const [partners, setPartners] = useState([]);
  // UAT 24 Okt (P4.6/P4-K1) — hanya pemasok BERKONTRAK untuk barang/induknya, lalu yang "pernah PO".
  useEffect(() => {
    if (!productId) { setPartners([]); return; }
    revalPartners({ product_id: productId }).then((r) => setPartners(r?.items || [])).catch(() => setPartners([]));
  }, [productId]);
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div>
        <Field label="Pemasok atau mitra yang diuji *">
          <KNSelect data-testid="existing-sku-supplier" className="field" value={supplierId} searchable
            options={[{ value: "", label: !productId ? "Pilih barangnya dulu" : partners.length ? "Pilih pemasok" : "Belum ada pemasok berkontrak atau pernah PO" },
              ...partners.map((p) => ({ value: p.id, label: [p.name, p.code, p.basis_label || p.partner_kind].filter(Boolean).join(", ") }))]}
            onValueChange={(v) => onChange({ supplierId: v })} />
        </Field>
        {partners.find((p) => p.id === supplierId)?.basis === "po_history" && (
          <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="existing-sku-po-history-note">Pemasok ini belum punya kontrak untuk barang ini. Kontraknya dibuat saat hasil uji lulus.</p>
        )}
      </div>
      <div>
        <Field label="Alasan uji ulang *">
          <input className="field" data-testid="existing-sku-reason" value={reason} onChange={(e) => onChange({ reason: e.target.value })} placeholder="Contoh: pemasok baru, keluhan pelanggan" />
        </Field>
        {reason.trim().length > 0 && reason.trim().length < REASON_MIN_LENGTH && (
          <p className="mt-1 text-fs-12 text-kn-warning-text" data-testid="existing-sku-reason-hint">Minimal {REASON_MIN_LENGTH} huruf.</p>
        )}
      </div>
    </div>
  );
}

export default function ExistingSkuSection({ product, onPick, supplierId = "", reason = "", onRevalChange }) {
  const [hist, setHist] = useState(null);
  useEffect(() => {
    setHist(null);
    if (!product?.id) return;
    labdipHistory({ product_id: product.id, type_code: "" }).then(setHist).catch(() => setHist({ items: [] }));
  }, [product?.id]);
  return (
    <div className="grid gap-3" data-testid="existing-sku-section">
      <Field label="Barang *">
        <ProductSelect value={product?.id || ""} valueName={product ? `${product.sku} — ${product.name}` : ""}
          stage="finished" label="Pilih barang" triggerTestId="existing-sku-select" onSelect={onPick} />
      </Field>
      <PartnerFields productId={product?.id || ""} supplierId={supplierId} reason={reason} onChange={onRevalChange} />
      {product && <SupplierEligibilityPanel productId={product.id} />}
      {product && <HistoryList data={hist} />}
    </div>
  );
}
