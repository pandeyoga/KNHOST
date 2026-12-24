/** L03 LN-034 — kelayakan SKU per supplier: hasil terbaru, terdahulu, dan siklus berjalan (dari histori). */
import { useEffect, useState } from "react";
import { supplierEligibility } from "./rndApi";

const TONE = {
  pass: "bg-kn-success-soft text-kn-success-text", fail_pending_pic: "bg-kn-danger-soft text-kn-danger-text",
  fail_decided: "bg-kn-danger-soft text-kn-danger-text", fail_override: "bg-kn-warning-soft text-kn-warning-text", open: "bg-kn-action-soft text-kn-action",
};

function StateChip({ c, testId }) {
  return <span className={`rounded px-1.5 py-px text-fs-12 font-bold ${TONE[c.state] || TONE.open}`} data-testid={testId}>{c.state_label}</span>;
}

function SupplierRow({ g }) {
  return (
    <li className="px-2.5 py-2 text-fs-12" data-testid={`elig-supplier-${g.supplier_id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b className="text-kn-text">{g.supplier_name || g.supplier_id}</b>
        <span className="text-fs-12 text-kn-text-2">{g.partner_kind}</span>
        <span className={`ml-auto rounded-full px-2 py-px text-fs-12 font-bold ${g.eligible ? "bg-kn-success-solid text-white" : "bg-kn-neutral-soft text-kn-text-2"}`}
          data-testid={`elig-status-${g.supplier_id}`}>{g.eligible ? "Layak" : "Belum layak"}</span>
      </div>
      <div className="mt-1 grid gap-0.5 text-fs-12 text-kn-neutral">
        <p data-testid={`elig-latest-${g.supplier_id}`}>Terbaru: {g.latest
          ? <>{g.latest.number} · siklus {g.latest.cycle_no} · <StateChip c={g.latest} testId={`elig-latest-state-${g.supplier_id}`} /></>
          : <span className="text-kn-text-2">belum ada hasil</span>}</p>
        {g.previous.length > 0 && (
          <p data-testid={`elig-previous-${g.supplier_id}`}>Terdahulu: {g.previous.map((c) => (
            <span key={c.sample_id} className="mr-1.5 inline-flex items-center gap-1">{c.number} <StateChip c={c} /></span>))}</p>
        )}
        {g.open.length > 0 && (
          <p data-testid={`elig-open-${g.supplier_id}`}>Berjalan: {g.open.map((c) => `${c.number} (siklus ${c.cycle_no})`).join(", ")}</p>
        )}
      </div>
    </li>
  );
}

export default function SupplierEligibilityPanel({ productId, refreshKey = 0 }) {
  const [data, setData] = useState(null);
  const [denied, setDenied] = useState(false);
  useEffect(() => {
    setData(null); setDenied(false);
    if (!productId) return;
    supplierEligibility(productId).then(setData).catch(() => setDenied(true));
  }, [productId, refreshKey]);
  if (denied || !productId) return null;
  if (!data) return <div className="h-8 animate-pulse rounded-md bg-kn-neutral-soft" />;
  return (
    <div className="rounded-lg border border-kn-divider bg-white" data-testid="supplier-eligibility-panel">
      <p className="border-b border-kn-divider px-2.5 py-1.5 text-fs-12 font-bold text-kn-text-2">Kelayakan per supplier</p>
      {data.suppliers.length === 0
        ? <p className="px-2.5 py-2 text-fs-12 text-kn-text-2" data-testid="supplier-eligibility-empty">Belum ada uji ulang per supplier untuk SKU ini.</p>
        : <ul className="divide-y divide-kn-divider">{data.suppliers.map((g) => <SupplierRow key={g.supplier_id} g={g} />)}</ul>}
    </div>
  );
}
