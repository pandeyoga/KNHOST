/**
 * Isi pratinjau pesanan sample (SOS-): fakta ringkas + rincian bersama `SampleOrderDetailBody` TANPA aksi.
 * Data dari `GET /sample-orders/{id}` (izin `sample_order.view`) — bentuk satu item yang sama dengan daftar Pesanan Sample.
 * Aksi (setujui bayar, teruskan ke gudang, batalkan) hanya di meja/layar asal; pratinjau murni baca.
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate, formatDateTime } from "../../../../utils/formatters";
import { docStatusLabel } from "../../../../utils/docStatus";
import { SAMPLE_STATUS_LABEL } from "../../../../utils/sampleOrder";
import { CustomerCardLink, DocPill } from "../../../finance/cards/partyCards";
import SampleOrderDetailBody from "../../../samples/SampleOrderDetailBody";
import { PreviewFacts } from "../previewParts";

export default function SampleOrderPreview({ doc, currentUser }) {
  const { entities } = useEntityScope();
  const perms = currentUser?.permissions;
  const ambil = doc.fulfillment_method === "ambil";
  return (
    <div className="grid gap-3" data-testid="doc-preview-sample-order">
      <PreviewFacts items={[
        { key: "customer", label: "Pelanggan", content: doc.customer_name
          ? <CustomerCardLink id={doc.customer_id} name={doc.customer_name} perms={perms} testId="doc-preview-customer" /> : "" },
        { key: "status", label: "Status", content: doc.status
          ? <DocPill status={doc.status} label={SAMPLE_STATUS_LABEL[doc.status] || docStatusLabel(doc.status)} testId="doc-preview-status" /> : "" },
        { key: "billing", label: "Skema", content: doc.sample_billing === "free" ? "Gratis" : doc.sample_billing === "paid" ? "Berbayar" : "" },
        { key: "sales", label: "Sales", content: doc.sales_name },
        { key: "fulfil", label: ambil ? "Diambil" : "Dikirim ke",
          content: ambil ? (doc.pickup_date ? formatDate(doc.pickup_date) : "Di gudang") : (doc.shipping_city || doc.customer_city || "") },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "date", label: "Dibuat", content: doc.created_at ? formatDateTime(doc.created_at) : "" },
      ]} />
      <SampleOrderDetailBody order={doc} perms={perms} />
    </div>
  );
}
