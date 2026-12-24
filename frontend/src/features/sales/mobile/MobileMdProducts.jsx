/**
 * MobileMdProducts — master produk versi HP MD: cari, rincian + stok per gudang, ubah SKU.
 * Diekstrak dari MobileMdViews.jsx tanpa perubahan isi (fase 3 · P7, batas 500 baris per berkas).
 *
 * Fase 4 · R1 — form HP "Ubah nama / harga dasar" (2 isian TANPA label) DIGANTI form desktop Katalog › "Ubah SKU"
 * (`catalog/VariantEditor`): kode SKU (terkunci), nama varian, nama & warna versi supplier, harga jual dasar, status,
 * produk unggulan (urutan · tampil sampai · label), deskripsi — semua berlabel. Induk + varian dibaca dari
 * `/product-templates/{id}` SAMA dengan desktop, jadi isian harga = harga DASAR (dulu HP memakai `price` daftar
 * `/products` yang bisa berupa harga efektif PT → tersimpan sebagai harga dasar). Sesudah simpan daftar dimuat ulang.
 */
import ProductColorTriad from "../../../components/ProductColorTriad";
import { useEffect, useState } from "react";
import { Package, Pencil, Search } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import ErrorNotice from "../../../components/ErrorNotice";
import { useDaftarLanjut, useSaringanKatalog } from "../../../hooks/useKatalog";
import { Back, Chips, Notice, list } from "./mdMobileParts";
import { VariantEditor } from "../../catalog/VariantEditor";
import { catalogApi, catalogError } from "../../catalog/catalogApi";
import StockFigures from "../../../components/StockFigures";

// Daftar ratusan varian dirender bertahap (bukan 283 baris sekaligus di HP).
const PAGE = 40;

function ProductDetail({ product, canEdit, bolehSorot, onBack, onSaved }) {
  const [sb, setSb] = useState(null);
  const [edit, setEdit] = useState(null);   // { template, variant } — sama dengan desktop CatalogWorkspace
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { axios.get(`${API}/products/${product.id}/stock-breakdown`).then((r) => setSb(r.data)).catch(() => setSb({})); }, [product.id]);
  const openEdit = async () => {
    setBusy(true); setMsg(null);
    try {
      const fam = product.template_id ? await catalogApi.detail(product.template_id) : null;
      const variant = (fam?.variants || []).find((v) => v.id === product.id);
      const basePrice = product.global_price ?? product.price;
      setEdit({
        template: fam || { name: product.name, base_price: basePrice, description: product.description || "" },
        variant: variant || { ...product, price: basePrice },
      });
    } catch (e) { setMsg({ ok: false, text: catalogError(e) }); } finally { setBusy(false); }
  };
  const bal = sb?.balances || sb?.warehouses || [];
  return (
    <div className="space-y-2" data-testid="m-md-product-detail">
      <Back label="Produk" onClick={onBack} testId="m-md-product-back" />
      <ProductColorTriad product={product} compact showSupplier />
      <div className="m-card p-4">
        {product.image && <img src={product.image} alt={product.name} className="mb-2 h-40 w-full rounded-xl object-cover" />}
        <p className="text-[15px] font-bold" data-testid="m-md-product-name">{product.name}</p>
        <p className="text-[11.5px] m-muted">{product.sku} · {product.category || "-"} · {product.fabric_type || ""}</p>
        <p className="mt-1 text-[16px] font-bold tabular-nums" data-testid="m-md-product-price">{formatCurrency(product.price)} <span className="text-[11px] font-normal m-muted">/ {product.base_unit}</span></p>
        {/* FIX-2 — dua angka {LOKAL, GLOBAL} (ketuk → rincian); dulu satu angka grup tanpa keterangan cakupan. */}
        {product.stock_figures ? (
          <StockFigures size="lg" className="mt-2" testId="m-md-product-figures" unit={product.stock_figures.unit || product.base_unit}
            local={product.stock_figures.local} global={product.stock_figures.global}
            localLabel={product.stock_scope_label || "Cakupan saya"} globalLabel="Total grup (semua PT)" productIds={[product.id]} />
        ) : <p className="text-[14px]">Tersedia {formatQty(product.available_qty)} {product.base_unit}</p>}
        {canEdit && (<>
          <button className="secondary-button mt-2 flex w-full items-center justify-center gap-1.5 py-2.5 text-[12px]" disabled={busy} onClick={openEdit} data-testid="m-md-product-edit">
            <Pencil size={13} /> {busy ? "Memuat…" : "Ubah SKU"}
          </button>
          <p className="mt-1 text-[11px] m-muted">Perubahan harga dasar tercatat di audit; harga per pelanggan/PT tetap lewat daftar harga.</p>
        </>)}
      </div>
      <Notice msg={msg} testId="m-md-product-msg" />
      {edit && <VariantEditor bolehSorot={bolehSorot} template={edit.template} product={edit.variant} onClose={() => setEdit(null)}
        onSaved={async () => { setEdit(null); setMsg({ ok: true, text: "SKU tersimpan." }); await onSaved?.(); }} />}
      <div className="m-card p-3" data-testid="m-md-product-stock">
        <p className="mb-1 text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">Stok per gudang</p>
        {sb === null && <p className="text-xs m-muted">Memuat…</p>}
        {sb && bal.length === 0 && <p className="text-xs m-muted">Belum ada stok.</p>}
        {bal.map((b, i) => <div key={i} className="flex justify-between py-0.5 text-[12px]"><span>{b.warehouse_name || b.warehouse_id}</span><span className="tabular-nums">{formatQty(b.available_qty ?? b.quantity)} {product.base_unit}</span></div>)}
      </div>
    </div>
  );
}

