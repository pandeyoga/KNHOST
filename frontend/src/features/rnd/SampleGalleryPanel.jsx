/**
 * SampleGalleryPanel — mode **Galeri** layar Sample R&D (fase 3 · P6, D-24b).
 *
 * Isi galeri per jenis lama (`SampleTypeGalleryView`: kartu bersampul foto bukti + saringan hasil · bukti ·
 * skor · supplier) kini menjadi satu mode tampilan di `RndSamplesView`. Chip jenis, tujuan, status, revisi,
 * lini & pencarian ada di layar induk; panel ini memegang saringan khusus galeri (terlipat sampai tombolnya ditekan) di bilah yang sama.
 */
import { useMemo, useState } from "react";
import { Filter } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import usePagedRows from "../../hooks/usePagedRows";
import SampleTypeCard from "./SampleTypeCard";
import {
  cardTypeOf, EMPTY_GALLERY_FILTER, galleryMatch, PROOF_OPTS, RESULT_OPTS, SCORE_OPTS, suppliersOf,
} from "./sampleViewUtils";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";

/** `bilah(tambahan, jumlah, kata)` = bilah daftar layar induk; saringan khusus galeri dan jumlahnya masuk ke bilah yang sama (T-33). */
export default function SampleGalleryPanel({ rows, code = "", label = "", loading = false, emptyNode = null, onOpen, bilah }) {
  const [g, setG] = useState(EMPTY_GALLERY_FILTER);
  const [showFilters, setShowFilters] = useState(false);
  const set = (k) => (v) => setG((p) => ({ ...p, [k]: v || "" }));
  const suppliers = useMemo(() => suppliersOf(rows), [rows]);
  const shown = useMemo(() => (rows || []).filter((s) => galleryMatch(s, code, g)), [rows, code, g]);
  const { pageRows, pager } = usePagedRows(shown, { pageSize: 24, testId: "sample-gallery-pager" });   // enam baris kartu per halaman
  const active = Object.values(g).filter(Boolean).length;
  const what = label ? `sample ${label.toLowerCase()}` : "sample";
  const pilihan = (k, ariaLabel, opsi) => (
    <FilterSelect testId={`sample-gallery-filter-${k}`} ariaLabel={ariaLabel} value={g[k]} onChange={set(k)} options={opsi.map((o) => ({ key: o.value, label: o.label }))} />
  );

  return (
    <div data-testid="sample-gallery-panel">
      {bilah((
        <>
          <Button icon={Filter} aria-expanded={showFilters} onClick={() => setShowFilters((s) => !s)} testId="sample-gallery-toggle-filters">
            Hasil dan bukti{active ? ` (${active})` : ""}</Button>
          {showFilters && (
            <div className="flex basis-full flex-wrap items-center gap-2" data-testid="sample-gallery-filters">
              {suppliers.length > 0 && pilihan("supplier", "Pemasok", [{ value: "", label: "Semua pemasok" }, ...suppliers.map(([id, name]) => ({ value: id, label: name }))])}
              {pilihan("result", "Hasil", RESULT_OPTS)}
              {pilihan("score", "Nilai", SCORE_OPTS)}
              {pilihan("proof", "Bukti", PROOF_OPTS)}
              {active > 0 && <Button jenis="teks" onClick={() => setG(EMPTY_GALLERY_FILTER)} testId="sample-gallery-reset-filter">Hapus saringan</Button>}
            </div>
          )}
        </>
      ), shown.length, active ? `dari ${(rows || []).length} ${what}` : what)}
      {loading ? (
        <EmptyState kind="loading" what={what} testId="sample-gallery-loading" />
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
