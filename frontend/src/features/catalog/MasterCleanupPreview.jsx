/** PREP-A — tabel pratinjau lembar perbaikan master: ringkasan per tindakan + galat/peringatan per baris. */
import { useState } from "react";
import { ACTION_LABEL } from "./masterCleanupApi";

const MAX_SHOWN = 300;

export default function MasterCleanupPreview({ pv }) {
  const [onlyIssues, setOnlyIssues] = useState(false);
  const s = pv.summary || {};
  const rows = (pv.rows || []).filter((r) => !onlyIssues || r.errors.length || r.warnings.length);
  return (
    <div className="space-y-2">
      <p data-testid="mc-summary" className="flex flex-wrap gap-x-3 gap-y-1">
        <span><b>{pv.source_filename || "Lembar"}</b> · {s.rows_read} baris dibaca · {s.pertahankan} dipertahankan</span>
        {["GANTI_NAMA", "GANTI_KODE", "GABUNG_KE", "NONAKTIFKAN"].map((a) => (
          <span key={a} data-testid={`mc-summary-${a}`}>{ACTION_LABEL[a]}: <b>{s[a] || 0}</b></span>
        ))}
        <span data-testid="mc-summary-errors" className={s.errors ? "font-semibold text-kn-danger-text" : "text-kn-success-text"}>Galat: {s.errors || 0}</span>
        <span data-testid="mc-summary-warnings" className="text-kn-warning-text">Peringatan: {s.warnings || 0}</span>
      </p>
      {(pv.general_errors || []).length > 0 && (
        <ul data-testid="mc-general-errors" className="list-disc pl-5 text-kn-danger-text">
          {pv.general_errors.map((t) => <li key={t}>{t}</li>)}
        </ul>
      )}
      <label className="inline-flex items-center gap-1.5 text-fs-12">
        <input type="checkbox" data-testid="mc-only-issues" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />
        Hanya baris bergalat/peringatan
      </label>
      <div className="max-h-[420px] overflow-auto">
        <table data-testid="mc-rows" className="w-full text-fs-12">
          <thead className="sticky top-0 bg-kn-neutral-soft text-left text-fs-12 text-kn-text-2">
            <tr><th className="px-2 py-1.5">Baris</th><th className="px-2 py-1.5">SKU · nama</th><th className="px-2 py-1.5">Tindakan</th><th className="px-2 py-1.5">Rincian / alasan</th></tr>
          </thead>
          <tbody>
            {rows.slice(0, MAX_SHOWN).map((r) => (
              <tr key={`${r.row}-${r.sku}`} data-testid={`mc-row-${r.row}`} className="border-t border-kn-divider align-top">
                <td className="px-2 py-1.5 tabular-nums">{r.row}</td>
                <td className="px-2 py-1.5"><span className="font-mono">{r.sku || "—"}</span>{r.name ? ` · ${r.name}` : ""}</td>
                <td className={`px-2 py-1.5 font-semibold ${r.errors.length ? "text-kn-danger-text" : "text-kn-success-text"}`}>{ACTION_LABEL[r.tindakan] || r.tindakan}</td>
                <td className="px-2 py-1.5">
                  {r.detail && <div>{r.detail}</div>}
                  {r.errors.map((t) => <div key={t} data-testid={`mc-row-error-${r.row}`} className="text-kn-danger-text">✗ {t}</div>)}
                  {r.warnings.map((t) => <div key={t} className="text-kn-warning-text">! {t}</div>)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length > MAX_SHOWN && <p className="py-1 text-kn-text-2">… {rows.length - MAX_SHOWN} baris lagi (pakai saringan “hanya bergalat”).</p>}
        {!rows.length && <p data-testid="mc-rows-empty" className="py-2 text-kn-text-2">Tidak ada baris bertindakan.</p>}
      </div>
    </div>
  );
}
