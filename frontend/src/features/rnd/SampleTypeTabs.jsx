/**
 * SampleTypeTabs — hasil sample per jenis (labdip, handfeel, proofing): banding antarpemasok, lalu ronde tiap pemasok.
 * Jenis yang belum diminta tetap punya tab dengan tombol untuk menambahkannya.
 */
import { useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency } from "../../utils/formatters";
import { Bagian } from "../purchasing/daftarBagian";
import SampleRoundList from "./SampleRoundList";
import SampleProofGallery from "./SampleProofGallery";
import { cleanRndNote, ROUND_RESULT_META } from "./rndMeta";
import { FALLBACK_TYPE_CODES, measurementMeta, roundTypeOf, sampleTypesOf, typeLabel, typeMeta } from "./sampleTypeMeta";

function TypeCompare({ sample, code }) {
  const rows = (sample.participants || []).map((p) => {
    const rs = (sample.rounds || []).filter((r) => r.supplier_id === p.supplier_id && roundTypeOf(r, sample) === code);
    if (rs.length === 0) return null;
    const last = rs[rs.length - 1] || {};
    const rm = ROUND_RESULT_META[last.result || ""] || ROUND_RESULT_META[""];
    const cost = rs.reduce((a, r) => a + Number(r.cost || 0), 0);
    const best = rs.reduce((a, r) => (r.score != null ? Math.max(a ?? 0, Number(r.score)) : a), null);
    return { p, rs, rm, cost, best };
  }).filter(Boolean);
  if (rows.length < 2) return null;
  return (
    <div data-testid={`sample-compare-type-${code}`}>
      <ResponsiveTable testId={`sample-compare-${code}`} what="pemasok" rows={rows} rowKey={(r) => r.p.supplier_id} rowTestId={(r) => `sample-compare-row-${code}-${r.p.supplier_id}`} columns={[
        { key: "p", header: "Pemasok", mobile: "title", render: (r) => <b>{r.p.supplier_name}</b> },
        { key: "rs", header: "Ronde", align: "right", render: (r) => r.rs.length },
        { key: "best", header: "Nilai terbaik", align: "right", render: (r) => (r.best == null ? "—" : r.best) },
        ...(sample.cost_total != null ? [{ key: "cost", header: "Biaya", align: "right", mobile: "amount", render: (r) => formatCurrency(r.cost) }] : []),
        { key: "rm", header: "Hasil terakhir", mobile: "badge", render: (r) => <StatusBadge tone={r.rm.nada} label={r.rm.label} /> },
      ]} />
    </div>
  );
}

export default function SampleTypeTabs({ sample, types, measurements, busy, loading, highlightRoundId, initialType = "",
  canSubmit, canAssess, canAddType, onAddType, onUpload, onSubmit, onAssess, onOpenRound }) {
  const onSample = useMemo(() => sampleTypesOf(sample), [sample]);
  const tabs = useMemo(() => {
    const master = (types || []).length ? types.map((t) => t.value) : FALLBACK_TYPE_CODES;
    const all = [...master];
    onSample.forEach((c) => { if (!all.includes(c)) all.push(c); });
    return all;
  }, [types, onSample]);

  const focusType = (highlightRoundId
    ? roundTypeOf((sample.rounds || []).find((r) => r.id === highlightRoundId), sample) : "") || initialType;
  const [active, setActive] = useState(focusType || onSample[0] || tabs[0] || "");
  useEffect(() => {
    if (!tabs.includes(active)) setActive(focusType || onSample[0] || tabs[0] || "");
  }, [tabs.join(","), onSample.join(",")]);

  const countOf = (code) => (sample.rounds || []).filter((r) => roundTypeOf(r, sample) === code).length;
  const accOf = (code) => (sample.rounds || []).some((r) => roundTypeOf(r, sample) === code && r.result === "acc");
  const requested = onSample.includes(active);
  const meta = typeMeta(active, types);

  const pembanding = new Set((sample.rounds || []).filter((r) => roundTypeOf(r, sample) === active && (r.attachments || []).length).map((r) => r.supplier_id)).size;
  const nama = (code) => typeLabel(code, types).split(" (")[0];

  return (
    <Bagian judul="Hasil sample" testId="sample-type-tabs">
      <PageTabs value={active} onChange={setActive} ariaLabel="Jenis sample" tabTestId={(k) => `sample-tab-${k}`}
        tabs={tabs.map((code) => ({ key: code, count: onSample.includes(code) ? countOf(code) : 0, title: onSample.includes(code) ? undefined : "Tidak diminta",
          label: <span className={onSample.includes(code) ? "" : "font-normal opacity-60"}>{nama(code)}{accOf(code) ? ", ACC" : ""}</span> }))} />
      <div className="mt-3 grid gap-4" data-testid={`sample-tab-panel-${active}`}>
        {!requested ? (
          <div className="grid justify-items-center gap-2 py-6 text-center" data-testid={`sample-tab-empty-${active}`}>
            <p className="text-fs-14 text-kn-text-2">{nama(active)} tidak diminta di sini.</p>
            {canAddType && <Button disabled={busy} testId={`sample-tab-add-${active}`} onClick={() => onAddType?.(active)}>Tambahkan {nama(active).toLowerCase()}</Button>}
          </div>
        ) : (
          <>
            {meta.notes && (
              <p className="text-fs-12 text-kn-text-2" data-testid="sample-tab-notes">
                {cleanRndNote(meta.notes)}{(meta.measurement_fields || []).length > 0 && !/yang diukur/i.test(meta.notes || "") && ` Yang diukur: ${meta.measurement_fields.map((f) => measurementMeta(f, measurements).label).join(", ")}.`}
              </p>
            )}
            <TypeCompare sample={sample} code={active} />
            {pembanding > 1 && <SampleProofGallery sample={sample} code={active} />}
            <SampleRoundList sample={sample} types={types} measurements={measurements} onlyType={active}
              busy={busy} loading={loading} highlightRoundId={highlightRoundId}
              canSubmit={canSubmit} canAssess={canAssess}
              onUpload={onUpload} onSubmit={onSubmit} onAssess={onAssess} onOpenRound={onOpenRound} />
          </>
        )}
      </div>
    </Bagian>
  );
}
