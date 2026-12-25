import { useState } from "react";
import { CheckCircle2, Lock } from "lucide-react";
import { askReason } from "../../../services/confirmService";
import { ErrorBox } from "./GrnBits";
import { ACTION_LABEL, KIND_LABEL, allowedActions, errText, grnApi } from "./grnApi";

const BLOCK_TONE = "border-kn-divider bg-kn-danger-soft text-kn-danger-text";
// UAT 24 Okt (P16.1b) — selisih resmi baru dihitung sesudah "Selesai hitung". Sebelum itu layar dulu menulis
// "Tidak ada selisih — cocok" walau SJ 1.000 yd baru terhitung 50 yd. Kini: pratinjau selisih sementara.
const PRE_RECON = ["draft", "reading", "review", "counting"];

function PendingRecon({ lines }) {
  const rows = lines.map((ln) => {
    const u = ln.target?.unit || "";
    const sj = Number(ln.converted?.qty || 0), cnt = Number(ln.counted?.qty || 0);
    const sjR = Number(ln.declared?.rolls || 0), cntR = Number(ln.counted?.rolls || 0);
    return { no: ln.line_no, u, gap: Math.round((sj - cnt) * 100) / 100, gapR: sjR - cntR, sj };
  }).filter((r) => r.sj > 0 && (Math.abs(r.gap) > 0.009 || r.gapR !== 0));
  return (
    <div data-testid="grn-recon-pending" className="rounded-lg border border-kn-divider bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
      <p className="font-semibold">Rekonsiliasi dihitung sesudah <b>Selesai hitung</b>.</p>
      {rows.length ? (
        <ul className="mt-1 list-disc pl-4" data-testid="grn-recon-pending-rows">
          {rows.map((r) => (
            <li key={r.no}>Baris {r.no}: belum terhitung {r.gap.toLocaleString("id-ID")} {r.u}{r.gapR ? ` · ${r.gapR} roll` : ""} dibanding surat jalan.</li>
          ))}
        </ul>
      ) : <p className="mt-0.5">Sementara jumlah terhitung sama dengan surat jalan.</p>}
    </div>
  );
}

function Discrepancy({ grn, d, run, canReview }) {
  const resolve = async (action) => {
    const reason = await askReason({ title: ACTION_LABEL[action], message: d.detail, reasonLabel: "Alasan (tercatat di audit)", confirmLabel: ACTION_LABEL[action] });
    if (reason) run(() => grnApi.post(grn.id, `discrepancies/${encodeURIComponent(d.key)}/resolve`, { expected_version: grn.version, action, reason }));
  };
  const tone = d.resolution ? "border-kn-divider bg-kn-success-soft text-kn-success-text" : d.blocking ? BLOCK_TONE : "border-kn-divider bg-kn-warning-soft text-kn-warning-text";
  return (
    <div data-testid={`grn-disc-${d.key}`} className={`rounded-lg border px-3 py-2 text-fs-12 ${tone}`}>
      <div className="flex items-center justify-between gap-2">
        <p><b>Baris {d.line_no} · {KIND_LABEL[d.kind] || d.kind}</b>{d.blocking && !d.resolution ? " · pemblokir" : ""} — {d.detail}</p>
        {!d.resolution && canReview && grn.status === "reconcile" && (
          <div className="flex shrink-0 gap-1">
            {allowedActions(d.kind, grn.partner_type).map((a) => (
              <button key={a} data-testid={`grn-disc-${d.key}-${a}`} onClick={() => resolve(a)}
                className="secondary-button btn-sm">{ACTION_LABEL[a]}</button>
            ))}
          </div>
        )}
      </div>
      {d.resolution && <p className="mt-0.5 text-fs-12">{ACTION_LABEL[d.resolution.action]} oleh {d.resolution.by}: {d.resolution.reason}</p>}
    </div>
  );
}

