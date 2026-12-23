/** Kerangka layar daftar seragam (pola UI `docs/blueprint/04_POLA_UI.md` §2.A): judul satu baris (+ ?), kartu angka
 *  yang bisa diklik, bilah daftar (cari · dropdown · jumlah · aksi), tab status lama. */
import { useEffect, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";
import { useEscapeClose } from "@/utils/escapeLayers";
import ListToolbar from "./ListToolbar";
import MetricRow, { isZeroMetric } from "./MetricRow";
import SearchInput from "./SearchInput";

/** Ikon "?" — penjelasan dibuka saat diklik, bukan paragraf yang dipajang (pola UI §1.4). */
export function HelpTip({ text, testId, label = "Penjelasan" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  // Esc lewat tumpukan lapisan bersama (`useEscapeClose`, penjaga verify_escape_layers): bila ? dibuka di dalam pop-up,
  // Esc menutup catatan ? dulu, bukan pop-up di bawahnya.
  useEscapeClose(open, () => setOpen(false));
  useEffect(() => {
    if (!open) return undefined;
    const off = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, [open]);
  if (!text) return null;
  return (
    <span className="relative inline-flex" ref={ref}>
      <button type="button" aria-label={label} aria-expanded={open} data-testid={testId}
        className="icon-button btn-sm text-kn-neutral hover:text-kn-action"
        onClick={() => setOpen((v) => !v)}>
        <HelpCircle size={15} />
      </button>
      {open && (
        <span role="note" data-testid={testId ? `${testId}-text` : undefined}
          className="absolute left-0 top-6 z-30 w-[300px] max-w-[80vw] rounded-lg border border-kn-divider bg-white p-2.5 text-left text-fs-12 font-normal normal-case leading-relaxed tracking-normal text-kn-text shadow-lg">
          {text}
        </span>
      )}
    </span>
  );
}

/** Kepala halaman SATU BARIS: judul (+ ? berisi keterangan) · aksi. `subtitle` lama tidak dipajang lagi — masuk ke ?. */
export function PageHeader({ icon: Icon, title, subtitle, help, actions, testId }) {
  return (
    <div className="view-header" data-testid={testId}>
      <div className="flex min-w-0 items-center gap-2">
        <h1 className="view-title flex items-center gap-2">{Icon && <Icon size={20} />} {title}</h1>
        <HelpTip text={help || subtitle} testId={testId ? `${testId}-help` : undefined} />
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/* ListToolbar · MetricRow · SearchInput kini punya berkas sendiri (satu berkas per jenis); diekspor ulang di sini supaya
   layar lama tidak perlu diubah. Layar baru mengimpor langsung dari berkasnya (docs/gelombang-besar/KOMPONEN.md). */
export { ListToolbar, MetricRow, SearchInput, isZeroMetric };

export function SearchBox({ value, onChange, placeholder, testId, ariaLabel, children }) {
  return (
    <div className="filter-bar">
      <SearchInput value={value} onChange={onChange} placeholder={placeholder} testId={testId} ariaLabel={ariaLabel} />
      {children}
    </div>
  );
}

/**
 * StatusTabs — SATU implementasi tab status (FIX-8; dulu dua: di sini & `ListControls.jsx`).
 * tabs: [{ key, label, count?, testKey? }] · `testId(key)` (fungsi) ATAU `testIdPrefix` (→ `${prefix}-${key|all}`,
 * bilah `${prefix}-bar`) · `showZero` = angka 0 tetap tampil (perilaku `ListControls` lama).
 */
export function StatusTabs({ tabs, value, onChange, testId, groupTestId, testIdPrefix, showZero = false }) {
  const tid = (t) => (typeof testId === "function" ? testId(t.key)
    : testIdPrefix ? `${testIdPrefix}-${t.testKey || t.key || "all"}` : undefined);
  return (
    <div className="tab-bar" data-testid={groupTestId || (testIdPrefix ? `${testIdPrefix}-bar` : undefined)}>
      {tabs.map((t) => (
        <button key={t.key || "all"} type="button" data-testid={tid(t)}
          className={`tab-button ${value === t.key ? "active" : ""}`} onClick={() => onChange(t.key)}>
          {t.label}
          {(showZero ? t.count != null : Boolean(t.count)) ? <span className="tab-badge">{t.count}</span> : null}
        </button>
      ))}
    </div>
  );
}
