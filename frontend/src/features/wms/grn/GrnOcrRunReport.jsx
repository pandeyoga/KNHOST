/** Hasil uji ketepatan baca surat jalan: satu kalimat ringkas (`RingkasanUji`), lalu ketepatan per isian lawan target dan
 *  hasil tiap contoh (isi jendela "Hasil uji"). G7-L6 — tabel baku, tanpa istilah mesin. */
import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateTime, formatDecimal } from "../../../utils/formatters";

const LABEL = { dn_number: "Nomor surat jalan", dn_date: "Tanggal", qty: "Jumlah", unit: "Satuan", rolls: "Roll/pcs", po_ref: "Nomor PO di baris" };
const pct = (v) => (v == null ? "Tidak dinilai" : `${(Math.round(v * 1000) / 10).toLocaleString("id-ID")}%`);
const fmtLine = (x) => (x ? `${x.qty ?? "kosong"} ${x.unit || ""}${x.rolls != null ? `, ${x.rolls} roll` : ""}${x.po_ref ? `, PO ${x.po_ref}` : ""}` : "kosong");
const usd = (v) => Number(v || 0).toLocaleString("id-ID", { style: "currency", currency: "USD", minimumFractionDigits: 3, maximumFractionDigits: 3 });

export function RingkasanUji({ run }) {
  const sum = run.summary || {};
  return (
    <span data-testid="ocr-run-status">
      {run.status === "running" ? <>Sedang menguji {run.done} dari {run.total} contoh.</>
        : <>Uji terakhir {formatDateTime(run.created_at)}, {run.total} contoh, biaya {usd(run.cost_usd)}. </>}
      {run.status === "done" && <b data-testid="ocr-run-gate" className={sum.gate_pass ? "text-kn-success-text" : "text-kn-danger-text"}>{sum.gate_pass ? "Memenuhi target." : "Belum memenuhi target."}</b>}
    </span>
  );
}

function SampleResult({ r }) {
  const [open, setOpen] = useState(false);
  const s = r.score;
  const semua = s ? Object.values(s.checks).flat() : [];
  const ok = semua.filter(Boolean).length;
  const Panah = open ? ChevronDown : ChevronRight;
  return (
    <li data-testid={`ocr-run-result-${r.sample_id}`}>
      <button type="button" className="flex min-h-[44px] w-full items-center gap-2 px-3 py-2 text-left text-fs-13" onClick={() => setOpen((o) => !o)} disabled={!s} aria-expanded={open}>
        {s ? <Panah size={14} aria-hidden="true" /> : null}
        <span className="min-w-0 flex-1 font-semibold">{r.label}{(r.orientation || []).some(Boolean) ? <span className="ml-2 font-normal text-kn-text-2">foto diputar otomatis</span> : null}</span>
        {r.status === "pending" ? <StatusBadge tone="info" label="Menunggu" />
          : r.status === "failed" ? <StatusBadge tone="danger" label="Gagal dibaca" title={r.error_code || ""} />
            : s ? <StatusBadge tone={ok === semua.length ? "success" : "warning"} label={`${ok} dari ${semua.length} benar`} /> : null}
      </button>
      {open && s && (
        <div className="grid gap-1 px-3 pb-3 pl-9 text-fs-13">
          {Object.entries(s.header).filter(([, v]) => v.ok !== undefined).map(([k, v]) => (
            <p key={k} className={v.ok ? "text-kn-success-text" : "text-kn-danger-text"}>{LABEL[k]}: dibaca <b>{v.got || "kosong"}</b>{!v.ok && <>, seharusnya <b>{v.expected}</b></>}</p>
          ))}
          {s.lines.map((l) => (
            <p key={l.line_no} className={l.status === "ok" ? "text-kn-success-text" : "text-kn-danger-text"}>
              Baris {l.line_no}: {l.status === "missing" ? "tidak terbaca" : l.status === "extra" ? `baris tambahan “${l.got}”`
                : <>dibaca <b>{fmtLine(l.got)}</b>{l.status !== "ok" && <>, seharusnya <b>{fmtLine(l.expected)}</b></>}</>}
            </p>
          ))}
        </div>
      )}
    </li>
  );
}

export default function GrnOcrRunReport({ run }) {
  const sum = run.summary || {};
  const acc = sum.accuracy || {};
  const gate = sum.gate || {};
  const rows = Object.keys(LABEL).map((k) => ({ id: k, benar: (sum.counts?.[k] || [0, 0])[0], semua: (sum.counts?.[k] || [0, 0])[1],
    kurang: gate[k] != null && acc[k] != null && acc[k] < gate[k] }));
  return (
    <div data-testid="ocr-run-report" className="grid gap-3">
      <p className="text-fs-13"><RingkasanUji run={run} /> <span className="text-kn-text-2">Mesin baca {run.model}{run.orient_model ? ", foto miring diputar otomatis" : ""}.</span></p>
      <ResponsiveTable testId="ocr-run-acc" rows={rows} what="isian" columns={[
        { key: "id", header: "Isian", mobile: "title", render: (r) => LABEL[r.id] },
        { key: "benar", header: "Benar", align: "right", mobile: "field", render: (r) => `${r.benar} dari ${r.semua}` },
        { key: "target", header: "Target", align: "right", mobile: "field", render: (r) => (gate[r.id] ? `${formatDecimal(gate[r.id] * 100)}%` : "Tanpa target") },
        { key: "acc", header: "Ketepatan", align: "right", mobile: "amount", render: (r) => <b className={r.kurang ? "text-kn-danger-text" : ""}>{pct(acc[r.id])}</b> },
      ]} rowTestId={(r) => `ocr-run-acc-${r.id}`} empty="Uji belum menghasilkan angka." />
      <h4 className="cfg-section-title">Hasil tiap contoh</h4>
      <ul className="cfg-rows">{(run.results || []).map((r) => <SampleResult key={r.sample_id} r={r} />)}</ul>
    </div>
  );
}
