import { useMemo, useState } from "react";
import FilterSelect from "./FilterSelect";
import KNSelect from "./KNSelect";
import SearchInput from "./SearchInput";

/**
 * Trial 22 Okt 2026 (E7, permintaan pemilik) — cari + filter status + urutan yang SERAGAM untuk tabel di semua meja
 * (antrean meja, Pelacak SO aktif, Keep & Pending). Penyaringan di sisi klien atas baris yang sudah dimuat meja.
 *
 * `text(row)`   → teks yang dicari (nomor, pelanggan, keterangan …)
 * `status(row)` → kunci status untuk chip filter (opsional); `statusLabel(key)` → label chip
 * `sorts`       → { kunci: { label, cmp } } — urutan pertama = bawaan server (tanpa cmp)
 * `initial`     → nilai awal { q, st, sort } (mis. dipulihkan dari sessionStorage); `sort` hanya dipakai bila kuncinya
 *                 ada di `sorts`. Hanya dibaca pada render pertama.
 */
export function useTableFilter(rows, { text, status, statusLabel = (s) => s, sorts = null, initial = {} } = {}) {
  const init = initial || {};
  const [q, setQ] = useState(() => (typeof init.q === "string" ? init.q : ""));
  const [st, setSt] = useState(() => (typeof init.st === "string" ? init.st : ""));
  const sortKeys = sorts ? Object.keys(sorts) : [];
  const [sort, setSort] = useState(() => (sortKeys.includes(init.sort) ? init.sort : sortKeys[0] || ""));
  const list = Array.isArray(rows) ? rows : [];
  const statuses = useMemo(() => {
    if (!status) return [];
    const m = new Map();
    list.forEach((r) => { const k = status(r); if (k) m.set(k, (m.get(k) || 0) + 1); });
    return [...m.entries()].map(([k, n]) => ({ key: k, label: statusLabel(k), n }));
  }, [list]); // eslint-disable-line react-hooks/exhaustive-deps
  const term = q.trim().toLowerCase();
  const shown = useMemo(() => {
    let out = list.filter((r) => (!st || status?.(r) === st) && (!term || String(text?.(r) || "").toLowerCase().includes(term)));
    const cmp = sorts?.[sort]?.cmp;
    if (cmp) out = [...out].sort(cmp);
    return out;
  }, [list, st, term, sort]); // eslint-disable-line react-hooks/exhaustive-deps
  const active = Boolean(term || st);
  return { q, setQ, st, setSt, sort, setSort, statuses, shown, active, sorts, reset: () => { setQ(""); setSt(""); } };
}

/**
 * Tinggi nyata bilah: `py-2` (16) + kontrol baku (36) = 52 px — kartu antrean meja menghitung tinggi tetapnya dari sini.
 * `compact` (kartu setengah lebar): di ≥ 640 px tidak membungkus — cari menyusut (`min-w-0 flex-1`), dropdown dibatasi
 * lebarnya dan terpotong; di HP tetap boleh turun baris.
 */
export default function TableFilterBar({ f, testId, placeholder = "Cari…", onChange, searchTestId = "", compact = false }) {
  // Pola UI (04_POLA_UI §1.2, permintaan pemilik 16 Nov) — saringan status = DROPDOWN, sebaris dengan cari & urutan.
  // Dulu deret chip "Semua · Status A · n …" yang memakan baris sendiri dan berbeda dari layar lain.
  const set = (fn) => (v) => { fn(v); onChange?.(); };
  const total = f.statuses.reduce((n, s) => n + s.n, 0);
  const muat = compact ? "max-w-[11.5rem] shrink-0" : "";
  return (
    <div data-testid={`${testId}-filter`}
      className={`kn-saring-kartu flex items-center gap-2 px-3 py-2 ${compact ? "flex-wrap sm:flex-nowrap" : "flex-wrap"}`}>
      <SearchInput testId={searchTestId || `${testId}-search`} value={f.q} onChange={set(f.setQ)} placeholder={placeholder}
        className={`!max-w-none flex-1 ${compact ? "min-w-[10rem] sm:min-w-0" : "min-w-[160px]"}`} />
      {f.statuses.length > 1 && (
        <FilterSelect testId={`${testId}-status`} value={f.st} onChange={(v) => set(f.setSt)(v || "")} ariaLabel="Saring status"
          className={muat}
          options={[{ key: "", label: "Semua status", count: total }, ...f.statuses.map((s) => ({ key: s.key, label: s.label, count: s.n }))]} />
      )}
      {f.sorts && Object.keys(f.sorts).length > 1 && (
        <KNSelect data-testid={`${testId}-sort`} value={f.sort} onValueChange={(v) => set(f.setSort)(v)} aria-label="Urutan"
          className={`field !w-auto ${muat}`.trim()}
          options={Object.entries(f.sorts).map(([k, v]) => ({ value: k, label: v.label }))} />
      )}
    </div>
  );
}
