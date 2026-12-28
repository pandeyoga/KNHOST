/**
 * Isi pratinjau satu Surat Jalan (muatan): untuk siapa, ke mana, kapan, dari gudang mana, dan barangnya beserta jumlah roll. Data dari
 * `GET /shipments/loads?shipment_id=` (izin `wms.view`), rakitan yang sama dengan daftar Surat Jalan di pesanan dan Logistik. Tanpa harga.
 */
import QtyDual from "../../../../components/QtyDual";
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate, formatDateTime } from "../../../../utils/formatters";
import { BarangKode, NomorPesanan, Pita, PreviewFacts, PreviewLines } from "../previewParts";

export default function ShipmentLoadPreview({ doc, push, canPush }) {
  const { entities } = useEntityScope();
  const ambil = doc.fulfillment_method === "ambil";
  const ditolak = Array.isArray(doc.ditolak) ? doc.ditolak : [];
  return (
    <div className="grid gap-3" data-testid="doc-preview-shipment">
      {ditolak.length > 0 && <Pita nada="danger">{ditolak.map((r) => `${r.roll_no}: ${r.label}`).join(". ")}</Pita>}
      <PreviewFacts items={[
        { key: "customer", label: "Pelanggan", content: doc.customer_name, strong: true },
        { key: "order", label: "Pesanan", content: doc.order_number && <NomorPesanan doc={doc} push={push} canPush={canPush} /> },
        { key: "address", label: ambil ? "Penyerahan" : "Kirim ke", content: ambil ? "Diambil sendiri di gudang" : doc.shipping_address || "Alamat belum diisi" },
        { key: "date", label: ambil ? "Tanggal ambil" : "Tanggal kirim", content: formatDate(ambil ? doc.pickup_date : doc.delivery_date) || "Belum ditentukan" },
        { key: "warehouse", label: "Dari gudang", content: doc.warehouse_name },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "at", label: "Berangkat", content: doc.created_at ? formatDateTime(doc.created_at) : "" },
        { key: "seq", label: "Kiriman", content: doc.seq > 1 || doc.is_partial ? `Pengiriman ke-${doc.seq}${doc.is_partial ? ", sebagian" : ""}` : "" },
        { key: "carrier", label: "Diangkut", content: doc.logistics ? [doc.logistics.number, doc.logistics.carrier].filter(Boolean).join(", ") : "" },
      ]} />
      <PreviewLines rows={doc.products || []} empty="Barangnya tidak tercatat di Surat Jalan ini." columns={[
        { key: "product", label: "Barang", render: (b) => <BarangKode b={b} /> },
        { key: "qty", label: "Jumlah", align: "right", render: (b) => <QtyDual rolls={b.rolls} measure={b.qty} unit={b.unit} /> },
      ]} />
    </div>
  );
}