export default function GrnReconPanel({ grn, onChange, canReview, canClose }) {
  const [err, setErr] = useState("");
  const [results, setResults] = useState(null);
  const run = async (fn) => {
    setErr("");
    try { const r = await fn(); if (r?.results) setResults(r.results); onChange(r?.grn || r); } catch (e) { setErr(errText(e)); }
  };
  const discs = (grn.discrepancies || []).filter((d) => !d.superseded);
  const open = discs.filter((d) => d.blocking && !d.resolution);
  const lines = (grn.lines || []).filter((ln) => !ln.is_non_stock);
  return (
    <div className="space-y-3" data-testid="grn-recon-panel">
      <div className="table-container overflow-x-auto rounded-xl border border-kn-divider bg-white">
        <table className="data-table text-left !text-fs-12" data-testid="grn-recon-table">
          <thead className="bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2">
            <tr>{["No", "Barang", "Surat jalan", "Dihitung", "Sisa PO setelah ini", "Selisih", "Kelas", "Posting"].map((h) => <th key={h} className="px-2 py-1.5">{h}</th>)}</tr>
          </thead>
          <tbody>
            {lines.map((ln) => {
              const u = ln.target?.unit || "", rc = ln.recon || {};
              return (
                <tr key={ln.line_no} data-testid={`grn-recon-row-${ln.line_no}`} className="border-t border-kn-divider">
                  <td className="px-2 py-1.5">{ln.line_no}</td>
                  <td className="px-2">{ln.target?.product_name || ln.read?.description}{(ln.target?.supplier_item_name || ln.target?.supplier_color) && <span className="block text-fs-12 text-kn-warning-text">Supplier: {[ln.target.supplier_item_name, ln.target.supplier_color].filter(Boolean).join(" · ")}</span>}</td>
                  <td className="px-2 tabular-nums">{ln.converted ? `${ln.converted.qty} ${u}` : "-"}{ln.declared?.rolls ? ` · ${ln.declared.rolls} roll` : ""}</td>
                  <td className="px-2 font-semibold tabular-nums">{ln.counted?.qty || 0} {u} · {ln.counted?.rolls || 0} roll</td>
                  <td className="px-2 tabular-nums">{rc.vs_remaining ?? "-"}</td>
                  <td className="px-2 tabular-nums">{rc.diff_qty ?? "-"}{rc.diff_pct != null ? ` (${rc.diff_pct}%)` : ""}</td>
                  <td className="px-2">{(rc.classes || []).map((c) => (
                    <span key={c} className={`mr-1 rounded-full px-1.5 py-0.5 text-fs-12 font-semibold ${c === "match" ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-warning-soft text-kn-warning-text"}`}>{KIND_LABEL[c] || c}</span>
                  ))}</td>
                  <td className="px-2" data-testid={`grn-recon-posted-${ln.line_no}`}>{ln.posted?.status === "done" ? "Terposting" : ln.posted?.status === "failed" ? <span className="text-kn-danger-text">Gagal: {ln.posted.error}</span> : ln.posted?.status === "skipped" ? "Tidak diposting" : "-"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="space-y-1.5" data-testid="grn-disc-list">
        {discs.length ? discs.map((d) => <Discrepancy key={d.key} grn={grn} d={d} run={run} canReview={canReview} />)
          : PRE_RECON.includes(grn.status) ? <PendingRecon lines={lines} />
          // UAT 24 Okt (audit UI tahap 2) — GRN batal tanpa baris dulu berpesan hijau "Tidak ada selisih — cocok".
          : !lines.length || ["cancelled", "rejected"].includes(grn.status)
            ? <p data-testid="grn-recon-neutral" className="text-fs-12 text-kn-text-2">{!lines.length ? "Belum ada baris untuk direkonsiliasi." : `Dokumen ${grn.status === "rejected" ? "ditolak" : "dibatalkan"} — tidak ada rekonsiliasi.`}</p>
          : <p className="flex items-center gap-1 text-fs-12 text-kn-success-text"><CheckCircle2 size={13} /> Tidak ada selisih — surat jalan cocok dengan hitungan fisik.</p>}
      </div>
      {results && (
        <ul data-testid="grn-close-results" className="rounded-lg bg-kn-neutral-soft p-2 text-fs-12">
          {results.map((r) => (
            <li key={r.lines.join(",")}>Baris {r.lines.join(", ")}: {r.status === "done" ? "terposting" : `gagal — ${r.error}`}
              {r.remainder?.created ? ` · tugas sisa ${r.remainder.remaining} dibuat` : ""}</li>
          ))}
        </ul>
      )}
      <ErrorBox text={err} />
      {["reconcile", "closing"].includes(grn.status) && (
        <div className="flex items-center justify-end gap-2">
          {grn.status === "reconcile" && canReview && (
            <button data-testid="grn-reopen-count" className="secondary-button" onClick={() => run(() => grnApi.post(grn.id, "reopen-count", { expected_version: grn.version }))}>Hitung ulang</button>
          )}
          {grn.status === "reconcile" && canClose && (grn.lines || []).some((l) => l.target?.type === "mko_step") && (
            <label data-testid="grn-mko-partial" className="flex items-center gap-2 text-fs-12 font-semibold text-kn-neutral mr-auto">
              <input type="checkbox" data-testid="grn-mko-partial-toggle" checked={!!grn.mko_partial}
                onChange={(e) => run(() => grnApi.post(grn.id, "mko-partial", { expected_version: grn.version, partial: e.target.checked }))} />
              Terima sebagian — kiriman makloon berikutnya menyusul (posting stok & tagihan jasa saat kiriman terakhir)
            </label>
          )}
          {grn.status === "closing" && canClose && (grn.lines || []).some((l) => l.posted?.status === "failed") && (
            <button data-testid="grn-return-to-reconcile" className="secondary-button"
              onClick={() => run(() => grnApi.post(grn.id, "return-to-reconcile", { expected_version: grn.version }))}>Kembalikan ke rekonsiliasi</button>
          )}
          {canClose && (
            <button data-testid="grn-close" className="primary-button" disabled={open.length > 0}
              title={open.length ? `${open.length} selisih pemblokir belum diselesaikan` : ""}
              onClick={() => run(() => grnApi.post(grn.id, "close", { expected_version: grn.version }))}>
              {open.length > 0 && <Lock size={12} />} {grn.status === "closing" ? "Ulangi posting" : "Tutup Penerimaan"}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
