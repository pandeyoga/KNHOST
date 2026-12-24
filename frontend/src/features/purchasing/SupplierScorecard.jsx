import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { Bagian, DaftarNilai } from "./daftarBagian";

/** SupplierScorecard — tab "Skor" di kartu pemasok, dihitung dari PO, penerimaan, dan retur yang sebenarnya (hanya dibaca). */
const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toLocaleString("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`);

export default function SupplierScorecard({ supplierId }) {
  const [card, setCard] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try { const res = await axios.get(`${API}/suppliers/${supplierId}/scorecard`); setCard(res.data); setError(""); }
    catch (e) { setError(e.response?.data?.detail || "Skor pemasok belum bisa dimuat."); }
  }, [supplierId]);
  useEffect(() => { setCard(null); load(); }, [load]);

  if (error) return <ErrorNotice message={error} onRetry={load} testId="scorecard-error" />;
  if (!card) return <p data-testid="scorecard-loading" className="py-6 text-fs-14 text-kn-text-2">Memuat</p>;
  // G4-C R2 — pemasok non-produk tidak dinilai skor: kalimat dari server, bukan ajakan menunggu PO.
  if (!card.has_data) {
    return <p data-testid="scorecard-empty" className="py-6 text-fs-14 text-kn-text-2">{card.applicable === false ? card.message : "Belum ada PO untuk pemasok ini. Skor terisi sesudah ada barang yang diterima."}</p>;
  }
  const m = card.metrics || {};
  const lama = m.avg_lead_time_days;
  return (
    <div data-testid="supplier-scorecard" className="grid gap-5">
      <DaftarNilai isi={[
        ["Penilaian", m.rating === null || m.rating === undefined ? "Belum dinilai" : `${m.rating.toLocaleString("id-ID", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} dari 5`, "scorecard-rating-value"],
        ["Datang tepat waktu", `${pct(m.on_time_rate)} dari ${m.delivered_pos || 0} PO`, "scorecard-ontime"],
        ["Barang bagus", `${pct(m.quality_rate)}, ditolak ${pct(m.reject_rate)}`, "scorecard-quality"],
        ["Jumlah terpenuhi", `${pct(m.fill_rate)} (${formatQty(m.received_qty)} dari ${formatQty(m.ordered_qty)})`, "scorecard-fill"],
        ["Lama kirim", `${lama === null || lama === undefined ? "—" : `rata-rata ${lama} hari`}, janjinya ${card.lead_time_days_default || 0} hari`, "scorecard-leadtime"],
        ["Total belanja", `${formatCurrency(m.total_spend)} dari ${m.total_pos || 0} PO`, "scorecard-spend"],
        ["Jumlah ditolak", `${formatQty(m.rejected_qty)}, ${m.return_count || 0} retur`, "scorecard-reject"],
      ]} />
      <Bagian judul="Pesanan pembelian">
        <ResponsiveTable testId="scorecard-pos" what="PO" rows={card.purchase_orders || []} rowKey="po_id" rowTestId={(po) => `scorecard-po-${po.po_id}`} columns={[
          { key: "po_number", header: "Nomor", mobile: "title", render: (po) => <b>{po.po_number}</b> },
          { key: "status", header: "Status", mobile: "badge", render: (po) => <StatusBadge status={po.status} domain="purchase_order" /> },
          { key: "received", header: "Diterima", align: "right", render: (po) => `${formatQty(po.received_qty)} dari ${formatQty(po.ordered_qty)}` },
          { key: "total_amount", header: "Nilai", align: "right", render: (po) => formatCurrency(po.total_amount) },
          { key: "lead", header: "Lama kirim", align: "right", render: (po) => (po.lead_time_days === null || po.lead_time_days === undefined ? "—" : `${po.lead_time_days} hari`) },
          { key: "on_time", header: "Tepat waktu", render: (po) => (po.on_time === null || po.on_time === undefined ? "—"
            : <span data-testid={`scorecard-po-${po.on_time ? "ontime" : "late"}-${po.po_id}`} className={po.on_time ? "" : "text-kn-warning-text"}>{po.on_time ? "Tepat" : "Telat"}</span>) },
        ]} />
      </Bagian>
    </div>
  );
}
