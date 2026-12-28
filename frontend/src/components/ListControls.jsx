/**
 * ListControls — kontrol daftar (tab status bergaris + jumlah, cari di kiri, filter sesudahnya).
 *
 * FIX-8 (Standar UI Gudang v1 tahap 2 · B4 §3.13): berkas ini TIDAK lagi punya implementasi sendiri — `StatusTabs`
 * dan `SearchBox` adalah komponen yang sama dengan `ListPageParts` (satu versi kotak cari & tab status). API lama
 * dipertahankan: `testIdPrefix`, angka 0 tetap tampil, `SearchBox` tanpa pembungkus bilah saring.
 */
import { StatusTabs as BaseStatusTabs } from "./ListPageParts";
import BaseListToolbar from "./ListToolbar";
import SearchInput from "./SearchInput";

export function StatusTabs({ testIdPrefix = "status-tab", ...sisa }) {
  return <BaseStatusTabs {...sisa} testIdPrefix={testIdPrefix} showZero />;
}

export function SearchBox({ value, onChange, placeholder, testId, ariaLabel }) {
  return <SearchInput value={value} onChange={onChange} placeholder={placeholder} testId={testId} ariaLabel={ariaLabel} />;
}

/** Nama lama; bilahnya sama dengan `components/ListToolbar.jsx`. */
export const ListToolbar = BaseListToolbar;
