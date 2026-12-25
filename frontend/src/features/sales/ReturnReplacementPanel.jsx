import { useCallback, useEffect, useState } from "react";
import { Repeat } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import { formatCurrency } from "../../utils/formatters";
import { isQc2 } from "./returns/qc2Labels";

// 23 Okt — formatter baku (dulu toLocaleString tanpa batas desimal → "Rp 20.998,967").
const rp = (v) => formatCurrency(v);
const errText = (e) => e.response?.data?.detail?.message || e.response?.data?.detail || e.message;

// LN-090 — pesanan pengganti nyata: qty dari QC (yard), harga transaksi asal, saldo retur → selisih.
export default function ReturnReplacementPanel({ ret, onChanged, onNavigate }) {
  const [pv, setPv] = useState(null);
  const [qty, setQty] = useState({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => axios.get(`${API}/sales-returns/${ret.id}/replacement`).then((r) => {
    setPv(r.data);
    setQty(Object.fromEntries(r.data.obligation.map((o) => [o.product_id, o.qty_yard ?? ""])));
  }).catch(() => setPv(null)), [ret.id]);
  // A3 retur (pelatihan 18 Nov) — penyelesaian PER ROLL "Tukar Barang" tidak mengubah tipe retur (tetap "retur"), tetapi
  // server menandai `exchange_pending` dan menerima pesanan pengganti (`return_replacement_service.create`, jalur per roll).
  // Dulu panel hanya tampil untuk tipe "penggantian" → Admin Sales tidak punya tombol [Buat pesanan pengganti] walau
  // antrean Meja Admin Sales "Retur tukar — buat pesanan pengganti" menunjuk retur ini.
  const perRoll = Object.keys(ret.roll_outcomes || {}).length > 0;
  // G6-C — yang diputus Finance per roll, bukan yang diminta toko: "Ganti barang" yang diputus Refund tidak punya pengganti.
  const isExchange = !!ret.exchange_pending || !!ret.replacement_order_id
    || (ret.return_type === "penggantian" && !isQc2(ret) && !perRoll);
  useEffect(() => { if (isExchange) load(); }, [load, isExchange, ret.updated_at]);
  if (!isExchange || !pv) return null;
  const s = pv.summary || {};
  const create = async () => {
    setErr(""); setBusy(true);
    try {
      const items = Object.entries(qty).filter(([, v]) => Number(v) > 0).map(([product_id, v]) => ({ product_id, qty_yard: Number(v) }));
      await axios.post(`${API}/sales-returns/${ret.id}/replacement-order`, { items });
      load(); onChanged?.();
    } catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  };
  const canCreate = (perRoll ? !!ret.exchange_pending : (!pv.order_id && ret.status === "credit_settled"))
    && canCurrent("order", "create");
  return (
    <div className="mb-3 rounded-lg border border-kn-divider bg-white px-3 py-2.5 space-y-2 text-xs" data-testid="return-replacement-panel">
      <div className="flex items-center gap-2 text-sm font-semibold"><Repeat size={14} className="text-kn-action" /> Pesanan pengganti
        <span className="text-xs font-normal text-kn-text-2">Kewajiban = qty aktual QC (yard) · harga transaksi asal</span></div>
      <table className="min-w-full" data-testid="replacement-obligation-table">
        <thead className="text-left text-kn-text-2"><tr>{["Produk", "Grade wajib", "Qty QC", "Kewajiban (yd)", "Harga asal", "Nilai", "Pengganti (yd)"].map((h) => <th key={h} className="py-1 pr-3">{h}</th>)}</tr></thead>
        <tbody>{pv.obligation.map((o) => (
          <tr key={o.product_id} data-testid={`replacement-row-${o.product_id}`}>
            <td className="pr-3">{o.product_name}</td>
            <td className="pr-3" data-testid={`replacement-grade-${o.product_id}`}>{o.sold_grade || "—"}</td>
            <td className="pr-3">{o.qty_base} {o.unit_base}</td>
            <td className="pr-3">{o.qty_yard ?? <span className="text-kn-warning-text" title={o.conversion_error} data-testid={`replacement-conv-missing-${o.product_id}`}>Faktor yard↔{o.unit_base} belum diatur di master produk</span>}</td>
            <td className="pr-3">{rp(o.unit_price_base)}/{o.unit_base}</td><td className="pr-3">{rp(o.value)}</td>
            <td>{canCreate && !o.conversion_error ? <input data-testid={`replacement-qty-${o.product_id}`} type="number" className="field w-24" value={qty[o.product_id] ?? ""}
                                    onChange={(e) => setQty({ ...qty, [o.product_id]: e.target.value })} /> : "—"}</td>
          </tr>))}</tbody>
      </table>
      {pv.order_id && (
        <div className="rounded-md bg-kn-action-soft p-2 space-y-0.5" data-testid="replacement-summary">
          <p>Pesanan pengganti: <button type="button" className="font-semibold text-kn-action" data-testid="replacement-order-link"
             onClick={() => onNavigate?.("orders")}>{pv.order_number}</button></p>
          <p>Nilai pengganti {rp(s.replacement_total)} · saldo retur dipakai {rp(s.credit_applied)} · <b data-testid="replacement-to-bill">ditagih {rp(s.to_bill)}</b> · sisa saldo customer {rp(s.remaining_credit)}</p>
          {s.credit_error && <p className="text-kn-warning-text">Saldo belum terpakai otomatis: {s.credit_error}</p>}
          <p className="text-kn-text-2">{s.rule}</p>
        </div>
      )}
      {(!pv.order_id || canCreate) && (
        <>
          {!canCreate && !pv.order_id && <p className="text-kn-warning-text" data-testid="replacement-hint">{perRoll
            ? "Selesaikan roll sebagai Tukar Barang setelah QC; nilainya menjadi saldo untuk pesanan pengganti."
            : "Selesaikan retur sebagai Saldo pelanggan setelah QC; nilainya dipakai untuk pesanan pengganti."}</p>}
          {canCreate && <button type="button" data-testid="replacement-create" disabled={busy} onClick={create} className="primary-button text-xs">Buat pesanan pengganti</button>}
        </>
      )}
      {err && <p className="text-kn-danger-text" data-testid="replacement-error">{err}</p>}
    </div>
  );
}
