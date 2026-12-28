import { formatCurrency, formatDateTime, isMasked } from "../../../utils/formatters";
import { Bagian } from "../../purchasing/daftarBagian";

/**
 * POVersionHistory — Phase 7.2: riwayat amandemen PO (snapshot + diff per versi).
 * Menampilkan `po.amendments[]` (terbaru di atas). Tiap entri bisa di-expand untuk
 * melihat detail perubahan (from → to) + ringkasan snapshot sebelum revisi.
 *
 * Props: amendments (array)
 */
const fmtDateTime = (iso) => (iso ? formatDateTime(iso) : "");

// S2 (pelatihan 18 Nov) — harga baris juga rupiah, qty berpemisah ribuan (dulu "1000 → 7000", "14000 → 14500").
const MONEY_FIELDS = new Set(["total", "grand_total", "item_price"]);

function fmtVal(field, v) {
  if (v === null || v === undefined || v === "-") return "-";
  if (MONEY_FIELDS.has(field) && isMasked(v)) return formatCurrency(v);
  if (MONEY_FIELDS.has(field) && !isNaN(Number(v))) return formatCurrency(Number(v));
  if (field === "item_qty" && !isNaN(Number(v))) return Number(v).toLocaleString("id-ID", { maximumFractionDigits: 2 });
  return String(v);
}

export default function POVersionHistory({ amendments = [] }) {
  const list = Array.isArray(amendments) ? amendments : [];
  if (list.length === 0) return null;
  const sorted = [...list].sort((a, b) => (b.version || 0) - (a.version || 0));
  return (
    <Bagian judul="Riwayat revisi" testId="po-version-history">
      <ol className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
        {sorted.map((amd, i) => {
          const changes = Array.isArray(amd.changes) ? amd.changes : [];
          const snap = amd.snapshot_before || {};
          return (
            <li key={amd.version} data-testid={`po-amendment-${amd.version}`} className="py-2">
              <details open={i === 0}>
                <summary data-testid={`po-amendment-toggle-${amd.version}`} className="cursor-pointer">
                  <b>Revisi ke-{Math.max(1, Number(amd.version || 1) - 1)}</b>: {amd.reason || "tanpa alasan"}
                  <span className="block pl-4 text-fs-12 text-kn-text-2">{[amd.amended_by, fmtDateTime(amd.amended_at), `${changes.length} perubahan`].filter(Boolean).join(", ")}</span>
                </summary>
                <div data-testid={`po-amendment-detail-${amd.version}`} className="pl-4 pt-1.5">
                  {changes.map((c, j) => (
                    <p key={j} data-testid={`po-amendment-${amd.version}-change-${j}`}><span className="text-kn-text-2">{c.label}:</span> {fmtVal(c.field, c.from)} → <b>{fmtVal(c.field, c.to)}{c.price !== undefined && `, ${formatCurrency(c.price)} per satuan`}</b></p>
                  ))}
                  <p className="mt-1 text-fs-12 text-kn-text-2">
                    Sebelumnya: {snap.supplier_name || "—"}, {snap.warehouse_name || "—"}, {(snap.items || []).length} barang, total {formatCurrency(snap.grand_total || snap.total_amount || 0)}.
                  </p>
                </div>
              </details>
            </li>
          );
        })}
      </ol>
    </Bagian>
  );
}
