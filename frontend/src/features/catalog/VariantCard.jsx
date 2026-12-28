import { ImageOff, Lock } from "lucide-react";
import { mediaUrl } from "../../components/ProductGallery";
import { formatCurrency } from "../../utils/formatters";
import QtyDual from "../../components/QtyDual";
import { variantLabel } from "../../utils/variants";
import ProductColorChip from "../../components/ProductColorChip";
import TitikWarna from "../../components/TitikWarna";
import StatusBadge from "../../components/StatusBadge";

const LIFECYCLE = { produksi: ["Produksi", "success"], sampling: ["Sampling", "warning"], konsep: ["Konsep", "neutral"], arsip: ["Arsip", "neutral"] };

/** Kartu varian bergambar untuk daftar "Kombinasi varian". */
export const VariantCard = ({ variant: v, active, stock, onSelect, pemasok = "" }) => {
  const approved = (v.media || []).filter(m => m.status === "approved" && !m.deleted);
  const cover = approved.find(m => m.id === v.cover_media_id) || approved[0];
  const src = cover ? mediaUrl(cover.url) : v.image;
  const [lcLabel, lcTone] = v.status === "inactive" ? ["Nonaktif", "danger"] : (LIFECYCLE[v.lifecycle] || LIFECYCLE.produksi);
  const kinds = approved.reduce((acc, m) => ({ ...acc, [m.kind]: (acc[m.kind] || 0) + 1 }), {});
  return <button type="button" data-testid={`catalog-select-${v.id}`} className={`variant-card${active ? " active" : ""}`} onClick={onSelect} aria-pressed={active}>
    <span className="variant-card-thumb">{src ? <img src={src} alt={variantLabel(v)} loading="lazy" /> : <ImageOff size={18} strokeWidth={1.2} />}
      <TitikWarna barang={v} nama={v.color_name || v.color} ukuran={12} className="absolute bottom-1.5 left-1.5" /></span>
    <span className="variant-card-body">
      <span className="variant-card-sku">{v.sku}</span>
      {v.color_ref && <ProductColorChip product={v} compact className="mt-0.5" />}
      {v.exclusive_customer_id && <span className="mt-0.5 inline-flex w-fit items-center gap-1 rounded-full bg-kn-warning-text px-1.5 py-px text-fs-12 font-bold text-white" data-testid={`catalog-customer-exclusive-${v.id}`}><Lock size={9} /> Eksklusif: {v.exclusive_customer_name || "pelanggan OD"}</span>}
      <strong>{variantLabel(v)}</strong>
      {pemasok && <span data-testid={`catalog-variant-pemasok-${v.id}`} className="text-fs-12 text-kn-text-2">{pemasok}</span>}
      <span className="variant-card-meta">
        <b>{formatCurrency(v.price)}</b>
        <StatusBadge tone={lcTone} label={lcLabel} />
      </span>
      <span className="variant-card-foot">
        {/* FIX-2 (B3a STK-1) — dulu selalu "0 tersedia" (field saldo salah); kini dua angka, roll dulu lalu panjang. */}
        {stock ? <span data-testid={`catalog-variant-stock-${v.id}`} title="Tersedia: angka 1 = cakupan Anda, angka 2 = semua PT">
          Tersedia <QtyDual rolls={stock.stock_figures?.local?.rolls ?? stock.rolls} measure={stock.stock_figures?.local?.qty ?? stock.available} unit={stock.stock_figures?.unit || ""} />
          {stock.stock_figures && <> · semua PT <QtyDual rolls={stock.stock_figures.global.rolls} measure={stock.stock_figures.global.qty} unit={stock.stock_figures.unit || ""} /></>}
        </span> : <span>Stok memuat…</span>}
        <span className="variant-card-kinds">{kinds.photo ? `${kinds.photo} foto` : "tanpa foto"}{kinds.mockup ? ` · ${kinds.mockup} mockup` : ""}{kinds.artwork ? ` · ${kinds.artwork} artwork` : ""}</span>
      </span>
      {((v.supplier_codes || []).length > 0 || v.source_name || v.source_color) && <span data-testid={`catalog-supplier-alias-${v.id}`} className="variant-card-alias">supplier: {[(v.supplier_codes || []).map(c => c.supplier_sku).join(", "), (v.supplier_codes || [])[0]?.supplier_item_name || v.source_name, (v.supplier_codes || [])[0]?.supplier_color || v.source_color].filter(Boolean).join(" · ")}</span>}
    </span>
  </button>;
};
