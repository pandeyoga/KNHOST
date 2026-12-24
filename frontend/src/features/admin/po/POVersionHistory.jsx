import { useState } from "react";
import { History, ChevronDown, ChevronRight, ArrowRight, PlusCircle, MinusCircle, Pencil } from "lucide-react";
import { formatCurrency } from "../../../utils/formatters";

/**
 * POVersionHistory — Phase 7.2: riwayat amandemen PO (snapshot + diff per versi).
 * Menampilkan `po.amendments[]` (terbaru di atas). Tiap entri bisa di-expand untuk
 * melihat detail perubahan (from → to) + ringkasan snapshot sebelum revisi.
 *
 * Props: amendments (array), currentVersion (number)
 */
function fmtDateTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("id-ID", {
      day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
  } catch { return String(iso); }
}

// S2 (pelatihan 18 Nov) — harga baris juga rupiah, qty berpemisah ribuan (dulu "1000 → 7000", "14000 → 14500").
const MONEY_FIELDS = new Set(["total", "grand_total", "item_price"]);

function fmtVal(field, v) {
  if (v === null || v === undefined || v === "-") return "-";
  if (MONEY_FIELDS.has(field) && !isNaN(Number(v))) return formatCurrency(Number(v));
  if (field === "item_qty" && !isNaN(Number(v))) return Number(v).toLocaleString("id-ID", { maximumFractionDigits: 2 });
  return String(v);
}

function ChangeIcon({ field }) {
  if (field === "item_add") return <PlusCircle size={12} className="text-kn-success-text" />;
  if (field === "item_remove") return <MinusCircle size={12} className="text-kn-danger-text" />;
  return <Pencil size={11} className="text-kn-special-text" />;
}

export default function POVersionHistory({ amendments = [], currentVersion = 1 }) {
  const list = Array.isArray(amendments) ? amendments : [];
  const [openVer, setOpenVer] = useState(list.length ? Math.max(...list.map((a) => a.version || 0)) : null);
  if (list.length === 0) return null;
  const sorted = [...list].sort((a, b) => (b.version || 0) - (a.version || 0));

  return (
    <div data-testid="po-version-history" className="rounded-md border border-kn-divider overflow-hidden">
      <div className="px-2.5 py-1.5 bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2 border-b border-kn-divider flex items-center gap-1.5">
        <History size={12} /> Riwayat Amandemen ({list.length})
        <span className="ml-auto rounded bg-[#F3E8FF] px-1.5 py-0.5 text-fs-12 font-semibold text-kn-special-text normal-case">v{currentVersion} aktif</span>
      </div>
      <div>
        {sorted.map((amd) => {
          const isOpen = openVer === amd.version;
          const changes = Array.isArray(amd.changes) ? amd.changes : [];
          const snap = amd.snapshot_before || {};
          return (
            <div key={amd.version} data-testid={`po-amendment-${amd.version}`} className="border-b border-kn-divider last:border-0">
              <button data-testid={`po-amendment-toggle-${amd.version}`}
                onClick={() => setOpenVer(isOpen ? null : amd.version)}
                className="w-full flex items-start gap-2 px-2.5 py-2 text-left hover:bg-kn-neutral-soft transition-colors">
                <span className="mt-0.5 text-kn-text-2">{isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</span>
                <span className="flex h-5 min-w-[34px] items-center justify-center rounded bg-[#F3E8FF] px-1 text-fs-12 font-bold text-kn-special-text">v{amd.version}</span>
                <div className="min-w-0 flex-1">
                  <p className="text-fs-12 font-semibold text-kn-text truncate">{amd.reason || "(tanpa alasan)"}</p>
                  <p className="text-fs-12 text-kn-text-2">
                    oleh <span className="font-medium text-kn-neutral">{amd.amended_by || "—"}</span> · {fmtDateTime(amd.amended_at)} · {changes.length} perubahan
                  </p>
                </div>
              </button>
              {isOpen && (
                <div data-testid={`po-amendment-detail-${amd.version}`} className="px-3 pb-2.5 pt-0.5 space-y-2">
                  {changes.length === 0 ? (
                    <p className="text-fs-12 text-kn-text-2 italic">Tidak ada perubahan tercatat.</p>
                  ) : (
                    <div className="rounded-md border border-kn-divider overflow-hidden">
                      {changes.map((c, j) => (
                        <div key={j} data-testid={`po-amendment-${amd.version}-change-${j}`}
                          className="flex items-center gap-2 px-2 py-1 border-b border-[#F2F3F5] last:border-0 text-fs-12">
                          <ChangeIcon field={c.field} />
                          <span className="min-w-0 flex-1 truncate text-kn-neutral">{c.label}</span>
                          <span className="tabular-nums text-kn-text-2 line-through">{fmtVal(c.field, c.from)}</span>
                          <ArrowRight size={11} className="text-kn-text-2 shrink-0" />
                          <span className="tabular-nums font-semibold text-kn-text">{fmtVal(c.field, c.to)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {/* Snapshot ringkas sebelum revisi */}
                  <div className="rounded-md bg-kn-neutral-soft border border-kn-divider px-2.5 py-1.5 text-fs-12 text-kn-text-2">
                    <p className="font-semibold text-kn-neutral mb-0.5">Isi sebelum revisi (v{snap.version ?? "—"})</p>
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                      <span>Supplier: <b className="text-kn-neutral">{snap.supplier_name || "—"}</b></span>
                      <span>Gudang: <b className="text-kn-neutral">{snap.warehouse_name || "—"}</b></span>
                      <span>Subtotal: <b className="tabular-nums text-kn-neutral">{formatCurrency(snap.total_amount || 0)}</b></span>
                      <span>Grand Total: <b className="tabular-nums text-kn-neutral">{formatCurrency(snap.grand_total || 0)}</b></span>
                      <span>Item: <b className="text-kn-neutral">{(snap.items || []).length}</b></span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
