/** Kerangka layar daftar seragam (pola UI `docs/blueprint/04_POLA_UI.md` §2.A): judul satu baris (+ ?), kartu angka
 *  yang bisa diklik, bilah daftar (cari · dropdown · jumlah · aksi), tab status lama. */
import { usePageHelp, teksDari, useJudulDiBilah } from "../context/PageHelpContext";
import HelpTip from "./HelpTip";
import ListToolbar from "./ListToolbar";
import MetricRow, { isZeroMetric } from "./MetricRow";
import SearchInput from "./SearchInput";

/** Kepala halaman SATU BARIS: judul (+ ? berisi keterangan) · aksi. `subtitle` lama tidak dipajang lagi — masuk ke ?.
 *  Des 2026 — bila judulnya sudah tertulis di bilah atas, di sini tidak diulang: ?-nya pindah ke samping judul bilah atas
 *  dan yang tersisa hanya tombol aksinya. */
export function PageHeader({ icon: Icon, title, subtitle, help, actions, testId }) {
  const sama = useJudulDiBilah(title);
  usePageHelp(sama ? help || subtitle : null, `${testId || ""}|${teksDari(title)}`);
  if (sama) {
    return (
      <div className={actions ? "view-header !justify-end" : "contents"} data-testid={testId}>
        <h2 className="sr-only">{title}</h2>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    );
  }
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
export { HelpTip, ListToolbar, MetricRow, SearchInput, isZeroMetric };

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
