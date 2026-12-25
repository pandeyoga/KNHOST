import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { ErrorBox } from "./GrnBits";
import { KIND_LABEL, errText, grnApi } from "./grnApi";
import { formatDate } from "../../../utils/formatters";

const RANGES = [["90", "3 bulan"], ["180", "6 bulan"], ["365", "12 bulan"], ["", "Semua"]];
const sinceOf = (days) => (days ? new Date(Date.now() - Number(days) * 864e5).toISOString() : "");

/** Riwayat selisih per mitra dari kedatangan yang DITUTUP — siapa yang sering kirim kurang. */
export default function SupplierVariancePanel({ onOpenGrn }) {
  const [range, setRange] = useState("180");
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => { grnApi.variance(sinceOf(range)).then(setRows).catch((e) => setErr(errText(e))); }, [range]);
  return (
    <div className="space-y-3" data-testid="grn-variance-panel">
      <div className="flex items-center gap-1 text-fs-12 font-semibold">
        {RANGES.map(([v, l]) => (
          <button key={l} data-testid={`grn-variance-range-${v || "all"}`} onClick={() => setRange(v)}
            className={`rounded-full border px-2.5 py-1 ${range === v ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider"}`}>{l}</button>
        ))}
      </div>
      <ErrorBox text={err} />
      <div className="overflow-x-auto rounded-xl border border-kn-divider bg-white">
        <table className="w-full text-left text-fs-12" data-testid="grn-variance-table">
          <thead className="bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2">
            <tr>{["Mitra", "Kedatangan", "Bermasalah", "Baris kurang", "Total kurang", "Roll beda", "Tidak datang", "Lebih PO", "Klaim", "Terakhir"].map((h) => <th key={h} className="px-2 py-1.5">{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.partner_id} data-testid={`grn-variance-row-${r.partner_id}`} className="border-t border-kn-divider align-top">
                <td className="px-2 py-1.5">
                  <p className="font-semibold">{r.partner_name}</p>
                  {r.recent.map((g) => (
                    <button key={g.id} data-testid={`grn-variance-open-${g.id}`} onClick={() => onOpenGrn(g.id)} className="block text-fs-12 text-kn-action">
                      {g.number} · SJ {g.dn_number} · {g.kinds.map((k) => KIND_LABEL[k] || k).join(", ")}
                    </button>
                  ))}
                </td>
                <td className="px-2 tabular-nums">{r.grn_count}</td>
                <td className="px-2 tabular-nums">
                  <span className={r.issue_rate_pct >= 30 ? "inline-flex items-center gap-1 font-bold text-kn-danger-text" : ""}>
                    {r.issue_rate_pct >= 30 && <AlertTriangle size={11} />}{r.issue_rate_pct}%
                  </span>
                </td>
                <td className="px-2 tabular-nums">{r.short_lines}</td>
                <td className="px-2 font-semibold tabular-nums">{r.short_qty}</td>
                <td className="px-2 tabular-nums">{r.rolls_mismatch}</td>
                <td className="px-2 tabular-nums">{r.not_arrived}</td>
                <td className="px-2 tabular-nums">{r.over_remaining}</td>
                <td className="px-2 tabular-nums">{r.claims}</td>
                <td className="px-2 text-fs-12">{formatDate(r.last_closed_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="p-3 text-fs-12 text-kn-text-2" data-testid="grn-variance-empty">Belum ada kedatangan yang ditutup pada periode ini.</p>}
      </div>
    </div>
  );
}
