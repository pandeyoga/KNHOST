/**
 * AtpDetailPanel (F2b) — Detail ATP future-aware untuk satu produk:
 * available + incoming(PO+ETA, dalam horizon) − pending demand (Pending SO).
 * Lazy-fetch saat baris produk diperluas. Sumber: GET /api/stock/atp.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatDate, formatQty } from "../../utils/formatters";
import ProductPurchaseHistory from "./ProductPurchaseHistory";


export default function AtpDetailPanel({ productId, ownerEntityId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true); setErr("");
      try {
        const params = { product_id: productId };
        if (ownerEntityId) params.owner_entity_id = ownerEntityId;
        const r = await axios.get(`${API}/stock/atp`, { params });
        if (alive) setData(r.data);
      } catch (e) {
        if (alive) setErr(e.response?.data?.detail || "Gagal memuat ATP.");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [productId, ownerEntityId]);

  if (loading) return <LoadingLine testId="sb-atp-loading" text="Memuat perhitungan…" />;
  if (err) return <ErrorNotice message={err} testId="sb-atp-error" />;
  if (!data) return null;

  const baris = [["Tersedia", data.available, "avail"], ...(data.pilih_roll > 0 ? [["Di bawah grade kodenya, pilih rollnya", data.pilih_roll, "pilih-roll"]] : []), [`Akan datang (${data.horizon_days} hari)`, data.incoming_in_horizon, "incoming"],
    ["Pesanan menunggu", data.pending_total, "pending"], ["Siap dijanjikan", data.atp_horizon, "horizon"]];
  return (
    <section data-testid={`sb-atp-detail-${productId}`} className="grid gap-4 border-t border-kn-divider pt-4">
      <h4 className="text-fs-14 font-bold">Asal angka siap dijanjikan</h4>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-fs-14 sm:grid-cols-4">
        {baris.map(([l, v, k]) => (
          <div key={k} data-testid={`sb-atp-${k}-${productId}`}>
            <dt className="text-fs-13 text-kn-text-2">{l}</dt>
            <dd className={`font-bold tabular-nums ${Number(v) < 0 ? "text-kn-danger-text" : ""}`}>{formatQty(v)}</dd>
          </div>
        ))}
      </dl>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <ResponsiveTable testId={`sb-atp-datang-${productId}`} rows={data.incoming || []} rowKey={(i, n) => `${i.po_number || "po"}-${n}`}
          empty="Tidak ada PO yang akan datang." columns={[
            { key: "po_number", header: "PO akan datang", mobile: "title", render: (i) => i.po_number || "PO tanpa nomor" },
            { key: "eta", header: "Perkiraan", render: (i) => <span className={i.within_horizon ? "" : "text-kn-text-2"} title={i.within_horizon ? "" : `Di luar ${data.horizon_days} hari, belum dihitung`}>{formatDate(i.eta)}</span> },
            { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (i) => formatQty(i.qty) },
          ]} />
        <div>
          <ResponsiveTable testId={`sb-atp-tunggu-${productId}`} rows={data.pending_demand || []} rowKey={(d, n) => `${d.order_number || "so"}-${n}`}
            empty="Tidak ada pesanan yang menunggu." columns={[
              { key: "order_number", header: "Pesanan menunggu", mobile: "title" },
              { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 160 },
              { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (d) => formatQty(d.qty) },
            ]} />
          {data.janji_qty > 0 && (
            <p data-testid={`sb-atp-janji-${productId}`} className="mt-1 text-fs-13 text-kn-text-2">
              {formatQty(data.janji_qty)} sudah tiba dan disimpan untuk pesanan di atas, jadi tidak dihitung lagi sebagai menunggu.
            </p>
          )}
        </div>
      </div>
      {/* Kartu asal: riwayat pembelian barang ini. */}
      <ProductPurchaseHistory productId={productId} ownerEntityId={ownerEntityId} />
    </section>
  );
}
