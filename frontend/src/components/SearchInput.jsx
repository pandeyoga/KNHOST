/**
 * SearchInput — SATU implementasi kotak cari (FIX-8, B4 §3.13; docs/gelombang-besar/KOMPONEN.md §4).
 *
 *   <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor atau pelanggan" testId="so-cari" />
 *
 * `onChange` menerima TEKS (bukan event). `ariaLabel` bawaan = placeholder. Tombol hapus: `${testId}-clear`.
 * Di bilah daftar (`ListToolbar`) tampil tanda "/": tombol cepat ke kotak cari (hooks/useTombolCari.js).
 */
import { Search, X } from "lucide-react";
import useTombolCari from "../hooks/useTombolCari";

export default function SearchInput({ value, onChange, placeholder, testId, ariaLabel, className = "", autoFocus = false, onKeyDown }) {
  useTombolCari();
  return (
    <div className={`search-box${value ? " is-isi" : ""}${className ? ` ${className}` : ""}`}>
      <Search size={14} aria-hidden="true" />
      <input data-testid={testId} type="text" autoFocus={autoFocus} placeholder={placeholder} value={value ?? ""}
        aria-label={ariaLabel || placeholder || "Cari"} onChange={(e) => onChange(e.target.value)} onKeyDown={onKeyDown} />
      {value ? (
        <button type="button" aria-label="Hapus pencarian" data-testid={testId ? `${testId}-clear` : undefined}
          onClick={() => onChange("")}><X size={14} /></button>
      ) : <kbd className="kn-tombol-cepat" aria-hidden="true">/</kbd>}
    </div>
  );
}
export { SearchInput };
