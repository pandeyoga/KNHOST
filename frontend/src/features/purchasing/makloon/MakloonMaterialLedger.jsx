/** L04 LN-043 — buku bahan makloon: cadangan vs fisik vs di mitra vs terpakai/kembali/susut, plus penjelasan.
 * Cek layar pemilik 16 Nov ("deskripsi kartunya bertumpuk"): enam baris keterangan di bawah kotak angka sebagian besar
 * mengulang angka kotak itu sendiri. Kini yang perlu tindakan (kunci roll, belum terkunci, kekurangan, selisih belum
 * dijelaskan) tetap tampil; penjelasan angka (stok gudang, butir penjelasan, hasil aktual vs estimasi) dilipat di
 * "Lihat penjelasan angka". */
import { useEffect, useState } from "react";
import { Scale } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { Panel } from "../../../components/DetailParts";
import { formatQty } from "../../../utils/formatters";

const CELLS = [["forecast_need", "Kebutuhan (estimasi)"], ["reserved", "Dicadangkan"], ["issued", "Dikirim ke mitra"],
  ["at_partner", "Masih di mitra"], ["consumed", "Terpakai jadi hasil"], ["returned", "Kembali ke gudang"], ["lost", "Susut/hilang"]];

export default function MakloonMaterialLedger({ mkoId, version }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    axios.get(`${API}/makloon-orders/${mkoId}/material-ledger`).then(({ data }) => setD(data)).catch(() => setD(null));
  }, [mkoId, version]);
  if (!d || !d.material_product_id) return null;
  const vals = { forecast_need: d.forecast_need, reserved: d.reservation.active, ...d.material };
  return (
    <Panel icon={Scale} title={`Buku bahan · ${d.material_name}`} testId="mko-material-ledger" className="max-sm:!pb-14"
      right={<span className={`rounded-full px-2 py-0.5 text-fs-12 font-semibold ${d.reconciled ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-danger-soft text-kn-danger-text"}`} data-testid="mko-ledger-reconciled">{d.reconciled ? "Seimbang" : "Ada selisih"}</span>}>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4 lg:grid-cols-7">
        {CELLS.map(([k, label]) => (
          <div key={k} className="rounded-lg bg-kn-neutral-soft p-1.5">
            <p className="text-fs-12 font-semibold text-kn-text-2">{label}</p>
            <p className="text-fs-13 font-bold tabular-nums" data-testid={`mko-ledger-${k}`}>{formatQty(vals[k] || 0)} {d.unit}</p>
          </div>
        ))}
      </div>
      {/* FIX-9 — cadangan dikunci per roll: roll mana, gudang mana; sisa belum terkunci bila stok kurang */}
      {(d.reservation.locks || []).length > 0 && (
        <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="mko-ledger-locks">
          Terkunci di roll: {d.reservation.locks.slice(0, 12).map((x) => `${x.roll_no} (${x.warehouse_name}) ${formatQty(x.qty)}`).join(" · ")}
          {d.reservation.locks.length > 12 ? ` · +${d.reservation.locks.length - 12} roll` : ""}
        </p>
      )}
      {d.reservation.unlocked > 0 && <p className="mt-1 text-fs-12 text-kn-warning-text" data-testid="mko-ledger-unlocked">Belum terkunci {formatQty(d.reservation.unlocked)} {d.unit} — stok roll bebas di gudang sumber tidak cukup; tetap dikurangkan dari Tersedia.</p>}
      {d.reservation.shortage > 0 && <p className="mt-1.5 text-fs-12 text-kn-warning-text" data-testid="mko-ledger-shortage">Kekurangan cadangan {formatQty(d.reservation.shortage)} {d.unit} — stok bebas tidak cukup saat komitmen dibuat.</p>}
      <details className="mt-1.5" data-testid="mko-ledger-details">
        <summary className="cursor-pointer text-fs-12 font-semibold text-kn-action" data-testid="mko-ledger-details-toggle">
          Lihat penjelasan angka</summary>
        <div className="mt-1 space-y-1 text-fs-12 text-kn-text-2">
          {d.stock_now && <p data-testid="mko-ledger-stock">Stok gudang sekarang: fisik {formatQty(d.stock_now.available_physical)} · dicadangkan semua order {formatQty(d.stock_now.reserved_all_orders)} · bebas untuk komitmen baru {formatQty(d.stock_now.free_for_new_commitment)} {d.unit}</p>}
          <ul className="space-y-0.5 text-kn-text" data-testid="mko-ledger-explain">
            {d.explain.map((x, i) => <li key={`ex${i}`}>• {x}</li>)}
          </ul>
          {d.steps.filter((s) => s.actual_output != null).map((s) => (
            <p key={s.seq} data-testid={`mko-ledger-output-${s.seq}`}>
              Langkah {s.seq}: hasil aktual {formatQty(s.actual_output)} {s.output_unit} vs estimasi {formatQty(s.forecast_output)} ({s.output_variance >= 0 ? "+" : ""}{formatQty(s.output_variance)}) — stok & nilai memakai hasil aktual.
            </p>
          ))}
        </div>
      </details>
      {d.steps.filter((s) => !s.reconciled).map((s) => (
        <p key={`u${s.seq}`} className="mt-1 text-fs-12 font-semibold text-kn-danger-text" data-testid={`mko-ledger-gap-${s.seq}`}>Langkah {s.seq}: {formatQty(s.unexplained)} {s.input_unit} belum dijelaskan.</p>
      ))}
    </Panel>
  );
}
