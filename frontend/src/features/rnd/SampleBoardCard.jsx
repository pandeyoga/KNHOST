/**
 * SampleBoardCard — kartu papan **Permintaan Sample**: nomor + tenggat, judul, jenis & warna, pemasok & ronde.
 * Tenggat merah + "terlambat" = ada ronde yang lewat tenggat (hitungan server, sama dengan kartu angka Ronde terlambat).
 */
import { wibDate } from "../../utils/formatters";
import { formatDateId } from "../../components/KNDatePicker";
import { RevisionBadge, sampleRevisionCount } from "../../components/RevisionProgress";
import { sampleTypesOf, typeLabel } from "./sampleTypeMeta";

export function TypeBadge({ code, types, testId }) {
  return <span data-testid={testId} className="whitespace-nowrap rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-neutral">{typeLabel(code, types).split(" (")[0]}</span>;
}

export const adaTerlambat = (s) => (s.rounds || []).some((r) => r.overdue);
/** Tenggat ronde terlambat yang paling lama ("" bila tidak ada; `true` bila tanggalnya tidak tercatat). */
const sejakTerlambat = (s) => (adaTerlambat(s) ? (s.rounds || []).filter((r) => r.overdue && r.due_date).map((r) => wibDate(r.due_date)).sort()[0] || true : "");

export default function SampleBoardCard({ s, types, onOpen }) {
  const codes = sampleTypesOf(s);
  const telat = sejakTerlambat(s);
  const pemasok = (s.participants || []).map((p) => p.supplier_name).filter(Boolean);
  const acc = (s.rounds || []).filter((r) => r.result === "acc").length;
  const ronde = (s.rounds || []).length;
  const untuk = [s.color_target?.name, s.design_code, s.so_number].filter(Boolean).join(", ");
  return (
    <button type="button" data-testid={`rnd-sample-card-${s.id}`} onClick={onOpen}
      className="w-full min-w-0 rounded-lg border border-kn-row bg-white p-2.5 text-left hover:border-kn-action">
      <span className="flex items-baseline justify-between gap-2 text-fs-12">
        <span className="min-w-0 truncate font-semibold text-kn-action">{s.number}</span>
        {!telat && s.target_date && <span className="shrink-0 tabular-nums text-kn-text-2" data-testid={`rnd-sample-card-tenggat-${s.id}`}>{formatDateId(s.target_date, "dd MMM")}</span>}
      </span>
      {/* Tanggalnya = tenggat ronde yang lewat (bukan target sample, yang bisa saja belum lewat). */}
      {telat && <span className="mt-0.5 block text-fs-12 font-semibold text-kn-danger-text" data-testid={`rnd-sample-card-tenggat-${s.id}`}>Terlambat{telat !== true ? ` sejak ${formatDateId(telat, "dd MMM")}` : ""}</span>}
      <span className="mt-1 line-clamp-2 break-words text-fs-14 font-semibold">{s.title}</span>
      <span className="mt-1.5 flex flex-wrap items-center gap-1" data-testid={`rnd-sample-card-types-${s.id}`}>
        {codes.map((c) => <TypeBadge key={c} code={c} types={types} />)}
        {sampleRevisionCount(s) > 0 && <RevisionBadge count={sampleRevisionCount(s)} testId={`rnd-sample-card-revision-${s.id}`} />}
      </span>
      {s.purpose === "revalidation" && s.product_sku && (
        <span className="mt-1 block truncate text-fs-12 text-kn-text-2" title={s.product_sku} data-testid={`rnd-sample-card-existing-${s.id}`}>Uji {s.product_name || s.product_sku}</span>
      )}
      {untuk && (
        <span className="mt-1 flex min-w-0 items-center gap-1 text-fs-12 text-kn-text-2">
          {s.color_target?.hex && <span className="h-3 w-3 shrink-0 rounded-full border border-kn-divider" style={{ background: s.color_target.hex }} />}
          <span className="truncate">{untuk}</span>
        </span>
      )}
      <span className="mt-1 flex items-baseline justify-between gap-2 text-fs-12 text-kn-text-2" data-testid={`rnd-sample-card-progress-${s.id}`}>
        <span className="min-w-0 truncate" title={pemasok.join(", ")}>{pemasok.length > 1 ? `${pemasok[0]} +${pemasok.length - 1}` : pemasok[0] || "Belum dikirim"}</span>
        {ronde > 0 && <span className="shrink-0 tabular-nums">{ronde} ronde{acc ? `, ${acc} ACC` : ""}</span>}
      </span>
    </button>
  );
}
