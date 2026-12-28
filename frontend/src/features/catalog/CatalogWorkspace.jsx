import ProductColorTriad from "../../components/ProductColorTriad";
import { cloneElement, isValidElement, useCallback, useEffect, useState } from "react";
import { Images, Layers3, Link2, MoreHorizontal, Package, Pencil, Plus, Wrench } from "lucide-react";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import { DetailHeader } from "../../components/DetailParts";
import StatusBadge from "../../components/StatusBadge";
import { mediaUrl, ProductGallery } from "../../components/ProductGallery";
import { onImageError } from "../../utils/productImage";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatCurrency } from "../../utils/formatters";
import { askConfirm } from "../../services/confirmService";
import { openConfig } from "../settings/config/configDeepLink";
import { openRnd } from "../rnd/rndDeepLink";
import { catalogApi, catalogChanged, catalogError } from "./catalogApi";
import { FamilyForm } from "./FamilyForm";
import { GenerateVariants } from "./GenerateVariants";
import { VariantEditor } from "./VariantEditor";
import { VariantMedia } from "./VariantMedia";
import { ProductRelations } from "./ProductRelations";
import { LinkExistingVariant } from "./LinkExistingVariant";
import { FamilyHero } from "./FamilyHero";
import FamilyDesignBar from "./FamilyDesignBar";
import { VariantCard } from "./VariantCard";
import { VariantHeader } from "./VariantHeader";
import { FamilyInfoTab } from "./FamilyInfoTab";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import { CatalogFilters, emptyCatalogFilters } from "./CatalogFilters";
import { CatalogMenu } from "./CatalogMenu";
import MasterDataTools, { availableTools } from "./MasterDataTools";   // M20 — alat admin data master (bukan layar kerja)
import FamilyRoutesTab from "./FamilyRoutesTab";   // MP-T1 — rute produk per artikel per PT
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { axesText, useCatalogLabels } from "./catalogLabels";   // G4-19
import { isIndukKodeBaru, sebutanPemasok } from "./kodeProduk";
import "./catalog.css";

const PAGE = 24;
const KUNCI_TAMPILAN = "kn-katalog-tampilan";
const satuanInduk = t => (t.price_unit ? ` per ${t.price_unit}` : "");
/** "Rp 15.000 sampai Rp 17.000 per yard": rentang harga varian beserta satuannya. */
const hargaInduk = t => `${formatCurrency(t.price_min || 0)}${t.price_max > t.price_min ? ` sampai ${formatCurrency(t.price_max)}` : ""}${satuanInduk(t)}`;
const KOLOM_UNDUH = [
  { key: "name", header: "Produk" }, { key: "sku_prefix", header: "Awalan SKU" }, { key: "category", header: "Kategori" },
  { key: "variant_count", header: "Varian", type: "int" }, { key: "price_min", header: "Harga terendah", type: "num" },
  { key: "price_max", header: "Harga tertinggi", type: "num" }, { key: "price_unit", header: "Satuan harga" },
];

/** Foto kecil di baris tabel; tanpa foto = kotak kosong supaya nama tetap sejajar. */
function FotoKecil({ induk }) {
  const barang = induk.cover_product || induk;
  const foto = (barang.media || []).filter(m => m.status === "approved" && !m.deleted);
  const src = mediaUrl((foto.find(m => m.id === barang.cover_media_id) || foto[0])?.url || barang.image);
  return <span className="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded border border-kn-divider bg-kn-neutral-soft text-kn-text-2">
    {src ? <img src={src} alt="" loading="lazy" onError={onImageError} className="h-full w-full object-cover" /> : <Package size={16} aria-hidden="true" />}
  </span>;
}

/**
 * Produk & Varian — katalog induk produk (artikel) + rincian induk.
 *
 * Pola UI 16 Nov (`docs/blueprint/04_POLA_UI.md`; masukan pemilik M20 "sangat kacau sekali, hancur" & M22 "UI rincian
 * per produk masih sangat kacau"):
 *  · DAFTAR (templat A): tabel dengan foto kecil (galeri foto bisa dipilih, diingat per peramban); bilah = cari · saringan · "Alat data
 *    master ▾" · "+ Tambah produk". Alat admin (Data SKU & impor, tata kelola/preview legacy, lembar kerja perbaikan,
 *    sumber restock) tidak lagi terbuka di atas katalog — pindah ke halaman `MasterDataTools`, hanya untuk pemegang
 *    izinnya (syarat sama dengan dulu).
 *  · RINCIAN (templat C): kepala = nama · prefix SKU · status · aksi (aksi jarang di "Lainnya ▾"); ringkasan tanpa
 *    kartu angka kosong; label tahap/jenis kain ringkas; peringatan mutu data satu baris kecil bertautan perbaikan.
 */
