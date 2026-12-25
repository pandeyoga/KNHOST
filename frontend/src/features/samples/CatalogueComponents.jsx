import { useState } from "react";
import { changeCatalogueSoft } from "./sampleApi";
import { KNSelect } from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";

/** L06 LN-060 — komponen catalogue: dasar 1 yd per warna (tetap) + soft 2 yd (bisa diganti sebelum ke gudang). */
export default function CatalogueComponents({ order, canEdit, onChanged }) {
  const cat = order.catalogue;
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (!cat) return null;
  const editable = canEdit && ["waiting_approval", "approved"].includes(order.status);
  const change = async (pid) => {
    setBusy(true); setErr("");
    try { await changeCatalogueSoft(order.id, pid); onChanged?.(); } catch (e) { setErr(apiErrorText(e, "Gagal mengganti warna soft.")); } finally { setBusy(false); }
  };
  return (
    <div data-testid="catalogue-components" className="rounded-md bg-kn-warning-soft p-2.5 text-fs-12">
      <p className="text-fs-12 font-semibold text-kn-warning-text">Katalog · {cat.base.length} warna × 1 yd + soft 2 yd = {formatQty(cat.total_qty)} yd</p>
      <p className="mt-1">Dasar: {cat.base.map((c) => c.color || c.product_name).join(", ")}</p>
      <div className="mt-1 flex items-center gap-2">
        <span>Soft:</span>
        {editable ? (
          <div className="min-w-[160px]">
            <KNSelect data-testid="catalogue-soft-select" aria-label="Warna soft" className="field !h-7 text-fs-12" disabled={busy}
              value={cat.soft?.product_id || ""} onValueChange={(v) => v && v !== cat.soft?.product_id && change(v)}
              options={cat.base.map((c) => ({ value: c.product_id, label: c.color || c.product_name }))} />
          </div>
        ) : <b data-testid="catalogue-soft-label">{cat.soft?.color || "—"}</b>}
      </div>
      {err && <p className="mt-1 text-kn-danger-text">{err}</p>}
    </div>
  );
}
