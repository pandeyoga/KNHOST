/**
 * Isi pratinjau permintaan desain (Meja MD): pelanggan/pemohon, jenis, tenggat, desainer, jumlah revisi, status.
 * Data dari `GET /design-requests/{id}` (sudah termuat). Label status dari server (`status_label`), cadangan `docStatusLabel`.
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { actorLabel } from "../../../../utils/actorLabel";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate } from "../../../../utils/formatters";
import { DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts } from "../previewParts";

export default function DesignRequestPreview({ doc }) {
  const { entities } = useEntityScope();
  const lewat = doc.is_overdue && doc.due_date ? " · lewat tenggat" : "";
  return (
    <div className="grid gap-3" data-testid="doc-preview-design-request">
      <PreviewFacts items={[
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} label={doc.status_label || undefined} testId="doc-preview-status" /> : "" },
        { key: "customer", label: "Pelanggan", content: doc.customer_name },
        { key: "requester", label: "Pemohon", content: doc.requested_by ? actorLabel(doc.requested_by) : "" },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "target", label: "Jenis", content: doc.target_label },
        { key: "source", label: "Sumber", content: doc.source_label },
        { key: "order", label: "Pesanan", content: doc.so_number },
        { key: "due", label: "Tenggat", content: doc.due_date ? `${formatDate(doc.due_date)}${lewat}` : "" },
        { key: "designer", label: "Desainer", content: doc.assigned_name || "Belum ditugaskan" },
        { key: "revisions", label: "Jumlah revisi", content: String(Number(doc.revision_count) || 0) },
        { key: "brief", label: "Brief", content: doc.brief },
        { key: "reject", label: "Alasan revisi", content: doc.reject_reason },
      ]} />
    </div>
  );
}
