import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { Kotak } from "../../components/Kotak";
import KNSelect from "../../components/KNSelect";
import HelpTip from "../../components/HelpTip";
import TitikWarna from "../../components/TitikWarna";

export const DEFAULT_FACETS = {
  categories: [], grades: [], colors: [],
  // UAT 24 Okt (P6.3) — tag desain dari master produk (kode desain · kategori pattern · kategori design).
  designCodes: [], patternCats: [], designCats: [],
  priceMin: "", priceMax: "", availability: "all", sort: "relevance",
};

const SORT_OPTIONS = [
  { value: "relevance", label: "Relevansi" },
  { value: "price_asc", label: "Harga ↑" },
  { value: "price_desc", label: "Harga ↓" },
  { value: "avail_desc", label: "Ketersediaan ↓" },
  { value: "name_asc", label: "Nama A-Z" },
];

const AVAIL_OPTIONS = [
  { value: "all", label: "Semua" },
  { value: "available", label: "Tersedia > 0" },   // FIX-2 (B3a STK-10) — saringan membaca Tersedia, bukan ATP
  { value: "low", label: "Stok rendah" },
];

// UI/UX 2026-06 — rel filter hanya menampilkan CUPLIKAN chip per grup; katalog kain
// punya belasan kategori & puluhan warna, dan dulu semuanya digelar ke bawah sampai
// rel-nya sendiri harus di-scroll. Selebihnya dibuka lewat pop-up "Semua Filter".
const CHIP_PREVIEW = 8;

//: Pilihan diisi server (`useSaringanKatalog`, G5-D) — dulu dihitung dari semua barang di peramban. Warna yang dikenal didahulukan.
const OPSI_KOSONG = { categories: [], grades: [], colors: [], colorHex: {}, designCodes: [], patternCats: [], designCats: [] };

