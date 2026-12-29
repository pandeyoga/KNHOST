import { useState } from "react";
import { CheckCircle2, Lock } from "lucide-react";
import { askReason } from "../../../services/confirmService";
import { ErrorBox } from "./GrnBits";
import { ACTION_LABEL, KIND_LABEL, allowedActions, errText, grnApi } from "./grnApi";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import QtyDual from "../../../components/QtyDual";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateTime, formatPct, formatQty } from "../../../utils/formatters";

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
    <div data-testid="grn-recon-pending" className="text-fs-13 text-kn-warning-text">
      <p className="font-semibold">Selisih resmi dihitung sesudah <b>Selesai hitung</b>.</p>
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
  return (
    <div data-testid={`grn-disc-${d.key}`} className="border-b border-kn-divider py-2 text-fs-13">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 flex-1">
          <b>Baris {d.line_no}, {KIND_LABEL[d.kind] || d.kind}</b>{" "}
          <StatusBadge tone={d.resolution ? "success" : d.blocking ? "danger" : "warning"}
            label={d.resolution ? "Sudah diputus" : d.blocking ? "Harus diputus dulu" : "Perlu dilihat"} />
          <span className="block text-kn-text-2">{d.detail}</span>
        </p>
        {!d.resolution && canReview && grn.status === "reconcile" && (
          <div className="flex shrink-0 flex-wrap gap-1.5">
            {allowedActions(d.kind, grn.partner_type).map((a) => (
              <Button key={a} kecil testId={`grn-disc-${d.key}-${a}`} onClick={() => resolve(a)}>{ACTION_LABEL[a]}</Button>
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
      {grn.hitung_lantai && <p className="text-fs-13 text-kn-text-2" data-testid="grn-hitung-lantai">Dihitung di lantai: <b>{grn.hitung_lantai.roll} roll</b>, oleh {grn.hitung_lantai.oleh}, {formatDateTime(grn.hitung_lantai.at)}.</p>}
      <ResponsiveTable testId="grn-recon-table" rows={lines} rowKey="line_no" rowTestId={(ln) => `grn-recon-row-${ln.line_no}`} what="baris"
        empty="Belum ada baris barang." columns={[
          { key: "line_no", header: "No", mobile: "field", priority: 9 },
          { key: "barang", header: "Barang", mobile: "title", lebar: 240, render: (ln) => (
            <span title={[ln.target?.supplier_item_name, ln.target?.supplier_color].filter(Boolean).length
              ? `Nama dari pemasok: ${[ln.target.supplier_item_name, ln.target.supplier_color].filter(Boolean).join(", ")}` : undefined}>
              {ln.target?.product_name || ln.read?.description || "—"}</span>) },
          { key: "pemasok", header: "Nama pemasok", lebar: 160, render: (ln) => [ln.target?.supplier_item_name, ln.target?.supplier_color].filter(Boolean).join(", ") },
          { key: "sj", header: "Surat jalan", align: "right", render: (ln) => (
            ln.converted ? <QtyDual measure={ln.converted.qty} unit={ln.target?.unit} rolls={ln.declared?.rolls} /> : null) },
          { key: "hitung", header: "Dihitung", align: "right", mobile: "amount", render: (ln) => (
            <b><QtyDual measure={ln.counted?.qty || 0} unit={ln.target?.unit} rolls={ln.counted?.rolls || 0} /></b>) },
          { key: "sisa", header: "Sisa PO", align: "right", render: (ln) => (ln.recon?.vs_remaining == null ? null : formatQty(ln.recon.vs_remaining)) },
          { key: "selisih", header: "Selisih", align: "right", render: (ln) => (ln.recon?.diff_qty == null ? null
            : `${formatQty(ln.recon.diff_qty)}${ln.recon.diff_pct != null ? ` (${formatPct(ln.recon.diff_pct, 1, { trim: true })})` : ""}`) },
          { key: "kelas", header: "Hasil", mobile: "badge", render: (ln) => ((ln.recon?.classes || []).length ? ln.recon.classes.map((c) => (
            <StatusBadge key={c} className="mr-1" tone={c === "match" ? "success" : "warning"} label={KIND_LABEL[c] || c} />)) : null) },
          { key: "posting", header: "Masuk stok", mobileWrap: true, wrap: true, render: (ln) => (
            <span data-testid={`grn-recon-posted-${ln.line_no}`}>{ln.posted?.status === "done" ? "Sudah" : ln.posted?.status === "failed"
              ? <span className="text-kn-danger-text">Gagal: {ln.posted.error}</span> : ln.posted?.status === "skipped" ? "Tidak dimasukkan" : "—"}</span>) },
        ]} />
      <div data-testid="grn-disc-list">
        {discs.length ? discs.map((d) => <Discrepancy key={d.key} grn={grn} d={d} run={run} canReview={canReview} />)
          : PRE_RECON.includes(grn.status) ? <PendingRecon lines={lines} />
          // UAT 24 Okt (audit UI tahap 2) — GRN batal tanpa baris dulu berpesan hijau "Tidak ada selisih — cocok".
          : !lines.length || ["cancelled", "rejected"].includes(grn.status)
            ? <EmptyState compact testId="grn-recon-neutral" title={!lines.length ? "Belum ada baris untuk dicocokkan." : `Dokumen ${grn.status === "rejected" ? "ditolak" : "dibatalkan"}, tidak ada yang dicocokkan.`} />
          : <EmptyState compact icon={CheckCircle2} title="Tidak ada selisih. Surat jalan cocok dengan hitungan fisik." />}
      </div>
      {results && (
        <ul data-testid="grn-close-results" className="space-y-0.5 text-fs-13">
          {results.map((r) => (
            <li key={r.lines.join(",")}>Baris {r.lines.join(", ")}: {r.status === "done" ? "sudah masuk stok" : `gagal, ${r.error}`}
              {r.remainder?.created ? `; tugas untuk sisa ${formatQty(r.remainder.remaining)} dibuat` : ""}</li>
          ))}
        </ul>
      )}
      <ErrorBox text={err} />
      {["reconcile", "closing"].includes(grn.status) && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {grn.status === "reconcile" && canReview && (
            <Button testId="grn-reopen-count" onClick={() => run(() => grnApi.post(grn.id, "reopen-count", { expected_version: grn.version }))}>Hitung ulang</Button>
          )}
          {grn.status === "reconcile" && canClose && (grn.lines || []).some((l) => l.target?.type === "mko_step") && (
            <label data-testid="grn-mko-partial" className="mr-auto flex items-center gap-2 text-fs-13 max-sm:min-h-touch">
              <input type="checkbox" data-testid="grn-mko-partial-toggle" checked={!!grn.mko_partial}
                onChange={(e) => run(() => grnApi.post(grn.id, "mko-partial", { expected_version: grn.version, partial: e.target.checked }))} />
              Terima sebagian, kiriman makloon berikutnya menyusul (stok dan tagihan jasa dicatat saat kiriman terakhir)
            </label>
          )}
          {grn.status === "closing" && canClose && (grn.lines || []).some((l) => l.posted?.status === "failed") && (
            <Button testId="grn-return-to-reconcile"
              onClick={() => run(() => grnApi.post(grn.id, "return-to-reconcile", { expected_version: grn.version }))}>Kembali ke langkah cocokkan</Button>
          )}
          {canClose && (
            <Button jenis="utama" icon={open.length > 0 ? Lock : null} testId="grn-close" disabled={open.length > 0}
              title={open.length ? `${open.length} selisih harus diputus dulu` : ""}
              onClick={() => run(() => grnApi.post(grn.id, "close", { expected_version: grn.version }))}>
              {grn.status === "closing" ? "Ulangi masuk stok" : "Tutup penerimaan"}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
