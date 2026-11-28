/**
 * Isi pratinjau persetujuan harga khusus: pelanggan, barang, harga normal → diminta, selisih, peminta, alasan, keputusan.
 * Data dari `GET /price-approvals/{id}` (sudah dihias `decorate`: `discount_percent`, `savings_per_unit`, `status_label`,
 * `source_label`). Respons hanya membawa `so_id` untuk pesanan terikat (tanpa nomor SO) → tombol "Lihat pesanan" menumpuk
 * pratinjau pesanan bila pengguna boleh membacanya; selain itu teks biasa. Hanya-baca: keputusan ada di layar Persetujuan.
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatCurrency, formatDate, formatPct, formatQty } from "../../../../utils/formatters";
import { CustomerCardLink, DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts, PreviewTotals } from "../previewParts";

const LINGKUP = { order: "Satu pesanan", standing: "Harga langganan" };

export default function PriceApprovalPreview({ doc, push, canPush, currentUser }) {
  const { entities } = useEntityScope() || {};
  const perms = currentUser?.permissions;
  const satuan = doc.unit ? `/${doc.unit}` : "";
  const bisaBuka = !!doc.so_id && canPush("sales_order");
  const selisih = Number(doc.savings_per_unit) || 0;
  return (
    <div className="grid gap-3" data-testid="doc-preview-price-approval">
      <PreviewFacts items={[
        { key: "customer", label: "Pelanggan", content: doc.customer_name
          ? <CustomerCardLink id={doc.customer_id} name={doc.customer_name} perms={perms} testId="doc-preview-customer" /> : "" },
        { key: "product", label: "Barang", content: [doc.product_name, doc.sku].filter(Boolean).join(" · ") },
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} label={doc.status_label} testId="doc-preview-status" /> : "" },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "scope", label: "Lingkup", content: doc.scope ? LINGKUP[doc.scope] || doc.scope : "" },
        { key: "order", label: "Pesanan", content: !doc.so_id ? "" : bisaBuka ? (
          <button type="button" className="link-button text-left" data-testid="doc-preview-price-order" title="Lihat ringkasan pesanan"
            onClick={() => push({ docType: "sales_order", docId: doc.so_id, ...(doc.entity_id ? { entityId: doc.entity_id } : {}) })}>
            Lihat pesanan
          </button>) : "Terikat satu pesanan" },
        { key: "min", label: "Jumlah minimum", content: Number(doc.min_quantity) > 0 ? `${formatQty(doc.min_quantity)} ${doc.unit || ""}`.trim() : "" },
        { key: "until", label: "Berlaku sampai", content: doc.valid_until ? formatDate(doc.valid_until) : "" },
        { key: "source", label: "Asal", content: doc.source_label },
        { key: "by", label: "Peminta", content: doc.requested_by_name },
        { key: "reason", label: "Alasan", content: doc.reason },
        { key: "decider", label: "Diputuskan oleh", content: doc.approved_by_name },
        { key: "notes", label: "Catatan keputusan", content: doc.decision_notes },
      ]} />
      <PreviewTotals rows={[
        { label: `Harga normal${satuan}`, value: doc.normal_price != null ? formatCurrency(doc.normal_price) : "" },
        { label: `Harga diminta${satuan}`, value: doc.requested_price != null ? formatCurrency(doc.requested_price) : "", strong: true },
        { label: "Selisih", value: selisih ? `${formatCurrency(selisih)}${satuan} · ${formatPct(doc.discount_percent, 1, { trim: true })}` : "" },
      ]} />
    </div>
  );
}