/** EPIC5 — facet rail Discover: Kategori/Grade/Warna/Harga/Ketersediaan/Entitas + sort. */
export function FacetRail({ opts = OPSI_KOSONG, facets, setFacets, selectedEntity = "all", entityName, loading = false }) {
  const [showAll, setShowAll] = useState(false);

  const toggle = (key, val) => setFacets((f) => {
    const set = new Set(f[key]);
    set.has(val) ? set.delete(val) : set.add(val);
    return { ...f, [key]: [...set] };
  });

  const activeCount = facets.categories.length + facets.grades.length + facets.colors.length
    + (facets.designCodes || []).length + (facets.patternCats || []).length + (facets.designCats || []).length
    + (facets.priceMin ? 1 : 0) + (facets.priceMax ? 1 : 0) + (facets.availability !== "all" ? 1 : 0);

  const moreCount = Math.max(0, opts.categories.length - CHIP_PREVIEW)
    + Math.max(0, opts.grades.length - CHIP_PREVIEW)
    + Math.max(0, opts.colors.length - CHIP_PREVIEW);

  const groups = (limit) => (
    <>
      <FacetGroup label="Kategori" testid="facet-categories">
        <Chips options={opts.categories} selected={facets.categories} onToggle={(v) => toggle("categories", v)}
          group="category" limit={limit} onMore={() => setShowAll(true)} />
      </FacetGroup>
      {(opts.grades || []).length > 0 && (
        <FacetGroup label="Grade" testid="facet-grades">
          <Chips options={opts.grades} selected={facets.grades} onToggle={(v) => toggle("grades", v)}
            group="grade" limit={limit} onMore={() => setShowAll(true)} />
        </FacetGroup>
      )}
      <FacetGroup label="Warna" testid="facet-colors">
        <Chips options={opts.colors} selected={facets.colors} onToggle={(v) => toggle("colors", v)}
          group="color" hexMap={opts.colorHex} limit={limit} onMore={() => setShowAll(true)} />
      </FacetGroup>
      <DesignFacets opts={opts} facets={facets} toggle={toggle} limit={limit} onMore={() => setShowAll(true)} />
    </>
  );

  return (
    <>
      <Kotak testId="facet-rail" ikon={SlidersHorizontal} judul="Saringan" kelasIsi="space-y-3"
        className="self-start lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:!overflow-y-auto"
        kanan={activeCount > 0 && <Button kecil jenis="teks" testId="facet-reset" onClick={() => setFacets(DEFAULT_FACETS)}>Hapus ({activeCount})</Button>}>
        {loading && <p data-testid="facet-loading" className="animate-pulse text-fs-12 text-kn-text-2">Memuat pilihan saringan…</p>}
        <div>
          <span className="field-label">Urutkan</span>
          <KNSelect aria-label="Urutkan" data-testid="facet-sort" className="field" value={facets.sort} onValueChange={(v) => setFacets((f) => ({ ...f, sort: v }))} options={SORT_OPTIONS} />
        </div>

        {groups(CHIP_PREVIEW)}

        <div>
          <span className="field-label">Rentang harga (Rp)</span>
          <div className="grid grid-cols-2 gap-2">
            <input data-testid="facet-price-min" aria-label="Harga paling rendah" type="number" min="0" className="field" placeholder="Dari" value={facets.priceMin} onChange={(e) => setFacets((f) => ({ ...f, priceMin: e.target.value }))} />
            <input data-testid="facet-price-max" aria-label="Harga paling tinggi" type="number" min="0" className="field" placeholder="Sampai" value={facets.priceMax} onChange={(e) => setFacets((f) => ({ ...f, priceMax: e.target.value }))} />
          </div>
        </div>

        <div>
          <span className="field-label">Ketersediaan</span>
          <KNSelect aria-label="Ketersediaan" data-testid="facet-availability" className="field" value={facets.availability} onValueChange={(v) => setFacets((f) => ({ ...f, availability: v }))} options={AVAIL_OPTIONS} />
        </div>

        {moreCount > 0 && (
          <Button className="w-full" testId="facet-open-all" onClick={() => setShowAll(true)}>Semua saringan{activeCount > 0 ? ` (${activeCount} aktif)` : ""}</Button>
        )}

        <div data-testid="facet-entity" className="flex items-center justify-between gap-2 border-t border-kn-divider pt-3 text-fs-12">
          <span className="min-w-0 truncate">
            <span className="text-kn-text-2">Dijual oleh </span>
            <b className="font-semibold text-kn-text" data-testid="facet-entity-name">{selectedEntity === "all" ? "semua PT" : (entityName || "PT aktif")}</b>
          </span>
          <HelpTip testId="facet-stock-scope-note" label="Tentang angka stok"
            text="Angka di kartu: stok PT ini di lokasi jualan Anda, lalu total semua PT. Stok PT lain dipenuhi lewat Admin Sales. Buka barangnya untuk melihat yang tersedia, dipesan, dan akan datang per kota." />
        </div>
      </Kotak>

      <AllFiltersModal open={showAll} onClose={() => setShowAll(false)} activeCount={activeCount}
        facets={facets} setFacets={setFacets} opts={opts} toggle={toggle} />
    </>
  );
}

/** P6.3 — facet desain hanya tampil bila ada produk bertag desain. */
function DesignFacets({ opts, facets, toggle, limit, onMore, prefix = "" }) {
  const rows = [
    ["designCodes", "Kode desain", "facet-design-codes", "design-code"],
    ["patternCats", "Kategori pattern", "facet-pattern-cats", "pattern-cat"],
    ["designCats", "Kategori design", "facet-design-cats", "design-cat"],
  ];
  return rows.filter(([k]) => (opts[k] || []).length > 0).map(([k, label, testid, group]) => (
    <FacetGroup key={k} label={label} testid={`${prefix}${testid}`}>
      <Chips options={opts[k]} selected={facets[k] || []} onToggle={(v) => toggle(k, v)} group={`${prefix}${group}`}
        limit={limit} onMore={onMore} />
    </FacetGroup>
  ));
}

