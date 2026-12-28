/**
 * SampleGalleryPanel — mode **Galeri** layar Sample R&D (fase 3 · P6, D-24b).
 *
 * Isi galeri per jenis lama (`SampleTypeGalleryView`: kartu bersampul foto bukti + saringan hasil · bukti ·
 * skor · supplier) kini menjadi satu mode tampilan di `RndSamplesView`. Chip jenis, tujuan, status, revisi,
 * lini & pencarian ada di layar induk; panel ini hanya memegang saringan khusus galeri (terlipat sampai tombolnya ditekan).
 */
import { useMemo, useState } from "react";
import { Filter } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import usePagedRows from "../../hooks/usePagedRows";
import SampleTypeCard from "./SampleTypeCard";
import {
  cardTypeOf, EMPTY_GALLERY_FILTER, galleryMatch, PROOF_OPTS, RESULT_OPTS, SCORE_OPTS, suppliersOf,
} from "./sampleViewUtils";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";

export default function SampleGalleryPanel({ rows, code = "", label = "", loading = false, emptyNode = null, onOpen }) {
  const [g, setG] = useState(EMPTY_GALLERY_FILTER);
  const [showFilters, setShowFilters] = useState(false);
  const set = (k, v) => setG((p) => ({ ...p, [k]: v }));
  const suppliers = useMemo(() => suppliersOf(rows), [rows]);
  const shown = useMemo(() => (rows || []).filter((s) => galleryMatch(s, code, g)), [rows, code, g]);
  const { pageRows, pager } = usePagedRows(shown, { pageSize: 24, testId: "sample-gallery-pager" });   // enam baris kartu per halaman
  const active = Object.values(g).filter(Boolean).length;
  const what = label ? `sample ${label.toLowerCase()}` : "sample";

  return (
    <div className="space-y-2.5" data-testid="sample-gallery-panel">
        <div className="flex flex-wrap items-center gap-2">
          <Button icon={Filter} aria-expanded={showFilters} onClick={() => setShowFilters((s) => !s)} testId="sample-gallery-toggle-filters">
            Saring hasil &amp; bukti {active ? `(${active})` : ""}</Button>
          {active > 0 && (
            <button type="button" className="link-button text-fs-12" onClick={() => setG(EMPTY_GALLERY_FILTER)} data-testid="sample-gallery-reset-filter">
              Hapus saringan
            </button>
          )}
          <span className="ml-auto text-fs-12 text-kn-text-2" data-testid="sample-gallery-count"><b>{shown.length}</b> dari {(rows || []).length} {what}</span>
        </div>
        {showFilters && (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4" data-testid="sample-gallery-filters">
            {suppliers.length > 0 && <KNSelect data-testid="sample-gallery-filter-supplier" className="field" value={g.supplier} searchable
              options={[{ value: "", label: "Semua pemasok" }, ...suppliers.map(([id, name]) => ({ value: id, label: name }))]} onValueChange={(v) => set("supplier", v)} />}
            <KNSelect data-testid="sample-gallery-filter-result" className="field" value={g.result} options={RESULT_OPTS} onValueChange={(v) => set("result", v)} />
            <KNSelect data-testid="sample-gallery-filter-score" className="field" value={g.score} options={SCORE_OPTS} onValueChange={(v) => set("score", v)} />
            <KNSelect data-testid="sample-gallery-filter-proof" className="field" value={g.proof} options={PROOF_OPTS} onValueChange={(v) => set("proof", v)} />
          </div>
        )}
        {loading ? (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => <div key={i} className="h-[230px] animate-pulse rounded-lg bg-kn-neutral-soft" />)}
          </div>
        ) : shown.length === 0 ? (
          active > 0 && (rows || []).length > 0 ? (
            <EmptyState testId="sample-gallery-empty" kind="filtered" what={what} title={`Tidak ada ${what} yang cocok dengan saringan hasil & bukti.`} onReset={() => setG(EMPTY_GALLERY_FILTER)} />
          ) : <div data-testid="sample-gallery-empty">{emptyNode}</div>
        ) : (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4" data-testid="sample-gallery-grid">
            {pageRows.map((s) => <SampleTypeCard key={s.id} s={s} code={cardTypeOf(s, code)} onOpen={() => onOpen(s.id, cardTypeOf(s, code))} />)}
          </div>
        )}
        {shown.length > 24 && pager}
    </div>
  );
}
