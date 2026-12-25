/**
 * CustomerPriceHistoryModal (F1b) — riwayat harga langganan satu produk untuk satu
 * pelanggan: nominal, masa berlaku, status (berlaku / terjadwal / menunggu persetujuan /
 * ditolak / kadaluarsa) dan siapa yang menetapkannya.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, History, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency } from "../../../utils/formatters";

const STATUS_META = {
  current: { label: "Berlaku", tone: "bg-kn-success-soft text-kn-success-text" },
  scheduled: { label: "Terjadwal", tone: "bg-kn-action-soft text-kn-action" },
  pending_approval: { label: "Menunggu persetujuan", tone: "bg-kn-warning-soft text-kn-warning-text" },
  rejected: { label: "Ditolak", tone: "bg-kn-danger-soft text-kn-danger-text" },
  expired: { label: "Kadaluarsa", tone: "bg-kn-neutral-soft text-kn-text-2" },
  inactive: { label: "Nonaktif", tone: "bg-kn-neutral-soft text-kn-text-2" },
};

const fmtDate = (iso) => {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("id-ID",
      { day: "2-digit", month: "short", year: "2-digit" });
  } catch { return "—"; }
};

export default function CustomerPriceHistoryModal({
  row, customer, entityId, canManage, onClose, onChanged,
}) {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const res = await axios.get(`${API}/customer-prices/records`, {
        params: { customer_id: customer.id, product_id: row.product_id, entity_id: entityId },
      });
      setRecords(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setErr(e.response?.data?.detail || "Gagal memuat riwayat harga.");
    } finally {
      setLoading(false);
    }
  }, [customer.id, row.product_id, entityId]);

  useEffect(() => { load(); }, [load]);

  // M21 (pemilik 16 Nov) — harga yang BENAR-BENAR dibeli pelanggan (pesanan, qty, harga, asal harga).
  const [bought, setBought] = useState(null);
  useEffect(() => {
    let live = true;
    axios.get(`${API}/customer-prices/purchase-history`, {
      params: { customer_id: customer.id, product_id: row.product_id, entity_id: entityId },
    }).then((r) => { if (live) setBought(r.data?.items || []); }).catch(() => { if (live) setBought([]); });
    return () => { live = false; };
  }, [customer.id, row.product_id, entityId]);

  const deactivate = async (id, dilihat) => {
    try {
      await axios.delete(`${API}/customer-prices/${id}`, { params: { dilihat } });
      await load();
      onChanged();
    } catch (e) {
      await load();   // G2-C — baru diputus manajer: status terbarunya tampil bersama pesannya
      setErr(apiErrorText(e, "Gagal menonaktifkan harga."));
    }
  };

  return (
    <div className="fixed inset-0 z-[130] flex items-center justify-center bg-black/40 p-4"
      data-testid="cpl-history-modal">
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center gap-2 border-b border-kn-divider px-4 py-3">
          <History size={16} className="text-kn-action" />
          <h3 className="truncate text-fs-14 font-bold">Riwayat Harga · {row.product_name}</h3>
          <button data-testid="cpl-history-close" className="icon-button ml-auto" onClick={onClose}
            aria-label="Tutup"><X size={15} /></button>
        </div>
        <div className="overflow-auto p-4">
          <p className="mb-2 text-fs-12 text-kn-text-2">
            Pelanggan <b>{customer.name}</b> · {row.sku} · harga umum{" "}
            {formatCurrency(row.global_price)}/{row.base_unit}
          </p>
          <section className="mb-3" data-testid="cpl-bought">
            <p className="mb-1 text-fs-12 font-bold text-kn-text">Pernah dibeli</p>
            {bought === null ? (
              <div className="h-8 animate-pulse rounded bg-kn-neutral-soft" />
            ) : bought.length === 0 ? (
              <p className="text-fs-12 text-kn-text-2" data-testid="cpl-bought-empty">Belum pernah membeli barang ini.</p>
            ) : (
              <div className="overflow-auto rounded-md border border-kn-divider">
                <table className="w-full text-fs-12">
                  <thead>
                    <tr className="border-b border-kn-divider bg-kn-neutral-soft text-left text-kn-text-2">
                      <th className="px-3 py-1.5">Tanggal</th><th className="px-3 py-1.5">Pesanan</th>
                      <th className="px-3 py-1.5 text-right">Qty</th><th className="px-3 py-1.5 text-right">Harga</th>
                      <th className="px-3 py-1.5">Asal harga</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bought.map((b, i) => (
                      <tr key={`${b.so_id}-${i}`} data-testid={`cpl-bought-row-${i}`} className="border-b border-kn-divider last:border-0">
                        <td className="px-3 py-1.5 whitespace-nowrap">{fmtDate(b.date)}</td>
                        <td className="px-3 py-1.5 font-mono">{b.so_number}</td>
                        <td className="px-3 py-1.5 text-right tabular-nums">{b.qty} {b.unit}</td>
                        <td className="px-3 py-1.5 text-right font-semibold tabular-nums">
                          {formatCurrency(b.price)}
                          {Number(b.normal_price || 0) > Number(b.price || 0) && (
                            <span className="block text-kn-text-2 line-through">{formatCurrency(b.normal_price)}</span>
                          )}
                        </td>
                        <td className="px-3 py-1.5">{b.price_source_label}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <p className="mb-1 text-fs-12 font-bold text-kn-text">Harga langganan yang diatur</p>
          {err && (
            <div className="mb-2 flex items-center gap-1 text-fs-12 text-kn-danger-text">
              <AlertTriangle size={13} />{err}
            </div>
          )}
          {loading ? (
            <div className="grid gap-2">
              {[0, 1, 2].map((i) => <div key={i} className="h-9 animate-pulse rounded bg-kn-neutral-soft" />)}
            </div>
          ) : records.length === 0 ? (
            <div data-testid="cpl-history-empty" className="py-8 text-center text-fs-12 text-kn-text-2">
              Belum ada harga pelanggan untuk produk ini — pesanan memakai harga PT/umum.
            </div>
          ) : (
            <div className="overflow-auto rounded-md border border-kn-divider">
              <table className="w-full text-fs-12">
                <thead>
                  <tr className="border-b border-kn-divider bg-kn-neutral-soft text-left text-fs-12 font-semibold text-kn-text-2">
                    <th className="px-3 py-2 text-right">Harga</th>
                    <th className="px-3 py-2">Mulai</th>
                    <th className="px-3 py-2">Sampai</th>
                    <th className="px-3 py-2 text-center">Status</th>
                    <th className="px-3 py-2">Catatan</th>
                    {canManage && <th className="px-3 py-2" />}
                  </tr>
                </thead>
                <tbody>
                  {records.map((r) => {
                    const sm = STATUS_META[r.effective_status] || STATUS_META.inactive;
                    return (
                      <tr key={r.id} data-testid={`cpl-hist-row-${r.id}`}
                        className="border-b border-kn-divider last:border-0">
                        <td className="px-3 py-2 text-right font-semibold tabular-nums text-kn-action">
                          {formatCurrency(r.sell_price)}
                        </td>
                        <td className="px-3 py-2">{fmtDate(r.valid_from)}</td>
                        <td className="px-3 py-2">{r.valid_until ? fmtDate(r.valid_until) : "∞"}</td>
                        <td className="px-3 py-2 text-center">
                          <span className={`rounded px-1.5 py-0.5 text-fs-12 font-bold ${sm.tone}`}>
                            {sm.label}
                          </span>
                        </td>
                        <td className="max-w-[180px] truncate px-3 py-2 text-kn-text-2" title={r.note}>
                          {r.note || "—"}
                          {r.created_by && (
                            <span className="block text-fs-12 text-kn-text-2">oleh {r.created_by}</span>
                          )}
                        </td>
                        {canManage && (
                          <td className="px-3 py-2 text-right">
                            {r.status !== "inactive" && r.status !== "rejected" && (
                              <button data-testid={`cpl-deactivate-${r.id}`}
                                className="text-fs-12 text-kn-danger-text hover:underline"
                                onClick={() => deactivate(r.id, r.status)}>Nonaktifkan</button>
                            )}
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="flex justify-end border-t border-kn-divider px-4 py-3">
          <button className="btn-primary px-4 py-1.5 text-fs-12" onClick={onClose}>Tutup</button>
        </div>
      </div>
    </div>
  );
}