/** Jendela "Semua saringan": seluruh pilihan tanpa potongan, harga, dan ketersediaan. Pilihan langsung berlaku. */
function AllFiltersModal({ open, onClose, facets, setFacets, opts, toggle, activeCount }) {
  return (
    <FormModal open={open} onClose={onClose} testId="facet-modal" icon={SlidersHorizontal} dirty={false} title="Semua saringan"
      subtitle={activeCount > 0 ? `${activeCount} aktif` : ""}
      footer={(
        <div className="kn-modal-actions">
          <Button testId="facet-modal-reset" className="mr-auto" onClick={() => setFacets(DEFAULT_FACETS)}>Hapus semua</Button>
          <Button jenis="utama" testId="facet-modal-apply" onClick={onClose}>Terapkan</Button>
        </div>
      )}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="block"><span className="field-label">Harga dari (Rp)</span>
            <input data-testid="facet-modal-price-min" type="number" min="0" className="field" value={facets.priceMin} onChange={(e) => setFacets((f) => ({ ...f, priceMin: e.target.value }))} /></label>
          <label className="block"><span className="field-label">Harga sampai (Rp)</span>
            <input data-testid="facet-modal-price-max" type="number" min="0" className="field" value={facets.priceMax} onChange={(e) => setFacets((f) => ({ ...f, priceMax: e.target.value }))} /></label>
          <label className="block"><span className="field-label">Ketersediaan</span>
            <KNSelect data-testid="facet-modal-availability" className="field" value={facets.availability} onValueChange={(v) => setFacets((f) => ({ ...f, availability: v }))} options={AVAIL_OPTIONS} /></label>
        </div>
        <FacetGroup label={`Kategori (${opts.categories.length})`} testid="facet-modal-categories">
          <Chips options={opts.categories} selected={facets.categories} onToggle={(v) => toggle("categories", v)} group="m-category" />
        </FacetGroup>
        <FacetGroup label={`Grade (${opts.grades.length})`} testid="facet-modal-grades">
          <Chips options={opts.grades} selected={facets.grades} onToggle={(v) => toggle("grades", v)} group="m-grade" />
        </FacetGroup>
        <FacetGroup label={`Warna (${opts.colors.length})`} testid="facet-modal-colors">
          <Chips options={opts.colors} selected={facets.colors} onToggle={(v) => toggle("colors", v)} group="m-color" hexMap={opts.colorHex} />
        </FacetGroup>
        <DesignFacets opts={opts} facets={facets} toggle={toggle} prefix="m-" />
      </div>
    </FormModal>
  );
}

function FacetGroup({ label, testid, children }) {
  return (
    <div data-testid={testid}>
      <span className="field-label">{label}</span>
      {children}
    </div>
  );
}

function Chips({ options, selected, onToggle, group, hexMap = {}, limit = 0, onMore }) {
  // FASE P5 — dulu hanya "—": pengguna tidak tahu apakah penyaring ini memang kosong
  // untuk katalog saat ini, atau datanya gagal dimuat.
  if (!options.length) {
    return (
      <p className="text-fs-12 text-kn-text-2" data-testid={`facet-empty-${group}`}>
        Tidak ada pilihan untuk katalog ini.
      </p>
    );
  }
  // Cuplikan chip: yang SEDANG terpilih selalu ikut tampil walau di luar batas,
  // supaya filter aktif tidak pernah "hilang" dari rel.
  let shown = options;
  let hidden = 0;
  if (limit > 0 && options.length > limit) {
    const head = options.slice(0, limit);
    const extraSelected = options.slice(limit).filter((o) => selected.includes(o));
    shown = [...head, ...extraSelected];
    hidden = options.length - shown.length;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {shown.map((o) => {
        const on = selected.includes(o);
        return (
          <button type="button" key={o} data-testid={`facet-${group}-${o}`} aria-pressed={on} onClick={() => onToggle(o)} className={`filter-chip ${on ? "active" : ""}`.trim()}>
            {group.endsWith("color") && <TitikWarna hex={hexMap[o] || ""} nama={o} ukuran={12} />}
            {o}
          </button>
        );
      })}
      {hidden > 0 && (
        <Button kecil jenis="teks" testId={`facet-more-${group}`} onClick={onMore}>{hidden} lagi</Button>
      )}
    </div>
  );
}
