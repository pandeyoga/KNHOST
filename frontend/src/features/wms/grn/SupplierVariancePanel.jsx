import { useCallback, useEffect, useState } from "react";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar } from "../../../components/ListPageParts";
import ResponsiveTable from "../../../components/ResponsiveTable";
import usePagedRows from "../../../hooks/usePagedRows";
import { KIND_LABEL, errText, grnApi } from "./grnApi";
import { formatDate, formatPct, formatQty } from "../../../utils/formatters";

const RANGES = [["90", "3 bulan terakhir"], ["180", "6 bulan terakhir"], ["365", "12 bulan terakhir"], ["", "Semua waktu"]];
const sinceOf = (days) => (days ? new Date(Date.now() - Number(days) * 864e5).toISOString() : "");

/** Riwayat selisih per mitra dari kedatangan yang DITUTUP — siapa yang sering kirim kurang. */
export default function SupplierVariancePanel({ onOpenGrn }) {
  const [range, setRange] = useState("180");
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const muat = useCallback(() => {
    setErr("");
    grnApi.variance(sinceOf(range)).then((d) => setRows(d || [])).catch((e) => setErr(errText(e)));
  }, [range]);
  useEffect(() => { muat(); }, [muat]);
  const { pageRows, pager } = usePagedRows(rows || [], { testId: "grn-variance-pager" });
  return (
    <div className="space-y-3" data-testid="grn-variance-panel">
      <ListToolbar testId="grn-variance-bilah" count={rows ? `${rows.length} mitra` : ""}>
        <FilterSelect testId="grn-variance-range" ariaLabel="Rentang waktu" value={range} onChange={(v) => setRange(v || "")}
          options={RANGES.map(([key, label]) => ({ key, label }))} />
      </ListToolbar>
      <ResponsiveTable testId="grn-variance-table" rows={pageRows} rowKey="partner_id" rowTestId={(r) => `grn-variance-row-${r.partner_id}`} what="mitra"
        loading={rows === null && !err} error={err} onRetry={muat} footer={pager}
        empty={<span data-testid="grn-variance-empty">Belum ada kedatangan yang ditutup pada rentang waktu ini.</span>}
        columns={[
          { key: "partner_name", header: "Mitra", mobile: "title", lebar: 220, render: (r) => <b>{r.partner_name}</b> },
          { key: "grn_count", header: "Kedatangan", align: "right" },
          { key: "issue_rate_pct", header: "Bermasalah", align: "right", mobile: "amount", render: (r) => (
            <span className={r.issue_rate_pct >= 30 ? "font-bold text-kn-danger-text" : ""}>{formatPct(r.issue_rate_pct, 1, { trim: true })}</span>) },
          { key: "short_lines", header: "Baris kurang", align: "right" },
          { key: "short_qty", header: "Total kurang", align: "right", render: (r) => <b>{formatQty(r.short_qty)}</b> },
          { key: "rolls_mismatch", header: "Roll beda", align: "right" },
          { key: "not_arrived", header: "Tidak datang", align: "right" },
          { key: "over_remaining", header: "Lebih dari PO", align: "right" },
          { key: "claims", header: "Klaim", align: "right" },
          { key: "last_closed_at", header: "Terakhir", mobile: "subtitle", render: (r) => formatDate(r.last_closed_at) },
        ]}
        below={(r) => (r.recent.length > 0 && (
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {r.recent.map((g) => (
              <Button key={g.id} jenis="teks" kecil testId={`grn-variance-open-${g.id}`} onClick={() => onOpenGrn(g.id)}>
                {g.number}, surat jalan {g.dn_number}: {g.kinds.map((k) => KIND_LABEL[k] || k).join(", ")}
              </Button>
            ))}
          </div>))} />
    </div>
  );
}
