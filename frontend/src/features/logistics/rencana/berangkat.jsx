/**
 * Berangkat dengan muatan kurang (G4-A) — server menolak sekali dan menyebut barang serta roll yang belum naik; petugas atau
 * sopir melihat daftarnya, lalu memutuskan. Dipakai rincian perjalanan di komputer dan HP sopir.
 */
import { askConfirm } from "../../../services/confirmService";
import { formatQty } from "../../../utils/formatters";
import { berangkatkan } from "./rencanaApi";

/** Barang yang belum dimuat, satu baris per barang beserta rollnya. */
export function KurangMuat({ rows = [], testId = "kurang-muat" }) {
  return (
    <span className="grid gap-1.5" data-testid={testId}>
      {rows.map((x, i) => (
        <span key={`${x.order_id || ""}-${x.product_id}-${i}`} className="block text-kn-warning-text">
          <span className="block font-medium">{x.product_name} {formatQty(x.qty)} {x.unit}</span>
          <span className="block text-fs-12">{[x.customer_name, x.rolls?.length ? `roll ${x.rolls.map((r) => r.roll_no + (r.diambil ? "" : " (belum diambil)")).join(", ")}` : "belum ada rollnya"].filter(Boolean).join(" · ")}</span>
        </span>))}
    </span>
  );
}

/** Berangkatkan perjalanan `id`. Muatannya kurang → tanya dulu; petugas membatalkan → null. */
export async function berangkatDenganTanya(id) {
  try { return await berangkatkan(id); } catch (e) {
    const d = e?.response?.data?.detail;
    if (d?.code !== "KURANG_MUAT") throw e;
    const jadi = await askConfirm({ title: "Berangkat dengan muatan kurang?", confirmLabel: "Tetap berangkat", cancelLabel: "Muat dulu", testId: "kurang-muat-tanya",
      message: <span className="grid gap-2"><span>Barang ini belum dimuat. Bila tetap berangkat, sisanya kembali ke papan Rencana kirim.</span><KurangMuat rows={d.kurang} testId="kurang-muat-daftar" /></span> });
    return jadi ? berangkatkan(id, true) : null;
  }
}
