/**
 * Isi pratinjau retur pembelian: pemasok, PO asal, gudang, status, alasan, tabel barang (jumlah, harga, subtotal)
 * dan total (+PPN). Data dari `GET /purchase-returns/{id}` (`items[].quantity/unit/price/subtotal/qty_rolls`, `total_amount`,
 * `ppn_amount`, `grand_total`). PO asal hanya membawa `po_number` (tanpa id PO di respons) → teks biasa. Hanya-baca:
 * Setujui / Tolak ada di layar Retur Pembelian ("Buka layar penuh").
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import QtyDual from "../../../../components/QtyDual";
import { entityShortById } from "../../../../utils/entityLabel";
import { nilaiBaris, nilaiRetur } from "../../../purchasing/hargaRetur";
import { formatCurrency, formatDate } from "../../../../utils/formatters";
import { DocPill, SupplierCardLink } from "../../../finance/cards/partyCards";
import { shipFacts } from "../../../purchasing/shipToSupplier";
import { PreviewFacts, PreviewLines, PreviewTotals } from "../previewParts";

export default function PurchaseReturnPreview({ doc, currentUser }) {
  const { entities, lingkupGudang } = useEntityScope() || {};
  const perms = currentUser?.permissions;
  const items = Array.isArray(doc.items) ? doc.items : [];
  const kolom = [
    { key: "product", label: "Barang", render: (it) => (
      <div>
        <span className="font-semibold">{it.product_name}</span>
        {it.sku && <span className="block text-fs-12 text-kn-text-2">{it.sku}</span>}
      </div>) },
    { key: "quantity", label: "Jumlah", align: "right", render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} /> },
    { key: "price", label: "Harga", align: "right", render: (it) => <span className="tabular-nums">{nilaiBaris(doc, it, "price", lingkupGudang)}</span> },
    { key: "subtotal", label: "Subtotal", align: "right", render: (it) => <span className="tabular-nums">{it.subtotal == null && doc.harga_belum ? "" : formatCurrency(it.subtotal)}</span> },
    { key: "reason", label: "Alasan", render: (it) => it.reason || "" },
  ];
  return (
    <div className="grid gap-3" data-testid="doc-preview-purchase-return">
      <PreviewFacts items={[
        { key: "supplier", label: "Pemasok", content: doc.supplier_name
          ? <SupplierCardLink id={doc.supplier_id} name={doc.supplier_name} perms={perms} testId="doc-preview-supplier" /> : "" },
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} testId="doc-preview-status" /> : "" },
        { key: "po", label: "PO asal", content: doc.po_number },
        { key: "warehouse", label: "Gudang", content: doc.warehouse_name },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "date", label: "Dibuat", content: doc.created_at ? formatDate(doc.created_at) : "" },
        { key: "by", label: "Oleh", content: doc.created_by },
        { key: "debit", label: "Nota debit", content: doc.debit_note_number },
        { key: "reason", label: "Alasan", content: doc.reason },
        { key: "notes", label: "Catatan", content: doc.notes },
        ...shipFacts(doc).map((f) => ({ key: f.key, label: f.label, content: f.value })),
        { key: "reject", label: "Alasan ditolak", content: doc.reject_reason },
      ]} />
      <PreviewLines columns={kolom} rows={items} />
      <PreviewTotals rows={[
        { label: "Subtotal", value: doc.total_amount != null ? formatCurrency(doc.total_amount) : "" },
        { label: "PPN", value: Number(doc.ppn_amount) > 0 ? formatCurrency(doc.ppn_amount) : "" },
        { label: "Total", value: doc.harga_belum || doc.grand_total != null ? nilaiRetur(doc, lingkupGudang, doc.grand_total) : "", strong: true },
        { label: "Belum ditagih, tidak ikut nota debit", value: doc.nilai_belum_ditagih > 0 ? formatCurrency(doc.nilai_belum_ditagih) : "" },
      ]} />
    </div>
  );
}
