/**
 * Isi pratinjau satu pengiriman Logistik: ke mana, siapa penerimanya, diangkut apa, dan barangnya per Surat Jalan. Data dari
 * `GET /logistics/deliveries/{id}` beserta manifestnya (izin `logistics.view`), yang sama dengan rincian pengiriman di layar Logistik.
 */
import QtyDual from "../../../../components/QtyDual";
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate, formatDateTime } from "../../../../utils/formatters";
import { formatPhone } from "../../../../utils/text";
import { BarangKode, NomorPesanan, Pita, PreviewFacts, PreviewLines } from "../previewParts";

export default function LogisticsDeliveryPreview({ doc, push, canPush }) {
  const { entities } = useEntityScope();
  const pesanan = Array.isArray(doc.orders) ? doc.orders : [];
  const barang = (doc.manifest?.orders || []).flatMap((o) => (o.shipments || []).flatMap((s) => (s.products || []).map((b) => ({ ...b, id: `${s.shipment_id}:${b.product_id}`, sj: s.shipment_no }))));
  const terima = doc.pod || {};
  const ambil = doc.mode === "self_pickup";
  const angkut = ambil ? "Diambil pelanggan" : [doc.courier_name, doc.service_level, doc.vehicle_plate, doc.driver_name, doc.tracking_no && `resi ${doc.tracking_no}`].filter(Boolean).join(", ") || doc.mode_label;
  return (
    <div className="grid gap-3" data-testid="doc-preview-delivery">
      {doc.fail_reason && <Pita nada="danger">Gagal: {doc.fail_reason}</Pita>}
      <PreviewFacts items={[
        { key: "customer", label: "Pelanggan", content: [...new Set(pesanan.map((o) => o.customer_name))].join(", ") || doc.customer_name, strong: true },
        { key: "order", label: "Pesanan", content: pesanan.length > 0 && <span className="grid">{pesanan.map((o) => <NomorPesanan key={o.order_id} doc={{ ...o, entity_id: doc.entity_id }} push={push} canPush={canPush} />)}</span> },
        { key: "address", label: ambil ? "Penyerahan" : "Kirim ke", content: ambil ? "Diambil sendiri di gudang" : doc.destination || "Alamat belum diisi" },
        { key: "receiver", label: "Penerima", content: [terima.receiver_name || doc.receiver_name_hint, formatPhone(doc.receiver_phone)].filter(Boolean).join(", ") },
        { key: "carrier", label: "Diangkut", content: angkut },
        { key: "eta", label: "Perkiraan tiba", content: doc.eta ? formatDate(doc.eta) : "" },
        { key: "received", label: "Diterima", content: terima.received_at ? formatDateTime(terima.received_at) : "" },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "notes", label: "Catatan", content: doc.notes },
      ]} />
      <PreviewLines rows={barang} empty="Belum ada barang di pengiriman ini." columns={[
        { key: "product", label: "Barang", render: (b) => <BarangKode b={b} /> },
        { key: "sj", label: "Surat jalan", render: (b) => b.sj },
        { key: "qty", label: "Jumlah", align: "right", render: (b) => <QtyDual rolls={b.rolls} measure={b.qty} unit={b.unit} /> },
      ]} />
    </div>
  );
}
