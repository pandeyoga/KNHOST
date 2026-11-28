/**
 * Isi pratinjau transfer gudang: gudang asal → tujuan, PT asal → tujuan (transfer antar-PT ditandai), status, pemohon, catatan
 * dan tabel barang. Data dari `GET /transfers/{id}` (`code`, `transfer_kind`, `source_/dest_warehouse_name`,
 * `source_/dest_entity_id`, `items[].qty/unit/qty_rolls`). Hanya-baca: Setujui / Tolak / Kirim / Terima di Operasi Gudang › Transfer.
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import QtyDual from "../../../../components/QtyDual";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate } from "../../../../utils/formatters";
import { DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts, PreviewLines } from "../previewParts";

const panah = (a, b) => (a || b ? `${a || "—"} → ${b || "—"}` : "");

export default function WarehouseTransferPreview({ doc }) {
  const { entities } = useEntityScope() || {};
  const items = Array.isArray(doc.items) ? doc.items : [];
  const antarPt = doc.transfer_kind === "inter_entity";
  const kolom = [
    { key: "product", label: "Barang", render: (it) => (
      <div>
        <span className="font-semibold">{it.product_name}</span>
        {it.sku && <span className="block text-fs-12 text-kn-text-2">{it.sku}</span>}
      </div>) },
    { key: "qty", label: "Jumlah", align: "right", render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.qty} unit={it.unit} /> },
  ];
  return (
    <div className="grid gap-3" data-testid="doc-preview-warehouse-transfer">
      <PreviewFacts items={[
        { key: "kind", label: "Jenis", content: antarPt ? "Antar-PT" : "" },
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} testId="doc-preview-status" /> : "" },
        { key: "warehouse", label: "Gudang", content: panah(doc.source_warehouse_name, doc.dest_warehouse_name) },
        { key: "entity", label: "PT", content: antarPt
          ? panah(entityShortById(entities, doc.source_entity_id, ""), entityShortById(entities, doc.dest_entity_id, ""))
          : (doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "") },
        { key: "by", label: "Pemohon", content: doc.requested_by },
        { key: "date", label: "Dibuat", content: doc.created_at ? formatDate(doc.created_at) : "" },
        { key: "order", label: "Pesanan terkait", content: doc.sales_order_number },
        { key: "notes", label: "Catatan", content: doc.notes },
        { key: "reject", label: "Alasan ditolak", content: doc.rejected_reason },
      ]} />
      <PreviewLines columns={kolom} rows={items} />
    </div>
  );
}
