/**
 * Isi pratinjau SPK inspeksi/QC: jenis (kamus layar asal `INS_KIND_LABEL`), dokumen asal, pemasok/pelanggan, petugas, status,
 * tanggal SPK, putusan, dan ringkasan baris (roll, jumlah, hasil). Data dari `GET /inspections/{id}` (`lines[]`, `summary`).
 * Hanya-baca: penugasan, pemeriksaan, dan putusan ada di layar Inspeksi ("Buka layar penuh").
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import QtyDual from "../../../../components/QtyDual";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate } from "../../../../utils/formatters";
import { docStatusLabel } from "../../../../utils/docStatus";
import { DocPill } from "../../../finance/cards/partyCards";
import { INS_DECISION_LABEL, INS_KIND_LABEL, INS_STATUS_LABEL } from "../../../inspections/inspectionsApi";
import { PreviewFacts, PreviewLines } from "../previewParts";

export default function InspectionPreview({ doc }) {
  const { entities } = useEntityScope() || {};
  const lines = Array.isArray(doc.lines) ? doc.lines : [];
  const s = doc.summary || {};
  const kolom = [
    { key: "roll", label: "Roll", render: (ln) => (
      <div>
        <span className="font-semibold">{ln.roll_no || ln.sku || ""}</span>
        {ln.article && <span className="block text-fs-12 text-kn-text-2">{ln.article}</span>}
      </div>) },
    { key: "qty", label: "Jumlah", align: "right", render: (ln) => <QtyDual rolls={ln.qty_rolls} measure={ln.quantity} unit={ln.unit} /> },
    { key: "grade", label: "Grade", render: (ln) => ln.grade_after || "" },
    { key: "decision", label: "Hasil", render: (ln) => (ln.decision ? INS_DECISION_LABEL[ln.decision] || ln.decision : "") },
  ];
  const ringkas = lines.length
    ? [`${s.lines ?? lines.length} baris`, s.rolls != null ? `${s.rolls} roll` : "", s.rejected ? `${s.rejected} ditolak` : ""].filter(Boolean).join(" · ")
    : "";
  return (
    <div className="grid gap-3" data-testid="doc-preview-inspection">
      <PreviewFacts items={[
        { key: "kind", label: "Jenis SPK", content: doc.kind ? INS_KIND_LABEL[doc.kind] || docStatusLabel(doc.kind) : "" },
        { key: "status", label: "Status", content: doc.status
          ? <DocPill status={doc.status} label={INS_STATUS_LABEL[doc.status] || docStatusLabel(doc.status)} testId="doc-preview-status" /> : "" },
        { key: "ref", label: "Dokumen asal", content: doc.ref_doc_number },
        { key: "supplier", label: "Pemasok", content: doc.supplier_name },
        { key: "customer", label: "Pelanggan", content: doc.customer_name },
        { key: "officer", label: "Petugas", content: doc.assigned_name },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "date", label: "Tanggal SPK", content: doc.spk_date ? formatDate(doc.spk_date) : "" },
        { key: "decision", label: "Putusan", content: doc.decision ? doc.decision_label || INS_DECISION_LABEL[doc.decision] || "" : "" },
        { key: "sum", label: "Ringkasan", strong: true, content: ringkas },
        { key: "remark", label: "Catatan", content: doc.remark },
      ]} />
      <PreviewLines columns={kolom} rows={lines} />
    </div>
  );
}
