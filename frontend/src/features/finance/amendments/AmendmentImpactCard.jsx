/**
 * AmendmentImpactCard — FASE G-1 · kartu "apa yang berubah, seberapa besar,
 * dan apa konsekuensinya".
 *
 * Dipakai di dua tempat dengan bentuk data yang sama: hasil `POST /amendments/preview`
 * (sebelum mengirim usulan) dan dokumen amandemen tersimpan (saat meninjau/memutus).
 * Sengaja satu komponen supaya angka yang dilihat pengusul PERSIS sama dengan angka
 * yang dilihat penyetuju — tidak ada dua versi kebenaran.
 */
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency, formatDesimalInText } from "../../../utils/formatters";
import { approverLabel, methodMeta } from "./amendmentApi";

export default function AmendmentImpactCard({ data, testId = "amd-impact", compact = false }) {
  if (!data) return null;
  const before = Number(data.before?.grand_total ?? data.impact?.amount_before ?? 0);
  const after = Number(data.after?.grand_total ?? data.impact?.amount_after ?? 0);
  const delta = Number(data.impact?.delta ?? after - before);
  const pct = Number(data.impact?.delta_pct ?? 0);
  const down = delta < 0;
  // UAT 24 Okt (audit UI tahap 2) — G1-17/G1-14: dampak 0 tanpa panah & warna; persen id-ID 1 desimal ("0,0%").
  const flat = Math.abs(delta) < 0.005;
  const pctText = `${pct.toLocaleString("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`;
  const mm = methodMeta(data.method);
  const needsApproval = !!data.requires_approval;

  return (
    <div data-testid={testId} className="space-y-3 text-fs-14">
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div><dt className="field-label">Nilai sekarang</dt><dd data-testid={`${testId}-before`} className="text-fs-16 font-semibold tabular-nums">{formatCurrency(before)}</dd></div>
        <div><dt className="field-label">Setelah koreksi</dt><dd data-testid={`${testId}-after`} className="text-fs-16 font-semibold tabular-nums">{formatCurrency(after)}</dd></div>
        <div>
          <dt className="field-label">Dampak</dt>
          <dd data-testid={`${testId}-delta`} className={`flex items-center gap-1 text-fs-16 font-semibold tabular-nums ${flat ? "" : down ? "text-kn-danger-text" : "text-kn-success-text"}`}>
            {flat ? null : down ? <ArrowDownRight size={16} aria-label="turun" /> : <ArrowUpRight size={16} aria-label="naik" />}
            {formatCurrency(Math.abs(delta))}
          </dd>
          <dd className="text-fs-12 tabular-nums text-kn-text-2">{flat ? "Tanpa perubahan nilai" : `${pctText} dari nilai dokumen`}</dd>
        </div>
      </dl>

      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={mm.tone} label={mm.label} icon={null} testId={`${testId}-method`} />
        {needsApproval
          ? <StatusBadge tone="warning" label={`Butuh persetujuan ${approverLabel(data.required_role)}`} testId={`${testId}-approval`} />
          : <StatusBadge tone="success" label="Langsung diterapkan" testId={`${testId}-autoapply`} />}
      </div>

      {!compact && mm.help && <p className="text-kn-text-2">{mm.help}</p>}

      {/* G6-B — barang yang sudah diretur memakai harga saat diretur */}
      {data.returned_notes?.length > 0 && (
        <div data-testid={`${testId}-retur`} className="space-y-0.5">
          {data.returned_notes.map((b) => <p key={b}>{b}</p>)}
        </div>
      )}

      {Array.isArray(data.explain) && data.explain.length > 0 && (
        <ul data-testid={`${testId}-explain`} className="list-disc space-y-0.5 pl-5">
          {data.explain.map((line, i) => <li key={i}>{formatDesimalInText(line)}</li>)}
        </ul>
      )}
    </div>
  );
}
