import { useEffect, useMemo, useState } from "react";
import { Repeat, Plus } from "lucide-react";
import { IconButton } from "../../components/Button";
import { Kotak, Pesan } from "../../components/Kotak";
import axios, { API } from "../../services/apiClient";
import { usePosHighlights } from "./posApi";
import { useBarangPerId } from "../../hooks/useKatalog";
import { useEffectivePrices } from "../../hooks/useEffectivePrices";
import { formatCurrency } from "../../utils/formatters";
import { onImageError, productImage } from "../../utils/productImage";

/** EPIC5 — "Sering dibeli customer ini" (reorder cepat). */
export function ReorderStrip({ customer, onAdd, entityId = "" }) {
  const hl = usePosHighlights(entityId);   // UAT 24 Okt (P12.1) — bisa dimatikan per PT
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!customer?.id) { setItems([]); return undefined; }
    let cancelled = false;
    setLoading(true);
    axios.get(`${API}/sales-orders/frequent-products`, { params: { customer_id: customer.id, limit: 8 } })
      .then((r) => { if (!cancelled) setItems(Array.isArray(r.data) ? r.data : []); })
      .catch(() => { if (!cancelled) setItems([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [customer]);

  // G5-D — ketersediaan & harga terkini ditanyakan hanya untuk barang di jalur ini (dulu dari daftar semua barang).
  const ids = useMemo(() => items.map((i) => i.id), [items]);
  const byId = useBarangPerId(ids, { entity_id: entityId });
  const { priceMap } = useEffectivePrices({ customerId: customer?.id || "", entityId, productIds: ids });

  if (!hl.reorder?.enabled || !customer?.id || (!loading && items.length === 0)) return null;

  return (
    <Kotak testId="reorder-strip" className="mb-4" ikon={Repeat} judul={`Sering dibeli ${customer.name}`}>
      {loading ? <Pesan>Memuat riwayat…</Pesan> : (
        <div className="flex gap-2 overflow-x-auto pb-1">
          {items.filter((it) => !byId[it.id]?.superseded_by).map((it) => {   /* PREP-A — SKU tergantikan tidak ditawarkan */
            const live = byId[it.id] || it;
            const unit = it.reorder_last_unit || live.base_unit || "meter";
            return (
              <div key={it.id} data-testid={`reorder-item-${it.id}`} className="flex min-w-[220px] items-center gap-2 rounded-md border border-kn-divider p-2">
                <img src={productImage(live)} onError={onImageError} alt={live.name} className="h-12 w-12 rounded-md object-cover" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-fs-13 font-semibold">{live.name}</p>
                  {/* F1b — harga efektif pelanggan (harga langganan/khusus) bila ada. */}
                  <p className="text-fs-12 text-kn-text-2 tabular-nums">
                    {formatCurrency(priceMap[live.id]?.price != null ? priceMap[live.id].price : live.price)}/{live.base_unit}, {it.reorder_count} kali
                  </p>
                </div>
                <IconButton icon={Plus} kecil label={`Tambah ${live.name}`} testId={`reorder-add-${it.id}`} onClick={() => onAdd(live, 1, unit)} />
              </div>
            );
          })}
        </div>
      )}
    </Kotak>
  );
}
