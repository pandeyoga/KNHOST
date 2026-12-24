/**
 * Deretan barang di atas katalog kasir (komputer & HP):
 *  · DeretanEtalase  — bagian sorotan yang disusun MD/Manajer (Penjualan › Sorotan Etalase) dan Produk Terlaris,
 *    berurutan, dari satu panggilan `/pos/sections` (gelombang besar G5-B; dulu PosFeatured + PosBestSellers).
 *  · PosRecommended  — "Rekomendasi untuk <pelanggan>" (keputusan pemilik P12-K1 b): produk berstok dengan desain /
 *    pattern / kategori yang sama dengan pembelian pelanggan itu.
 * Harga di setiap kartu = HARGA YANG BERLAKU untuk pelanggan yang dipilih, dari server (`harga`: khusus → pelanggan → PT →
 * umum), sama dengan katalog dan pesanan. Deretan yang mati atau kosong tidak dirender.
 */
import { useEffect, useState } from "react";
import { Flame, Plus, Sparkles, Star } from "lucide-react";
import Button from "../../components/Button";
import TitikWarna from "../../components/TitikWarna";
import { fetchRecommendations, fetchSections, recToProduct } from "./posApi";
import { pickPrice } from "../../hooks/useEffectivePrices";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { onImageError, productImage } from "../../utils/productImage";
import { displaySku, maskedSkuTitle } from "./skuDisplay";

/** Harga berlaku satu kartu untuk 1 satuan. */
export function hargaKartu(p, priceMap = {}) {
  const h = pickPrice(p.harga || priceMap[p.product_id], 1);
  return Number(h?.price ?? p.price ?? 0);
}

export function ProductStrip({ title, hint, icon: Icon, warna = "text-kn-action", items, loading, onAdd, priceMap, testId, badge }) {
  if (!loading && !(items || []).length) return null;
  return (
    <section data-testid={testId} className="mb-3">
      <header className="mb-2 flex flex-wrap items-center gap-x-1.5 px-1">
        <Icon size={15} className={warna} aria-hidden="true" />
        <h2 className="text-fs-14 font-semibold text-kn-text">{title}</h2>
        {hint && <span className="text-fs-12 text-kn-text-2">{hint}</span>}
      </header>
      <div className="no-scrollbar flex gap-2.5 overflow-x-auto pb-1">
        {loading
          ? Array.from({ length: 4 }).map((_, i) => <div key={i} className="h-44 w-40 shrink-0 animate-pulse rounded-xl bg-kn-neutral-soft" />)
          : items.map((p, i) => {
              const oos = Number(p.available_qty || 0) <= 0;
              const harga = hargaKartu(p, priceMap);
              const lencana = badge?.(p, i);
              return (
                <article key={p.product_id} data-testid={`${testId}-${p.product_id}`} className="flex w-40 shrink-0 flex-col overflow-hidden rounded-xl border border-kn-divider bg-white">
                  <img src={productImage(p)} onError={onImageError} alt={p.product_name} className="h-20 w-full object-cover" loading="lazy" />
                  <div className="flex flex-1 flex-col p-2">
                    <p className="truncate text-fs-12 text-kn-text-2" title={maskedSkuTitle(p.sku)}>{displaySku(p.sku)}</p>
                    <h3 className="line-clamp-2 text-fs-12 font-semibold leading-tight">{p.product_name}</h3>
                    {p.color && <p className="mt-0.5 flex min-w-0 items-center gap-1 text-fs-12 text-kn-text-2"><TitikWarna barang={p} ukuran={12} /><span className="truncate">{p.color}</span></p>}
                    {lencana && <p className="truncate text-fs-12 font-medium text-kn-warning-text" title={lencana}>{lencana}</p>}
                    <p data-testid={`${testId}-harga-${p.product_id}`} className="mt-auto pt-1 text-fs-13 font-semibold tabular-nums">
                      {formatCurrency(harga)}
                      {harga !== Number(p.price || 0) && Number(p.price) > 0 && (
                        <span className="ml-1 font-normal text-fs-12 text-kn-text-2 line-through">{formatCurrency(p.price)}</span>
                      )}
                    </p>
                    <Button kecil icon={Plus} className="mt-1.5 w-full" disabled={oos} testId={`${testId}-add-${p.product_id}`}
                      onClick={() => onAdd(recToProduct(p), 1, p.base_unit)}>{oos ? "Habis" : "Tambah"}</Button>
                  </div>
                </article>
              );
            })}
      </div>
    </section>
  );
}

function useStrip(loader, deps) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let on = true;
    setLoading(true);
    loader().then((d) => { if (on) setItems(d); }).catch(() => { if (on) setItems([]); }).finally(() => { if (on) setLoading(false); });
    return () => { on = false; };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { items, loading };
}

export function DeretanEtalase({ entityId, customerId = "", onAdd }) {
  const { items: bagian, loading } = useStrip(() => fetchSections(entityId, customerId), [entityId, customerId]);
  if (loading) return <ProductStrip title="Memuat sorotan…" icon={Star} items={[]} loading testId="etalase-memuat" />;
  return bagian.map((b) => (b.jenis === "terlaris"
    ? <ProductStrip key={b.id} title={b.nama} hint={b.window_days ? `${b.window_days} hari terakhir` : ""} icon={Flame} warna="text-kn-warning-text"
        items={b.barang} onAdd={onAdd} testId="pos-best-sellers" badge={(p, i) => `#${i + 1}, ${p.order_count} pesanan`} />
    : <ProductStrip key={b.id} title={b.nama} hint={b.selesai ? `sampai ${formatDate(b.selesai)}` : ""} icon={Star} items={b.barang}
        onAdd={onAdd} testId={`etalase-${b.id}`} badge={(p) => p.catatan} />));
}

export function PosRecommended({ entityId, customer, onAdd }) {
  const cid = customer?.id || "";
  const { items, loading } = useStrip(() => (cid ? fetchRecommendations(cid, entityId) : Promise.resolve([])), [entityId, cid]);
  if (!cid) return null;
  return <ProductStrip title={`Rekomendasi untuk ${customer?.name || "pelanggan"}`} hint="dari desain & kategori yang pernah dibeli"
    icon={Sparkles} warna="text-kn-special-text" items={items} loading={loading} onAdd={onAdd} testId="pos-recommended"
    badge={(p) => p.reason} />;
}
