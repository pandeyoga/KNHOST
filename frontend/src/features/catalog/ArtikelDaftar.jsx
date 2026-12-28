/** Daftar artikel di Produk & Varian: satu kartu berisi bilah (cari, saringan, alat, tambah), tabel dengan foto kecil atau galeri, dan halaman. */
import { useState } from "react";
import { Images, Layers3, Package, Plus, Wrench } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import PaginationBar from "../../components/PaginationBar";
import { mediaUrl } from "../../components/ProductGallery";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatQty, isMasked } from "../../utils/formatters";
import { onImageError } from "../../utils/productImage";
import { CatalogFilters, emptyCatalogFilters } from "./CatalogFilters";
import { catalogApi } from "./catalogApi";
import { axesText, useCatalogLabels } from "./catalogLabels";

export const PER_HALAMAN_ARTIKEL = 24;
const KUNCI_TAMPILAN = "kn-katalog-tampilan";
const KOLOM_UNDUH = [
  { key: "name", header: "Produk" }, { key: "sku_prefix", header: "Awalan SKU" }, { key: "category", header: "Kategori" },
  { key: "variant_count", header: "Varian", type: "int" }, { header: "Roll, semua PT", get: (t) => t.stok?.roll ?? "", type: "int" }, { header: "Jumlah, semua PT", get: (t) => jumlahStok(t) },
  { key: "price_min", header: "Harga terendah", type: "num" },
  { key: "price_max", header: "Harga tertinggi", type: "num" }, { key: "price_unit", header: "Satuan harga" },
];

/** "11.840 yard"; artikel yang variannya berbeda satuan: "150,5 yard, 7 kg" (tidak pernah dijumlah lintas satuan). */
const jumlahStok = (t) => Object.entries(t.stok?.jumlah || {}).map(([satuan, n]) => `${formatQty(n)} ${satuan}`).join(", ");
const Stok = ({ t }) => (!t.stok ? "—" : t.stok.roll > 0 || jumlahStok(t)
  ? <span className="inline-flex flex-wrap items-baseline justify-end gap-x-2"><b className="font-semibold">{formatQty(t.stok.roll)} roll</b><span className="text-kn-text-2">{jumlahStok(t)}</span></span>
  : <span className="text-kn-text-2">0 roll</span>);

/** "Rp 15.000 sampai Rp 17.000 per yard"; varian yang harganya kosong disebut, bukan ditulis Rp 0. */
export function HargaArtikel({ t }) {
  const min = Number(t.price_min) || 0, max = Number(t.price_max) || 0;
  const satuan = t.price_unit ? <span className="max-sm:hidden"> per {t.price_unit}</span> : null;
  if (isMasked(t.price_min) || isMasked(t.price_max)) return <>{formatCurrency(t.price_max)}{satuan}</>;
  if (!max) return <span className="text-kn-text-2">Belum diisi</span>;
  if (!min) return <>sampai {formatCurrency(max)}{satuan}<span className="text-kn-warning-text max-sm:hidden">, sebagian belum diisi</span></>;
  return <>{max > min && <span className="sm:hidden">mulai </span>}{formatCurrency(min)}{max > min && <span className="max-sm:hidden"> sampai {formatCurrency(max)}</span>}{satuan}</>;
}

const fotoArtikel = (t) => {
  const barang = t.cover_product || t, foto = (barang.media || []).filter((m) => m.status === "approved" && !m.deleted);
  return mediaUrl((foto.find((m) => m.id === barang.cover_media_id) || foto[0])?.url || barang.image);
};

/** Foto kecil di baris tabel; tanpa foto = kotak kosong supaya nama tetap sejajar. */
function FotoKecil({ t }) {
  const src = fotoArtikel(t);
  return <span className="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded border border-kn-divider bg-kn-neutral-soft text-kn-text-2">
    {src ? <img src={src} alt="" loading="lazy" onError={onImageError} className="h-full w-full object-cover" /> : <Package size={16} aria-hidden="true" />}
  </span>;
}

