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
import { useEffect, useState } from "react";
import { Pencil } from "lucide-react";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import ProductColorTriad from "../../../components/ProductColorTriad";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SaringHp from "../../../components/SaringHp";
import StockFigures from "../../../components/StockFigures";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import { usePagedList } from "../../../hooks/usePagedList";
import { useSaringanKatalog } from "../../../hooks/useKatalog";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { VariantEditor } from "../../catalog/VariantEditor";
import { catalogApi, catalogError } from "../../catalog/catalogApi";
import { MASTER_PRODUCT_CSV } from "../../admin/useMasterCustomers";
import { DaftarNilai } from "../../purchasing/daftarBagian";
import { Back, Kotak, list, Notice } from "./mdMobileParts";

/** Stok di daftar: PT aktif dulu, total grup ditulis terpisah (dulu "tersedia" ternyata stok semua PT). */
export function stokDuaAngka(p) {
  const f = p?.stock_figures;
  const satuan = f?.unit || p?.base_unit || "";
  if (!f?.local) return { sendiri: `${formatQty(p?.available_qty || 0)} ${satuan}`.trim(), grup: "" };
  return { sendiri: `${formatQty(f.local.qty || 0)} ${satuan}`.trim(), grup: `grup ${formatQty(f.global?.qty || 0)} ${satuan}`.trim() };
}

function ProductDetail({ product, canEdit, bolehSorot, permissions, onBack, onSaved }) {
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
    <div className="space-y-3" data-testid="m-md-product-detail">
      <Back label="Produk" onClick={onBack} testId="m-md-product-back" judul="Produk" />
      <Notice msg={msg} testId="m-md-product-msg" onDismiss={() => setMsg(null)} />
      <Kotak>
        {product.image && <img src={product.image} alt={product.name} className="mb-3 h-40 w-full rounded-lg object-cover" />}
        <p className="text-fs-16 font-semibold" data-testid="m-md-product-name">{product.name}</p>
        <p className="mt-0.5 text-kn-text-2">{[product.sku, product.category, product.fabric_type].filter(Boolean).join(", ")}</p>
        <p className="mt-1 text-fs-20 font-semibold tabular-nums" data-testid="m-md-product-price">{formatCurrency(product.price)} <span className="text-fs-14 font-normal text-kn-text-2">per {product.base_unit}</span></p>
        {/* FIX-2 — dua angka {LOKAL, GLOBAL} (ketuk → rincian); dulu satu angka grup tanpa keterangan cakupan. */}
        {product.stock_figures ? (
          <StockFigures size="lg" className="mt-2" testId="m-md-product-figures" unit={product.stock_figures.unit || product.base_unit}
            local={product.stock_figures.local} global={product.stock_figures.global}
            localLabel={product.stock_scope_label || "PT saya"} globalLabel="Total grup" productIds={[product.id]} />
        ) : <p>Tersedia {formatQty(product.available_qty)} {product.base_unit}</p>}
        <div className="mt-3"><ProductColorTriad product={product} compact showSupplier /></div>
        {canEdit && <Button className="mt-3 w-full" icon={Pencil} sibuk={busy} onClick={openEdit} testId="m-md-product-edit" title="Harga per pelanggan atau PT tetap diatur di daftar harga">Ubah SKU</Button>}
      </Kotak>
      {edit && <VariantEditor permissions={permissions} bolehSorot={bolehSorot} template={edit.template} product={edit.variant} onClose={() => setEdit(null)}
        onSaved={async () => { setEdit(null); setMsg({ ok: true, text: "SKU tersimpan." }); await onSaved?.(); }} />}
      <Kotak judul="Stok per gudang" testId="m-md-product-stock">
        {sb === null ? <p className="text-kn-text-2">Memuat…</p> : bal.length === 0 ? <p className="text-kn-text-2">Belum ada stok.</p>
          : <DaftarNilai kolom={1} isi={bal.map((b) => [b.warehouse_name || b.warehouse_id, `${formatQty(b.available_qty ?? b.quantity)} ${product.base_unit}`])} />}
      </Kotak>
    </div>
  );
}

export function MobileMdProducts({ canEdit, bolehSorot = false, permissions }) {
  // G5-D — cari, kategori, dan halaman dikerjakan server (dulu berhenti di 500 barang pertama tanpa memberi tahu).
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [sel, setSel] = useState(null);
  const daftar = usePagedList("/products", { pageSize: 40, search: q, params: cat ? { category: cat } : {} });
  const { categories } = useSaringanKatalog({ jual: false });
  const cats = [...categories].sort();
  const muatSatu = async (id) => {
    daftar.refresh({ quiet: true });
    const r = await axios.get(`${API}/products`, { params: { ids: id, include_superseded: true, page: 1, page_size: 1 } }).catch(() => null);
    const p = list(r?.data?.items || r?.data).find((x) => x.id === id);
    if (p) setSel(p);
  };
  if (sel) return <ProductDetail bolehSorot={bolehSorot} permissions={permissions} product={sel} canEdit={canEdit} onBack={() => setSel(null)} onSaved={() => muatSatu(sel.id)} />;
  return (
    <div className="space-y-3" data-testid="m-md-products">
      <ListToolbar testId="m-md-products-toolbar" count={<span data-testid="m-md-products-count">{daftar.total.toLocaleString("id-ID")} produk</span>}>
        <SearchInput testId="m-md-products-search" placeholder="Cari nama atau kode" value={q} onChange={setQ} />
        <SaringHp testId="m-md-products-saring" aktif={cat ? 1 : 0} onReset={() => setCat("")}>
          <FilterSelect testId="m-md-products-cat" ariaLabel="Kategori" value={cat} onChange={(v) => setCat(v || "")} options={[{ key: "", label: "Semua kategori" }, ...cats.map((c) => ({ key: c, label: c }))]} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="m-md-produk" what="produk" rows={daftar.items} rowTestId={(p) => `m-md-product-${p.id}`} loading={daftar.loading} error={daftar.error} onRetry={daftar.refresh}
        filtered={Boolean(q || cat)} onReset={() => { setQ(""); setCat(""); }} onRowClick={setSel} empty="Belum ada produk."
        columns={[
          { key: "name", header: "Produk", mobile: "title" },
          { key: "harga", header: "Harga", mobile: "amount", align: "right", render: (p) => (Number(p.price) === 0   // G1-I (X1-18) — tanpa harga, barang tidak bisa dipesan: MD harus melihatnya di daftar
            ? <span className="font-semibold text-kn-warning-text" data-testid={`m-md-product-tanpa-harga-${p.id}`}>Harga belum ada</span>
            : <>{formatCurrency(p.price)}<span className="text-fs-12 font-normal text-kn-text-2"> /{p.base_unit || "unit"}</span></>) },
          { key: "sku", header: "Kode", mobile: "subtitle" },
          { key: "stok", header: "Stok PT saya", mobile: "badge", align: "right",
            render: (p) => { const s = stokDuaAngka(p); return <span className="text-fs-12 tabular-nums" data-testid={`m-md-product-stok-${p.id}`}><b>{s.sendiri}</b>{s.grup && <span className="text-kn-text-2">, {s.grup}</span>}</span>; } },
        ]}
        footer={daftar.total > 40 ? <PaginationBar {...propHalaman(daftar)} pageSizeOptions={[40, 100]} label="produk" testId="m-md-products-halaman"
          exportSpec={{ tabel: true }} exportConfig={{ columns: MASTER_PRODUCT_CSV, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "produk" }} /> : null} />
    </div>
  );
}
