/** Fase 4 OD — pengiriman otomatis: SO OD → tugas Surat Jalan lahir saat barang PO diterima → SJ → OD Dikirim/Selesai. */
import { useState } from "react";
import { Truck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import EmptyState from "../../components/EmptyState";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import { docStatus, PartialShipping } from "./SpecialOrderShared";

const TASK_LABEL = { created: "Menunggu diambil", scheduled: "Terjadwal", picking: "Sedang diambil", packing: "Sedang dikemas", staging: "Siap dimuat", partially_shipped: "Terkirim sebagian", dispatched: "Surat jalan terbit", escalated: "Eskalasi", cancelled: "Batal" };

export default function SpecialOrderShippingPanel({ order, currentUser, onUpdated }) {
  const ch = order.chain || {};
  const tasks = ch.outbound_tasks || [];
  const ships = ch.shipments || [];
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const show = ["in_production", "ready", "shipped", "done"].includes(order.status) && !!(order.linked_po_id || order.linked_mko_id);
  if (!show) return null;
  const canPrepare = can(currentUser?.permissions, "order", "update") && order.status === "ready" && tasks.length === 0;
  const prepare = async () => {
    setBusy(true); setErr("");
    try { const r = await axios.post(`${API}/special-orders/${order.id}/prepare-shipment`); onUpdated?.(r.data.special_order); }
    catch (e) { setErr(apiErrorText(e, "Pengiriman gagal disiapkan.")); } finally { setBusy(false); }
  };
  return (
    <Kotak testId="od-shipping" ikon={Truck} judul="Pengiriman ke pelanggan" kelasIsi="space-y-2 text-fs-13"
      kanan={canPrepare && <Button kecil sibuk={busy} onClick={prepare} testId="od-prepare-shipment-button">Siapkan pengiriman</Button>}>
      <PartialShipping order={order} />
      <ErrorNotice message={order.shipping_error} testId="od-shipping-error" />
      <ErrorNotice message={err} testId="od-prepare-error" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div data-testid="od-outbound-tasks">
          <p className="field-label">Tugas gudang</p>
          {tasks.length === 0 ? <EmptyState compact title={order.status === "ready" ? "Belum ada. Tekan Siapkan pengiriman." : "Dibuat otomatis saat barangnya diterima gudang."} />
            : tasks.map((t) => <p key={t.id} data-testid={`od-task-${t.id}`}>
              {/* 23 Okt — OD multi-item: sebut item & satuan (dulu "100 (0 terkirim)" tanpa nama barang) */}
              {[t.product_sku || t.sku, t.warehouse_name || "Gudang", `${formatQty(t.shipped_qty || 0)} dari ${formatQty(t.quantity)}${t.unit ? ` ${t.unit}` : ""} terkirim`, TASK_LABEL[t.status] || docStatus(t.status)].filter(Boolean).join(", ")}</p>)}
        </div>
        <div data-testid="od-shipments">
          <p className="field-label">Surat jalan</p>
          {ships.length === 0 ? <EmptyState compact title="Belum ada kiriman." />
            : ships.map((s) => <p key={s.id} data-testid={`od-shipment-${s.id}`}><b>{s.shipment_no}</b>, {docStatus(s.status)}{s.logistics_status ? `, pengiriman ${docStatus(s.logistics_status).toLowerCase()}` : ""}</p>)}
        </div>
      </div>
    </Kotak>
  );
}
