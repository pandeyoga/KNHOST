/**
 * SuratJalanMuatanList — G1-E (SJ-1/SJ-2): Surat Jalan per MUATAN satu pesanan, satu baris per nomor SJ.
 *
 * Keputusan pemilik §O13: satu SJ = satu SO × satu gudang × satu truk; nomor mandiri + "Pengiriman ke-n"; packing list =
 * lampiran SJ. Tiap baris: nomor SJ · "Pengiriman ke-n" · barang · gudang · roll · jumlah · pengiriman logistiknya, dan bar
 * cetak jenis `shipment` (sumber = kepala nomor SJ → tanda tangan elektronik per nomor SJ). Menggantikan tombol truk per
 * baris barang (cetakan HTML lama `/shipments/{id}/surat-jalan`, dipensiunkan).
 *
 * Data: `GET /api/shipments/loads?order_id=` (izin `wms.view`, sama dengan server) — tanpa harga/biaya roll.
 * Cetak/unduh/tanda tangan dipagari `DocumentActionsBar` (izin `document.print`, `esign.sign`, `document_delivery.send`).
 */
import { useCallback, useEffect, useState } from "react";
import { Truck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import StatusBadge from "../../components/StatusBadge";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { openLogistics } from "./logisticsDeepLink";

const STAGE_TONE = { "": "neutral", prepared: "info", loaded: "info", in_transit: "warning", delivered: "success",
  failed: "danger" };

export default function SuratJalanMuatanList({ orderId, warehouseId = "", currentUser, testId = "sj-muatan",
  refreshKey = 0, emptyText = "Belum ada Surat Jalan untuk pesanan ini." }) {
  const allowed = can(currentUser?.permissions, "wms", "view");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!orderId || !allowed) return;
    setLoading(true);
    try {
      const r = await axios.get(`${API}/shipments/loads`, { params: { order_id: orderId } });
      setRows(Array.isArray(r.data) ? r.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat Surat Jalan."));
    } finally {
      setLoading(false);
    }
  }, [orderId, allowed]);
  useEffect(() => { load(); }, [load, refreshKey]);

  if (!allowed) return null;
  const shown = warehouseId ? rows.filter((r) => r.warehouse_id === warehouseId) : rows;
  return (
    <div data-testid={testId} className="space-y-1.5">
      {error && (
        <p data-testid={`${testId}-error`} className="text-fs-12 text-kn-danger-text">
          {error}{" "}
          <button type="button" className="link-button" onClick={load}>Coba lagi</button>
        </p>
      )}
      {loading && !rows.length && <p data-testid={`${testId}-loading`} className="text-fs-12 text-kn-text-2">Memuat Surat Jalan…</p>}
      {!loading && !error && shown.length === 0 && (
        <p data-testid={`${testId}-empty`} className="text-fs-12 text-kn-text-2">{emptyText}</p>
      )}
      {shown.map((r) => (
        <div key={r.id} data-testid={`${testId}-row-${r.id}`}
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-kn-divider bg-white px-2 py-1.5">
          <div className="min-w-0">
            <p className="text-fs-13 font-semibold text-kn-action">
              {r.shipment_no}
              <span data-testid={`${testId}-seq-${r.id}`} className="ml-1 text-fs-12 font-normal text-kn-text-2">
                · Pengiriman ke-{r.seq}
              </span>
            </p>
            <p className="truncate text-fs-12 text-kn-text-2" data-testid={`${testId}-isi-${r.id}`}>
              {[r.product_name, r.warehouse_name, r.qty_rolls != null ? `${r.qty_rolls} roll` : "", r.qty_text]
                .filter(Boolean).join(" · ")}
            </p>
            {(r.ditolak || []).map((x) => (   // G3-C — ditolak sesudah surat jalannya terbit, truknya belum tercatat jalan
              <p key={x.roll_no} className="mt-1 flex flex-wrap items-center gap-1 text-fs-12 text-kn-text" data-testid={`${testId}-ditolak-${x.roll_no}`}>
                {x.roll_no} <StatusBadge tone="danger" label={x.label} /></p>))}
            {r.logistics_id ? (
              <button type="button" className="link-button" data-testid={`${testId}-lg-${r.id}`}
                title="Buka di Logistik (foto muat/POD, posisi)" onClick={() => openLogistics({ deliveryId: r.logistics_id })}>
                <StatusBadge tone={STAGE_TONE[r.stage] || "info"} icon="truck">
                  {r.logistics_number} · {r.stage_label}
                </StatusBadge>
              </button>
            ) : (
              <StatusBadge tone="neutral" icon="truck" testId={`${testId}-lg-none-${r.id}`}>Belum diangkut logistik</StatusBadge>
            )}
          </div>
          <DocumentActionsBar docType="shipment" sourceId={r.id} entityId={r.entity_id} number={r.shipment_no}
            label="Surat Jalan" esignable currentUser={currentUser} compact autoCheckSignature={false} />
        </div>
      ))}
      {shown.length > 0 && (
        <p className="flex items-center gap-1 text-fs-12 text-kn-text-2">
          <Truck size={12} aria-hidden="true" /> Satu Surat Jalan per muatan; daftar roll ada di lampiran tiap Surat Jalan.
        </p>
      )}
    </div>
  );
}