function KartuArtikel({ t, jenis, onBuka }) {
  const src = fotoArtikel(t);
  return (
    <button type="button" data-testid={`catalog-open-${t.id}`} onClick={() => onBuka(t)} className="section-card flex min-w-0 flex-col text-left hover:border-kn-action focus-visible:border-kn-action">
      <span className="grid aspect-[4/3] w-full place-items-center overflow-hidden bg-kn-neutral-soft text-kn-text-2">
        {src ? <img src={src} alt={t.name} loading="lazy" onError={onImageError} className="h-full w-full object-cover" />
          : <span className="flex flex-col items-center gap-1 text-fs-12"><Images size={22} aria-hidden="true" />Belum ada foto</span>}
      </span>
      <span className="grid gap-0.5 p-3">
        <b className="truncate text-fs-14 font-semibold text-kn-action" title={t.name} data-testid={`catalog-name-${t.id}`}>{t.name}</b>
        <span className="truncate text-fs-12 text-kn-text-2">{jenis} · {t.variant_count} varian{t.stok && ` · ${formatQty(t.stok.roll)} roll`}</span>
        <span className="text-fs-13 font-semibold text-kn-text" data-testid={`catalog-price-${t.id}`}><HargaArtikel t={t} /></span>
      </span>
    </button>
  );
}

