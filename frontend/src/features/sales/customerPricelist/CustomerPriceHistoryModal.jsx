/**
 * CustomerPriceHistoryModal (F1b) — riwayat harga langganan satu produk untuk satu
 * pelanggan: nominal, masa berlaku, status (berlaku / terjadwal / menunggu persetujuan /
 * ditolak / kadaluarsa) dan siapa yang menetapkannya.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { notifySuccess } from "../../../utils/feedback";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";

const STATUS_META = {
  current: { label: "Berlaku", tone: "success" },
  scheduled: { label: "Terjadwal", tone: "info" },
  pending_approval: { label: "Menunggu persetujuan", tone: "warning" },
  rejected: { label: "Ditolak", tone: "danger" },
  expired: { label: "Kedaluwarsa", tone: "neutral" },
  inactive: { label: "Nonaktif", tone: "neutral" },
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
      setErr(apiErrorText(e, "Riwayat harga gagal dimuat."));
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
    }).then((r) => { if (live) setBought((r.data?.items || []).map((b, i) => ({ ...b, baris: i }))); }).catch(() => { if (live) setBought([]); });
    return () => { live = false; };
  }, [customer.id, row.product_id, entityId]);

  const deactivate = async (id, dilihat) => {
    try {
      const r = await axios.delete(`${API}/customer-prices/${id}`, { params: { dilihat } });
      if (r.data?.berikutnya) notifySuccess(`Harga dinonaktifkan. Yang dipakai toko ini sekarang ${formatCurrency(r.data.berikutnya.price)}.`);
      await load();
      onChanged();
    } catch (e) {
      await load();   // G2-C — baru diputus manajer: status terbarunya tampil bersama pesannya
      setErr(apiErrorText(e, "Harga gagal dinonaktifkan."));
    }
  };

  const DIBELI = [
    { key: "tgl", header: "Tanggal", render: (b) => fmtDate(b.date) },
    { key: "so", header: "Pesanan", mobile: "title", render: (b) => b.so_number },
    { key: "qty", header: "Jumlah", align: "right", render: (b) => `${formatQty(b.qty)} ${b.unit}` },
    { key: "harga", header: "Harga", align: "right", mobile: "amount", render: (b) => (
      <span><b>{formatCurrency(b.price)}</b>
        {Number(b.normal_price || 0) > Number(b.price || 0) && <span className="block text-fs-12 text-kn-text-2">normal {formatCurrency(b.normal_price)}</span>}</span>
    ) },
    { key: "asal", header: "Asal harga", render: (b) => b.price_source_label },
  ];
  const DIATUR = [
    { key: "harga", header: "Harga", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.sell_price)}</b> },
    { key: "mulai", header: "Berlaku", mobile: "title", render: (r) => `${fmtDate(r.valid_from)} sampai ${r.valid_until ? fmtDate(r.valid_until) : "seterusnya"}` },
    { key: "status", header: "Status", mobile: "badge", render: (r) => { const sm = STATUS_META[r.effective_status] || STATUS_META.inactive; return <StatusBadge status={r.effective_status} label={sm.label} tone={sm.tone} />; } },
    { key: "catatan", header: "Catatan", wrap: true, mobileWrap: true, render: (r) => <span>{r.note || "—"}{r.created_by && <span className="block text-fs-12 text-kn-text-2">oleh {r.created_by}</span>}</span> },
  ];
  const bisaMati = (r) => canManage && r.status !== "inactive" && r.status !== "rejected";

  return (
    <FormModal open onClose={onClose} testId="cpl-history-modal" size="lg" dirty={false} title={`Riwayat harga ${row.product_name}`}
      subtitle={`${customer.name}, ${row.sku}. Harga umum ${formatCurrency(row.global_price)}/${row.base_unit}`}
      footer={<div className="kn-modal-actions"><Button onClick={onClose} testId="cpl-history-tutup">Tutup</Button></div>}>
      <div className="space-y-5 text-fs-13">
        <section data-testid="cpl-bought">
          <h4 className="mb-2 font-semibold">Pernah dibeli</h4>
          <ResponsiveTable testId="cpl-bought-table" columns={DIBELI} rows={bought || []} loading={bought === null} what="pembelian"
            rowKey={(b) => b.baris} rowTestId={(b) => `cpl-bought-row-${b.baris}`} empty={<p className="py-3 text-kn-text-2" data-testid="cpl-bought-empty">Belum pernah membeli barang ini.</p>} />
        </section>
        <section>
          <h4 className="mb-2 font-semibold">Harga langganan yang diatur</h4>
          <ErrorNotice message={err} testId="cpl-history-error" />
          <ResponsiveTable testId="cpl-hist-table" columns={DIATUR} rows={records} loading={loading} what="harga" rowKey="id" rowTestId={(r) => `cpl-hist-row-${r.id}`}
            empty={<p className="py-3 text-kn-text-2" data-testid="cpl-history-empty">Belum ada harga pelanggan untuk barang ini. Pesanan memakai harga PT atau harga umum.</p>}
            actions={canManage ? (r) => (bisaMati(r) ? <Button kecil testId={`cpl-deactivate-${r.id}`} onClick={() => deactivate(r.id, r.status)}>Nonaktifkan</Button> : null) : undefined} />
        </section>
      </div>
    </FormModal>
  );
}