export default function CatalogWorkspace({ currentUser, selectedEntity, focus, legacyView }) {
  const { fabricShort, stageShort } = useCatalogLabels();   // G4-19 / M22 — label manusia (bukan "woven")
  const [meta, setMeta] = useState(null); const [items, setItems] = useState([]); const [total, setTotal] = useState(0);
  const [query, setQuery] = useState(""); const [page, setPage] = useState(0); const [loading, setLoading] = useState(true);
  const [family, setFamily] = useState(null); const [selectedId, setSelectedId] = useState(""); const [summary, setSummary] = useState(null);
  const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const [modal, setModal] = useState(""); const [tab, setTab] = useState("variants");
  const [tool, setTool] = useState("");
  const [galeri, setGaleri] = useState(() => { try { return localStorage.getItem(KUNCI_TAMPILAN) === "galeri"; } catch { return false; } });
  const [filters, setFilters] = useState(emptyCatalogFilters); const [suppliers, setSuppliers] = useState([]);
  const lihatPemasok = can(currentUser?.permissions, "supplier", "view");   // G2-B — tanpa izinnya daftar pemasok tidak diminta (dulu 403)
  useEffect(() => { if (lihatPemasok) axios.get(`${API}/suppliers`).then(r => setSuppliers(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => setSuppliers([])); }, [lihatPemasok]);
  // PR-T7 (#9) — hapus permanen master = `product.view` + `product.retire` (DELETE /master/{kind}/{id}/purge → may_retire).
  const canPurge = can(currentUser?.permissions, "product", "view") && can(currentUser?.permissions, "product", "retire");
  const caps = meta?.permissions || {};
  const canAudit = can(currentUser?.permissions, "audit", "view");
  const canExport = can(currentUser?.permissions, "product", "export");
  const toolAccess = { canUpdate: !!caps.update, canExport, hasLegacy: !!legacyView };
  const tools = availableTools(toolAccess);
  const load = useCallback(async () => { setLoading(true); setError(""); try { const [m, d] = await Promise.all([catalogApi.meta(), catalogApi.list({ search: query, offset: page * PAGE, limit: PAGE, paginate: true, ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) })]); setMeta(m); setItems(d.items); setTotal(d.total); } catch (e) { setError(catalogError(e)); } finally { setLoading(false); } }, [query, page, selectedEntity, filters]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);
  const open = useCallback(async (id, pid = "") => { setTool(""); setError(""); setSummary(null); try { const d = await catalogApi.detail(id); setFamily(d); setSelectedId(pid || d.variants[0]?.id || ""); const s = await catalogApi.summary(id); setSummary(s); } catch (e) { setError(catalogError(e)); } }, []);
  useEffect(() => { setFamily(null); setSelectedId(""); setSummary(null); }, [selectedEntity]);
  useEffect(() => { if (focus?.templateId) open(focus.templateId, focus.productId).then(() => focus.ubah && setModal("variant")); }, [focus, open]);
  const refresh = async () => { catalogChanged(); await load(); if (family) await open(family.id, selectedId); };
  const selected = family?.variants.find(v => v.id === selectedId) || family?.variants[0];
  const stock = summary?.variants.find(v => v.id === selected?.id);
  const saringan = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  // Unduh mengambil semua hasil saringan bertahap (server memberi paling banyak 500 induk sekali minta).
  const unduhSemua = async () => {
    const semua = [];
    for (;;) {
      const d = await catalogApi.list({ search: query, offset: semua.length, limit: 500, paginate: true, ...saringan });
      semua.push(...d.items);
      if (!d.items.length || semua.length >= d.total) return semua;
    }
  };
  const buka = t => { setTab("variants"); open(t.id); };
  const jenisKain = t => [t.category, fabricShort(t.fabric_type)].filter(Boolean).join(", ") || "—";
  const pilihTampilan = v => { setGaleri(v === "galeri"); try { localStorage.setItem(KUNCI_TAMPILAN, v); } catch { /* pilihan hanya untuk sesi ini */ } };

  // KODE (22 Des) — "Data SKU & impor" tidak membuat produk sendiri: tombolnya membuka formulir Induk Artikel di sini.
  const legacy = isValidElement(legacyView) ? cloneElement(legacyView, { onCreateFamily: () => { setTool(""); setModal("create"); } }) : legacyView;
  if (tool && tools.some(t => t.key === tool)) return <MasterDataTools tool={tool} access={toolAccess} legacyView={legacy} onTool={setTool} onBack={() => { setTool(""); load(); }}
    onOpenFamily={(id, nextTab) => { setTab(nextTab || "info"); open(id); }} />;   // G2-E — "Data rantai artikel" → rincian artikel

  const alerts = <>
    {error && <div data-testid="catalog-error" role="alert" className="catalog-alert error">{error}<button type="button" data-testid="catalog-retry" className="secondary-button btn-sm" onClick={load}>Coba lagi</button></div>}
    {notice && <div data-testid="catalog-notice" role="status" className="catalog-alert">{notice}<button type="button" data-testid="catalog-dismiss-notice" onClick={() => setNotice("")} className="link-button">Tutup</button></div>}
  </>;

  return <div className="kn-catalog" data-testid="catalog-workspace">
    {!family ? <>
      {/* Templat A — kepala SATU baris; keterangan di "?" (dulu subjudul + tombol "Data SKU & impor" & "Produk baru"
          di kepala, jauh dari daftarnya). */}
      <PageHeader icon={Layers3} testId="catalog-heading"
        title={<span data-testid="catalog-title">Produk &amp; varian</span>}
        help="Katalog bersama: induk produk (artikel) beserta variannya (SKU). Buka satu induk untuk melihat varian, foto, informasi, rute, dan riwayat perubahannya. Pemegang izin ubah/ekspor produk membuka alat admin data (Data SKU & impor, tata kelola, lembar kerja perbaikan, sumber restock) lewat tombol “Alat data master”." />
      {alerts}
      <ListToolbar testId="catalog-toolbar" count={<span data-testid="catalog-result-count">{total} produk</span>} actions={<>
        <CatalogMenu testId="catalog-tools" label="Alat data master" labelClass="hidden 2xl:inline" icon={Wrench} title="Alat data master, alat admin data produk (hanya pemegang izin)"
          items={tools.map(t => ({ key: t.key, label: t.label, hint: t.hint, icon: t.icon, testId: t.testId, onSelect: () => setTool(t.key) }))} />
        {caps.create && <Button jenis="utama" icon={Plus} testId="catalog-create" onClick={() => setModal("create")}>Tambah produk</Button>}
      </>}>
        <SearchInput testId="catalog-search" placeholder="Cari nama, kategori, atau awalan SKU" ariaLabel="Cari produk, kategori, atau awalan SKU" value={query}
          onChange={v => { setPage(0); setQuery(v); }} />
        <CatalogFilters value={filters} suppliers={lihatPemasok ? suppliers : null} allowedLines={currentUser?.allowed_line_codes} onChange={f => { setPage(0); setFilters(f); }}
          tampilan={<FilterSelect testId="catalog-tampilan" ariaLabel="Tampilan" value={galeri ? "galeri" : "tabel"} onChange={pilihTampilan} options={[{ key: "tabel", label: "Tampilan tabel" }, { key: "galeri", label: "Tampilan galeri foto" }]} />} />
      </ListToolbar>
      {galeri && !loading && items.length > 0
        ? <div className="catalog-grid" data-testid="catalog-galeri">{items.map(t => <article key={t.id} data-testid={`catalog-card-${t.id}`} className="catalog-card">
          <div className="catalog-card-media"><ProductGallery product={t.cover_product || { name: t.name, image: t.image }} compact testId={`card-gallery-${t.id}`} /></div>
          <button type="button" data-testid={`catalog-open-${t.id}`} className="catalog-card-content" onClick={() => buka(t)}><span className="text-fs-12 text-kn-text-2">{jenisKain(t)}</span><span className="my-1 block text-fs-16 font-semibold" data-testid={`catalog-name-${t.id}`}>{t.name}</span><span className="block text-fs-12 text-kn-text-2">{t.variant_count} varian</span><strong className="mt-2 block text-fs-14" data-testid={`catalog-price-${t.id}`}>{hargaInduk(t)}</strong></button>
        </article>)}</div>
        : <ResponsiveTable halaman={false} testId="catalog-tabel" rows={items} loading={loading} error={error && !items.length ? error : null} onRetry={load} what="produk" onRowClick={buka} rowTestId={t => `catalog-open-${t.id}`}
          filtered={!!query || Object.values(filters).some(Boolean)} onReset={() => { setPage(0); setQuery(""); setFilters(emptyCatalogFilters); }}
          empty={<EmptyState title="Belum ada produk" actionLabel={caps.create ? "Buat induk produk" : undefined} onAction={caps.create ? () => setModal("create") : undefined} testId="catalog-empty" />}
          columns={[
            { key: "nama", header: "Produk", mobile: "title", lebar: 300, render: t => <span className="inline-flex max-w-full items-center gap-2"><FotoKecil induk={t} /><span className="truncate font-semibold" data-testid={`catalog-name-${t.id}`}>{t.name}</span></span> },
            { key: "prefix", header: "Awalan SKU", mobile: "subtitle", render: t => t.sku_prefix },
            { key: "jenis", header: "Kategori", render: t => <span data-testid={`catalog-category-${t.id}`}>{jenisKain(t)}</span> },
            { key: "varian", header: "Varian", align: "right", render: t => <span data-testid={`catalog-variant-count-${t.id}`}>{t.variant_count}</span> },
            { key: "beda", header: "Dibedakan oleh", priority: 3, lebar: 170, render: t => <span data-testid={`catalog-axes-${t.id}`}>{axesText(t.axes) || "Satu varian"}</span> },
            { key: "harga", header: "Harga", align: "right", mobile: "amount", lebar: 320, render: t => <span data-testid={`catalog-price-${t.id}`}>{hargaInduk(t)}</span> },
          ]} />}
      {total > 0 && <PaginationBar testId="catalog-pager" label="produk" page={page + 1} pageSize={PAGE} total={total} hasMore={(page + 1) * PAGE < total} loading={loading}
        onPrev={() => setPage(page - 1)} onNext={() => setPage(page + 1)}
        exportConfig={canExport ? { columns: KOLOM_UNDUH, rows: items, filename: "produk", fetchAll: unduhSemua } : undefined} />}
    </> : <>
      {/* Templat C — kepala rincian: nama · prefix SKU · status · aksi. "Tautkan SKU lama" (jarang) di "Lainnya ▾". */}
      <DetailHeader onBack={() => { setFamily(null); setSelectedId(""); }} backLabel="Semua produk" backTestId="catalog-back"
        icon={Package} iconClass="text-kn-action" title={family.name} titleTestId="catalog-title"
        badges={<>
          {family.sku_prefix && <code data-testid="catalog-sku-prefix" className="catalog-prefix">{family.sku_prefix}</code>}
          <StatusBadge testId="catalog-status" status={family.status === "archived" ? "archived" : "active"}
            label={family.status === "archived" ? "Diarsipkan" : "Aktif"} />
        </>}
        subtitle={<span data-testid="catalog-subtitle">{[family.category, stageShort(family.stage), fabricShort(family.fabric_type)].filter(Boolean).join(" · ")}</span>}
        actions={<>
          {caps.update && <button type="button" data-testid="catalog-edit-family" className="secondary-button" onClick={() => setModal("edit")}><Pencil size={14} />Ubah induk</button>}
          {caps.create && <button type="button" data-testid="catalog-generate" className="primary-button" onClick={() => setModal(family.axes?.length ? "generate" : "new-variant")}><Plus size={15} />Tambah varian</button>}
          <CatalogMenu testId="catalog-more" label="Lainnya" icon={MoreHorizontal} items={[
            // KODE — SKU lain tidak bisa ditautkan ke induk berkode baru (server 400 KODE_INDUK_BEDA): pilihan disembunyikan.
            caps.update && !isIndukKodeBaru(family) && { key: "link", label: "Tautkan SKU lama", hint: "Masukkan SKU yang sudah ada ke induk ini tanpa mengganti ID & dokumennya", icon: Link2, testId: "catalog-link-existing", onSelect: () => setModal("link") },
          ]} />
        </>} />
      {alerts}
      <FamilyHero family={family} summary={summary}>
        <FamilyDesignBar family={family} canEdit={!!caps.update} onChanged={refresh} />
      </FamilyHero>
      <div className="catalog-tabs" role="tablist">{[["variants", "Varian & galeri", family.variant_count], ["info", "Informasi produk", null], ["routes", "Rute", null], ...(caps.rnd_view ? [["rnd", "R&D & asal desain", null]] : []), ...(canAudit ? [["history", "Riwayat Perubahan", null]] : [])].map(([k, l, n]) => <button type="button" key={k} data-testid={`catalog-tab-${k}`} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{l}{n ? <span className="tab-count">{n}</span> : null}</button>)}</div>
      {tab === "routes" ? <FamilyRoutesTab family={family} currentUser={currentUser} selectedEntity={selectedEntity} /> : tab === "info" ? <FamilyInfoTab family={family} caps={caps} summary={summary} onPolicy={() => openConfig({ group: "rnd", key: "rnd.new_product_default_lifecycle" })} onArchive={async () => { if (!await askConfirm({ title: "Arsipkan induk ini?", message: family.name, confirmLabel: "Arsipkan", danger: true })) return; try { await catalogApi.archive(family.id); setFamily(null); load(); } catch (e) { setError(catalogError(e)); } }} /> : <div className="catalog-detail-grid">
        <aside className="catalog-variant-list"><div className="variant-list-head"><h2 data-testid="catalog-variant-list-title">Kombinasi varian</h2><span>{family.variants.length} SKU</span></div>{family.variants.map(v => <VariantCard key={v.id} variant={v} pemasok={sebutanPemasok(family, v)} active={selected?.id === v.id} stock={summary?.variants.find(s => s.id === v.id)} onSelect={() => setSelectedId(v.id)} />)}{!family.variants.length && <p data-testid="catalog-no-variants" className="text-fs-13 text-kn-text-2">Belum ada SKU.</p>}{caps.create && !!family.axes?.length && <button type="button" data-testid="catalog-add-single" className="secondary-button btn-sm mt-1 w-full justify-center" onClick={() => setModal("new-variant")}><Plus size={13} />Satu kombinasi</button>}</aside>
        <div className="min-w-0">{selected ? <>
          <VariantHeader family={family} selected={selected} stock={stock} canUpdate={!!caps.update} canPurge={canPurge} onEdit={() => setModal("variant")} onPurged={refresh} />
          <ProductColorTriad product={selected} compact />
          {tab === "history" && canAudit ? <AuditHistoryPanel key={selected.id} entityType="product" entityId={selected.id} testIdPrefix="catalog-history" /> : tab === "rnd" ? <ProductRelations product={selected} caps={caps} onCreate={() => openRnd({ view: "rnd-specs", create: true, templateId: family.id, productId: selected.id })} /> : <VariantMedia key={`${selected.id}:${selectedEntity}`} product={selected} meta={meta} onChanged={refresh} />}
        </> : <div className="catalog-empty" data-testid="catalog-detail-empty"><Images size={30} strokeWidth={1} /><p>Tambahkan varian untuk mulai mengelola SKU dan fotonya.</p></div>}</div>
      </div>}
    </>}
    {["create", "edit"].includes(modal) && <FamilyForm template={modal === "edit" ? family : null} axisConfig={meta?.variant_axes} currentUser={currentUser} onClose={() => setModal("")} onSaved={async id => { setModal(""); setNotice("Induk produk tersimpan."); await load(); await open(id); }} />}
    {modal === "generate" && family && <GenerateVariants template={family} onClose={() => setModal("")} onDone={async r => { setModal(""); setNotice(`${r.created} SKU dibuat${r.skipped ? `; ${r.skipped} kombinasi sudah ada` : ""}.`); await refresh(); }} />}
    {modal === 'link' && family && <LinkExistingVariant template={family} onClose={() => setModal('')} onSaved={async () => { setModal(''); setNotice('SKU tertaut tanpa mengganti ID dan dokumennya.'); await refresh(); }} />}
    {["variant", "new-variant"].includes(modal) && family && <VariantEditor bolehSorot={can(currentUser?.permissions, "etalase", "update")} template={family} product={modal === "variant" ? selected : null} onClose={() => setModal("")} onSaved={async () => { setModal(""); setNotice("SKU tersimpan."); await refresh(); }} />}
  </div>;
}
