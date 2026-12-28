import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import useDomainEnums from "../../hooks/useDomainEnums";
import Button from "../../components/Button";
import SearchInput from "../../components/SearchInput";
import FilterSelect from "../../components/FilterSelect";
import LineFilter from "../../components/LineFilter";
import SaringHp from "../../components/SaringHp";
import useIsMobile from "../../hooks/useIsMobile";

const EMPTY = { stage: "", fabric_type: "", line_code: "", color: "", supplier_id: "", lifecycle: "" };
export const emptyCatalogFilters = () => ({ ...EMPTY });
// Saringan yang jarang dipakai — tersembunyi di balik "Saringan lain" sampai dibuka atau ada yang terisi.
const EXTRA = ["fabric_type", "supplier_id", "color"];

/**
 * P01 IMP-15 — filter gabungan induk produk (nilai dari registry yang sama dengan master).
 * Pola UI 16 Nov (M20 — "banyak saringan"): saringan dirender SEBARIS di bilah daftar katalog (`display: contents`,
 * ikut membungkus bersama kotak cari & jumlah), dropdown ringkas "Semua …" seperti layar daftar lain. Yang tampil
 * bawaan: Tahap · Lini · Status. Jenis kain · Supplier · Warna/motif dibuka lewat "Saringan lain" (angka = yang
 * terisi; terbuka sendiri bila ada yang terisi). Lini memakai `LineFilter` bersama (mengikuti pagar lini akun;
 * tersembunyi bila hanya ada satu lini). U-12 (26 Des): semua saringan memakai `FilterSelect`; pilihan tampilan Tabel/Galeri
 * (`tampilan`) bukan saringan, jadi ikut di balik "Saringan lain".
 */
export function CatalogFilters({ value, onChange, suppliers = [], allowedLines = [], tampilan = null }) {
  const { options } = useDomainEnums();
  const hp = useIsMobile();   // di HP semuanya di satu lembar "Saring"
  const [more, setMore] = useState(false);
  const set = (k, v) => onChange({ ...value, [k]: v });
  const active = Object.values(value).some(Boolean);
  const extraCount = EXTRA.filter((k) => value[k]).length;
  const showExtra = more || extraCount > 0;
  const sel = (key, label, opts, all) => (
    <FilterSelect testId={`catalog-filter-${key}`} value={value[key]} onChange={(v) => set(key, v || "")} ariaLabel={label}
      options={[{ key: "", label: all }, ...opts.map((o) => ({ key: o.value, label: `${label}: ${o.label}` }))]} />
  );
  const reset = () => { setMore(false); onChange(emptyCatalogFilters()); };
  const jumlah = Object.values(value).filter(Boolean).length;
  const lain = (
    <>
      {sel("fabric_type", "Jenis kain", options("fabric_type"), "Semua jenis kain")}
      {suppliers && sel("supplier_id", "Pemasok", suppliers.map((s) => ({ value: s.id, label: s.name })), "Semua pemasok")}
      <SearchInput testId="catalog-filter-color" className="w-48" placeholder="Warna atau motif" ariaLabel="Cari warna atau motif"
        value={value.color} onChange={(v) => set("color", v)} />
      {tampilan}
    </>
  );
  return (
    <div className="contents" data-testid="catalog-filters">
      <SaringHp testId="catalog-saring" aktif={jumlah} onReset={reset}>
        {sel("stage", "Tahap", options("stage"), "Semua tahap")}
        <LineFilter value={value.line_code} onChange={(v) => set("line_code", v || "")} allowed={allowedLines} testId="catalog-filter-line_code" />
        {sel("lifecycle", "Status", [{ value: "active", label: "SKU aktif" }, { value: "inactive", label: "SKU nonaktif" }, { value: "archived", label: "Induk diarsipkan" }], "Semua status")}
        {hp ? lain : <>
          {extraCount === 0 && (
            <Button testId="catalog-filter-more" icon={SlidersHorizontal} aria-expanded={showExtra} onClick={() => setMore((v) => !v)}>
              {showExtra ? "Lebih sedikit" : "Saringan lain"}</Button>
          )}
          {showExtra && lain}
          {active && <Button jenis="teks" testId="catalog-filter-reset" onClick={reset}>Hapus semua saringan</Button>}
        </>}
      </SaringHp>
    </div>
  );
}
