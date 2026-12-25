/** PREP-A — tabel pratinjau lembar perbaikan master: ringkasan per tindakan + galat/peringatan per baris. */
import { useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { ACTION_LABEL } from "./masterCleanupApi";

const MAX_SHOWN = 300;

export default function MasterCleanupPreview({ pv }) {
  const [onlyIssues, setOnlyIssues] = useState(false);
  const s = pv.summary || {};
  const rows = (pv.rows || []).filter((r) => !onlyIssues || r.errors.length || r.warnings.length);
  return (
    <div className="space-y-2">
      <p data-testid="mc-summary" className="flex flex-wrap gap-x-3 gap-y-1">
        <span><b>{pv.source_filename || "Lembar"}</b> {" "}: {s.rows_read} baris dibaca, {s.pertahankan} dipertahankan</span>
        {["GANTI_NAMA", "GANTI_KODE", "GABUNG_KE", "NONAKTIFKAN"].map((a) => (
          <span key={a} data-testid={`mc-summary-${a}`}>{ACTION_LABEL[a]}: <b>{s[a] || 0}</b></span>
        ))}
        <span data-testid="mc-summary-errors" className={s.errors ? "font-semibold text-kn-danger-text" : "text-kn-success-text"}>Salah: {s.errors || 0}</span>
        <span data-testid="mc-summary-warnings" className="text-kn-warning-text">Peringatan: {s.warnings || 0}</span>
      </p>
      <ErrorNotice testId="mc-general-errors" message={(pv.general_errors || []).join(" ")} />
      <label className="inline-flex items-center gap-1.5 text-fs-13 max-sm:min-h-touch">
        <input type="checkbox" data-testid="mc-only-issues" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />
        Hanya baris yang salah atau berperingatan
      </label>
      <div className="max-h-[420px] overflow-auto">
        <ResponsiveTable testId="mc-rows" what="baris" rows={rows.slice(0, MAX_SHOWN)} rowKey={(r) => `${r.row}-${r.sku}`} rowTestId={(r) => `mc-row-${r.row}`}
          empty={<span data-testid="mc-rows-empty">Tidak ada baris yang meminta tindakan.</span>}
          columns={[
            { key: "row", header: "Baris", mobile: "badge", render: (r) => <span className="tabular-nums">{r.row}</span> },
            { key: "sku", header: "Barang", mobile: "title", wrap: true, render: (r) => <><span className="font-semibold">{r.sku || "Tanpa kode"}</span>{r.name ? ` ${r.name}` : ""}</> },
            { key: "tindakan", header: "Tindakan", mobile: "subtitle", render: (r) => (
              <span className={r.errors.length ? "text-kn-danger-text" : "text-kn-success-text"}>{ACTION_LABEL[r.tindakan] || r.tindakan}</span>) },
            { key: "detail", header: "Rincian", wrap: true, mobileWrap: true, render: (r) => (
              <>
                {r.detail && <div>{r.detail}</div>}
                {r.errors.map((t) => <div key={t} data-testid={`mc-row-error-${r.row}`} className="text-kn-danger-text">Salah: {t}</div>)}
                {r.warnings.map((t) => <div key={t} className="text-kn-warning-text">Peringatan: {t}</div>)}
              </>) },
          ]} />
        {rows.length > MAX_SHOWN && <p className="py-1 text-fs-12 text-kn-text-2">Masih ada {rows.length - MAX_SHOWN} baris lagi. Pakai saringan “Hanya baris yang salah atau berperingatan”.</p>}
      </div>
    </div>
  );
}
