/** L03 LN-034 — kelayakan SKU per supplier: hasil terbaru, terdahulu, dan siklus berjalan (dari histori). */
import { useEffect, useState } from "react";
import StatusBadge from "../../components/StatusBadge";
import { Bagian } from "../purchasing/daftarBagian";
import { supplierEligibility } from "./rndApi";

const NADA = { pass: "success", fail_pending_pic: "danger", fail_decided: "danger", fail_override: "warning", open: "info" };
const Hasil = ({ c, testId }) => <span data-testid={testId}><StatusBadge tone={NADA[c.state] || "info"} label={c.state_label} /></span>;

function SupplierRow({ g }) {
  return (
    <li className="py-2 text-fs-14" data-testid={`elig-supplier-${g.supplier_id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">{g.supplier_name || "Pemasok tanpa nama"}</span>
        <span data-testid={`elig-status-${g.supplier_id}`}><StatusBadge tone={g.eligible ? "success" : "neutral"} label={g.eligible ? "Layak" : "Belum layak"} /></span>
      </div>
      <div className="mt-1 grid gap-1 text-kn-text-2">
        <p className="flex flex-wrap items-center gap-2" data-testid={`elig-latest-${g.supplier_id}`}>{g.latest ? <>Uji terakhir {g.latest.number} <Hasil c={g.latest} testId={`elig-latest-state-${g.supplier_id}`} /></> : "Belum ada hasil uji"}</p>
        {g.previous.length > 0 && <p className="flex flex-wrap items-center gap-2" data-testid={`elig-previous-${g.supplier_id}`}>Sebelumnya {g.previous.map((c) => <span key={c.sample_id} className="inline-flex items-center gap-1">{c.number} <Hasil c={c} /></span>)}</p>}
        {g.open.length > 0 && <p data-testid={`elig-open-${g.supplier_id}`}>Sedang diuji: {g.open.map((c) => c.number).join(", ")}</p>}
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
    <Bagian judul="Kelayakan tiap pemasok" testId="supplier-eligibility-panel">
      {data.suppliers.length === 0
        ? <p className="text-fs-14 text-kn-text-2" data-testid="supplier-eligibility-empty">Barang ini belum pernah diuji ulang per pemasok.</p>
        : <ul className="divide-y divide-kn-row border-y border-kn-divider">{data.suppliers.map((g) => <SupplierRow key={g.supplier_id} g={g} />)}</ul>}
    </Bagian>
  );
}