export function MobileMdProducts({ canEdit, bolehSorot = false }) {
  // G5-D — cari & kategori di server, bertahap 40 baris (dulu berhenti di 500 barang tanpa memberi tahu).
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [sel, setSel] = useState(null);
  const daftar = useDaftarLanjut({ jalur: "/products", pageSize: PAGE, params: { q: q.trim(), category: cat } });
  const { categories: cats } = useSaringanKatalog({ jual: false });
  const muatSatu = async (id) => {
    daftar.muatUlang();
    const r = await axios.get(`${API}/products`, { params: { ids: id, include_superseded: true, page: 1, page_size: 1 } }).catch(() => null);
    const p = list(r?.data?.items || r?.data).find((x) => x.id === id);
    if (p) setSel(p);
  };
  if (sel) return <ProductDetail bolehSorot={bolehSorot} product={sel} canEdit={canEdit} onBack={() => setSel(null)} onSaved={() => muatSatu(sel.id)} />;
  const shown = daftar.items;
  const awal = daftar.loading && shown.length === 0;
  return (
    <div className="space-y-2" data-testid="m-md-products">
      {daftar.error && <ErrorNotice message={daftar.error} onRetry={daftar.muatUlang} testId="m-md-products-load-error" />}
      <div className="m-card flex items-center gap-2 px-3 py-2"><Search size={15} className="m-muted" /><input className="w-full bg-transparent text-sm outline-none" placeholder="Cari produk / SKU" value={q} onChange={(e) => setQ(e.target.value)} data-testid="m-md-products-search" /></div>
      <Chips items={[["", "Semua"], ...cats.map((c) => [c, c])]} value={cat} onChange={setCat} prefix="m-md-products-cat" />
      {awal && <p className="text-xs m-muted">Memuat…</p>}
      {!awal && !daftar.error && <p className="px-1 text-[11px] m-muted" data-testid="m-md-products-count">{daftar.total.toLocaleString("id-ID")} produk{daftar.hasMore ? ` · menampilkan ${shown.length} pertama` : ""}</p>}
      {!awal && !daftar.error && shown.length === 0 && <p className="py-8 text-center text-xs m-muted">Tidak ada produk yang cocok.</p>}
      {shown.map((p) => (
        <button key={p.id} className="m-card m-press flex w-full items-center gap-3 p-2.5 text-left" onClick={() => setSel(p)} data-testid={`m-md-product-${p.id}`}>
          {p.image ? <img src={p.image} alt="" className="h-12 w-12 shrink-0 rounded-lg object-cover" />
            : <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg bg-[#F2F3F5]" title="Belum ada foto"><Package size={18} className="text-[#C7C7CC]" /></span>}
          <div className="min-w-0 flex-1"><p className="truncate text-[13px] font-bold">{p.name}</p><p className="truncate text-[11px] m-muted">{p.sku} · {p.category || "-"}</p></div>
          <div className="shrink-0 text-right">
            {/* G1-I (X1-18) — tanpa harga, barang tidak bisa dipesan: MD harus melihatnya di daftar. */}
            {Number(p.price) === 0 ? <p className="whitespace-nowrap text-fs-12 font-bold text-kn-warning-text" data-testid={`m-md-product-tanpa-harga-${p.id}`}>Harga belum ada</p>
              : <p className="whitespace-nowrap text-[12.5px] font-bold tabular-nums">{formatCurrency(p.price)}<span className="text-[11px] font-normal m-muted">/{p.base_unit || "unit"}</span></p>}
            <p className="whitespace-nowrap text-[11px] m-muted">tersedia {formatQty(p.available_qty)} {p.base_unit}</p>
          </div>
        </button>
      ))}
      {daftar.hasMore && (
        <button className="secondary-button min-h-[44px] w-full py-2.5 text-[12px]" disabled={daftar.loading} onClick={daftar.muatLagi} data-testid="m-md-products-more">
          {daftar.loading ? "Memuat…" : `Tampilkan ${Math.min(PAGE, daftar.total - shown.length)} produk lagi`}
        </button>
      )}
    </div>
  );
}
