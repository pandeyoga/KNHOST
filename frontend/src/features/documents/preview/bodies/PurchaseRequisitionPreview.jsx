/**
 * Isi pratinjau PR (Meja MD): pemohon, gudang, baris barang (jumlah, satuan, perkiraan harga), status persetujuan,
 * PO hasil konversi. Data dari `GET /purchase-requisitions/{id}` (sudah termuat).
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import QtyDual from "../../../../components/QtyDual";
import { actorLabel } from "../../../../utils/actorLabel";
import { docStatusLabel } from "../../../../utils/docStatus";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatCurrency, formatDate } from "../../../../utils/formatters";
import { DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts, PreviewLines, PreviewTotals } from "../previewParts";

const kolom = [
  { key: "product", label: "Barang", render: (it) => (
    <div>
      <span className="font-semibold">{it.product_name || it.description}</span>
      {(it.sku || it.note) && <span className="block text-fs-12 text-kn-text-2">{[it.sku, it.note].filter(Boolean).join(" · ")}</span>}
    </div>) },
  { key: "quantity", label: "Jumlah", align: "right", render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} /> },
  { key: "price", label: "Perkiraan harga", align: "right", render: (it) => (it.est_price != null ? formatCurrency(it.est_price) : "") },
  { key: "subtotal", label: "Subtotal", align: "right", render: (it) => (it.subtotal != null ? <span className="font-semibold">{formatCurrency(it.subtotal)}</span> : "") },
];

/** Persetujuan: tidak diwajibkan → keterangan; selain itu label status persetujuan (+ siapa/kapan bila sudah diputus). */
function persetujuan(doc) {
  if (doc.approval_required === false && doc.approval_status !== "approved") return "Tidak perlu persetujuan";
  const label = docStatusLabel(doc.approval_status);
  const oleh = doc.approved_by || doc.rejected_by;
  const kapan = doc.approved_at || doc.rejected_at;
  return [label, oleh ? actorLabel(oleh) : "", kapan ? formatDate(kapan) : ""].filter(Boolean).join(" · ");
}

export default function PurchaseRequisitionPreview({ doc }) {
  const { entities } = useEntityScope();
  const items = Array.isArray(doc.items) ? doc.items : [];
  const lainnya = Array.isArray(doc.po_ids) && doc.po_ids.length > 1 ? ` (+${doc.po_ids.length - 1} PO lain)` : "";
  return (
    <div className="grid gap-3" data-testid="doc-preview-purchase-requisition">
      <PreviewFacts items={[
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} testId="doc-preview-status" /> : "" },
        { key: "approval", label: "Persetujuan", content: doc.approval_status || doc.approval_required === false ? persetujuan(doc) : "" },
        { key: "requester", label: "Pemohon", content: doc.created_by ? actorLabel(doc.created_by) : "" },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "warehouse", label: "Gudang", content: doc.warehouse_name },
        { key: "needed", label: "Dibutuhkan sebelum", content: doc.needed_by_date ? formatDate(doc.needed_by_date) : "" },
        { key: "supplier", label: "Pemasok pilihan", content: doc.preferred_supplier_name },
        { key: "reason", label: "Alasan", content: doc.reason },
        { key: "po", label: "PO hasil konversi", content: doc.po_number ? `${doc.po_number}${lainnya}` : "" },
        { key: "reject", label: "Alasan penolakan", content: doc.reject_reason },
      ]} />
      <PreviewLines columns={kolom} rows={items} empty="Belum ada barang." />
      <PreviewTotals rows={[{ label: "Perkiraan total", value: doc.total_est_amount != null ? formatCurrency(doc.total_est_amount) : "", strong: true }]} />
    </div>
  );
}