export default function ArtikelDaftar({ daftar, caps, canExport, tools, suppliers, currentUser, onBuka, onBuat, onAlat }) {
  const { fabricShort } = useCatalogLabels();   // G4-19 / M22 — label manusia (bukan "woven")
  const { items, total, query, setQuery, page, setPage, loading, error, load, filters, setFilters } = daftar;
  const [galeri, setGaleri] = useState(() => { try { return localStorage.getItem(KUNCI_TAMPILAN) === "galeri"; } catch { return false; } });
  const pilihTampilan = (v) => { setGaleri(v === "galeri"); try { localStorage.setItem(KUNCI_TAMPILAN, v); } catch { /* pilihan hanya untuk sesi ini */ } };
  const jenis = (t) => [t.category, fabricShort(t.fabric_type)].filter(Boolean).join(", ") || "—";
  const disaring = !!query || Object.values(filters).some(Boolean);
  const reset = () => { setPage(0); setQuery(""); setFilters(emptyCatalogFilters()); };
  // Unduh mengambil semua hasil saringan bertahap (server memberi paling banyak 500 induk sekali minta).
  const unduhSemua = async () => {
    const semua = [], saringan = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
    for (;;) {
      const d = await catalogApi.list({ search: query, offset: semua.length, limit: 500, paginate: true, stok: true, ...saringan });
      semua.push(...d.items);
      if (!d.items.length || semua.length >= d.total) return semua;
    }
  };
  const pager = total > 0 && (
    <PaginationBar testId="catalog-pager" label="produk" page={page + 1} pageSize={PER_HALAMAN_ARTIKEL} total={total} hasMore={(page + 1) * PER_HALAMAN_ARTIKEL < total} loading={loading}
      onPrev={() => setPage(page - 1)} onNext={() => setPage(page + 1)}
      exportSpec={canExport ? { tabel: true } : null} exportConfig={canExport ? { columns: KOLOM_UNDUH, rows: items, filename: "produk", fetchAll: unduhSemua } : undefined} />
  );
  return (
    <>
      <PageHeader icon={Layers3} testId="catalog-heading" title={<span data-testid="catalog-title">Produk &amp; varian</span>}
        help="Katalog bersama: induk produk (artikel) beserta variannya (SKU). Buka satu artikel untuk melihat varian, foto, informasi, rute, dan riwayat perubahannya. Pemegang izin ubah atau ekspor produk membuka alat admin data (Data SKU & impor, tata kelola, lembar kerja perbaikan, sumber restock) lewat tombol “Alat data”." />
      <ListToolbar testId="catalog-toolbar" count={<span data-testid="catalog-result-count">{total} produk</span>} actions={<>
        <RowMenu testId="catalog-tools-button" teks="Alat data" icon={Wrench} label="Alat data master, hanya untuk pemegang izinnya"
          items={tools.map((t) => ({ key: t.key, label: t.label, ket: t.hint, icon: t.icon, testId: t.testId, onClick: () => onAlat(t.key) }))} />
        {caps.create && <Button jenis="utama" icon={Plus} testId="catalog-create" onClick={onBuat}>Tambah produk</Button>}
      </>}>
        <SearchInput testId="catalog-search" placeholder="Cari nama, kategori, atau kode" ariaLabel="Cari produk, kategori, atau awalan SKU" value={query} onChange={(v) => { setPage(0); setQuery(v); }} />
        <CatalogFilters value={filters} suppliers={suppliers} allowedLines={currentUser?.allowed_line_codes} onChange={(f) => { setPage(0); setFilters(f); }}
          tampilan={<FilterSelect testId="catalog-tampilan" ariaLabel="Tampilan" value={galeri ? "galeri" : "tabel"} onChange={pilihTampilan} options={[{ key: "tabel", label: "Tampilan tabel" }, { key: "galeri", label: "Tampilan galeri foto" }]} />} />
      </ListToolbar>
      {galeri && !loading && items.length > 0
        ? <>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3 max-sm:grid-cols-2" data-testid="catalog-galeri">{items.map((t) => <KartuArtikel key={t.id} t={t} jenis={jenis(t)} onBuka={onBuka} />)}</div>
          {pager}
        </>
        : <ResponsiveTable halaman={false} testId="catalog-tabel" rows={items} loading={loading} error={error && !items.length ? error : null} onRetry={load} what="produk" onRowClick={onBuka} rowTestId={(t) => `catalog-open-${t.id}`}
          filtered={disaring} onReset={reset} footer={pager}
          empty={<EmptyState title="Belum ada produk" text="Mulai dari artikelnya, lalu tambahkan warna sebagai varian." actionLabel={caps.create ? "Tambah produk" : undefined} onAction={caps.create ? onBuat : undefined} testId="catalog-empty" />}
          columns={[
            { key: "nama", header: "Produk", mobile: "title", lebar: 320, render: (t) => <span className="inline-flex max-w-full items-center gap-2 align-middle"><FotoKecil t={t} /><span className="truncate font-semibold" title={t.name} data-testid={`catalog-name-${t.id}`}>{t.name}</span>{t.status === "archived" && <StatusBadge status="archived" label="Diarsipkan" className="shrink-0" />}</span> },
            { key: "prefix", header: "Kode artikel", mobile: "subtitle", render: (t) => t.sku_prefix },
            { key: "jenis", header: "Kategori", priority: 2, mobile: "hidden", render: (t) => <span data-testid={`catalog-category-${t.id}`}>{jenis(t)}</span> },
            { key: "varian", header: "Varian", align: "right", priority: 1, mobile: "badge", render: (t) => <span className="max-sm:text-fs-14 max-sm:text-kn-text-2" data-testid={`catalog-variant-count-${t.id}`}>{t.variant_count}<span className="sm:hidden"> varian{t.stok && `, ${formatQty(t.stok.roll)} roll`}</span></span> },
            { key: "stok", header: "Stok, semua PT", align: "right", tetap: true, lebar: 180, mobile: "hidden", render: (t) => <span data-testid={`catalog-stok-${t.id}`}><Stok t={t} /></span> },
            { key: "beda", header: "Dibedakan oleh", priority: 3, lebar: 190, mobile: "hidden", render: (t) => <span data-testid={`catalog-axes-${t.id}`}>{axesText(t.axes) || "Satu varian"}</span> },
            { key: "harga", header: "Harga jual", align: "right", mobile: "amount", lebar: 310, render: (t) => <span data-testid={`catalog-price-${t.id}`}><HargaArtikel t={t} /></span> },
          ]} />}
    </>
  );
}
