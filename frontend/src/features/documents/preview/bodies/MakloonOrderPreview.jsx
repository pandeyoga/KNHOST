/**
 * Isi pratinjau SPK makloon (Meja MD): mitra & tahap rute (urut `seq`) dengan status, bahan dikirim/diterima per tahap,
 * biaya jasa rencana, faktur mitra tertaut. Data dari `GET /makloon-orders/{id}` (sudah termuat; `service_bills` ikut).
 * Mitra = `makloon_name` per tahap (kepala SPK tidak punya satu mitra).
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { docStatusLabel } from "../../../../utils/docStatus";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatCurrency, formatDate, formatQty } from "../../../../utils/formatters";
import { DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts, PreviewLines, PreviewTotals } from "../previewParts";

// Arti status tahap SPK (bukan status dokumen): label khusus layar ini, didahulukan sebelum peta bersama.
const STATUS_TAHAP = { pending: "Belum dikirim", issued: "Di mitra", received: "Diterima" };

const qty = (v, unit) => `${formatQty(v)} ${unit || ""}`.trim();

const kolom = [
  { key: "seq", label: "Tahap", render: (s) => (
    <div>
      <span className="font-semibold">{`${s.seq}. ${s.stage_label || s.process_type || ""}`.trim()}</span>
      {s.makloon_name && <span className="block text-fs-12 text-kn-text-2">{s.makloon_name}</span>}
    </div>) },
  { key: "status", label: "Status", render: (s) => docStatusLabel(s.status, STATUS_TAHAP) },
  { key: "sent", label: "Bahan dikirim", render: (s) => {
    if (s.material_flow === "service_only") return "Jasa saja";
    return s.issued_at ? `${qty(s.input_qty, s.input_unit)} · ${formatDate(s.issued_at)}` : `Rencana ${qty(s.input_qty, s.input_unit)}`;
  } },
  { key: "received", label: "Diterima", render: (s) => (s.received_at
    ? `${qty(s.actual_output_qty, s.output_unit)} · ${formatDate(s.received_at)}` : "Belum diterima") },
  { key: "tariff", label: "Biaya jasa", align: "right", render: (s) => (s.tariff != null ? formatCurrency(s.tariff) : "") },
];

const kolomFaktur = [
  { key: "bill", label: "Faktur mitra", render: (b) => <span className="font-semibold">{b.bill_number}</span> },
  { key: "status", label: "Status", render: (b) => docStatusLabel(b.status) },
  { key: "total", label: "Nilai", align: "right", render: (b) => (b.grand_total != null ? formatCurrency(b.grand_total) : "") },
];

export default function MakloonOrderPreview({ doc }) {
  const { entities } = useEntityScope();
  const steps = (Array.isArray(doc.steps) ? doc.steps : []).slice().sort((a, b) => (Number(a.seq) || 0) - (Number(b.seq) || 0));
  const bills = Array.isArray(doc.service_bills) ? doc.service_bills : [];
  return (
    <div className="grid gap-3" data-testid="doc-preview-makloon-order">
      <PreviewFacts items={[
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} testId="doc-preview-status" /> : "" },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "material", label: "Bahan", content: doc.material_name ? `${doc.material_name} · ${qty(doc.material_qty, doc.material_unit)}` : "" },
        { key: "output", label: "Hasil akhir", content: doc.final_output_name },
        { key: "po", label: "PO bahan", content: doc.po_number },
        { key: "pr", label: "Asal PR", content: doc.pr_number },
        { key: "notes", label: "Catatan", content: doc.notes },
      ]} />
      <PreviewLines columns={kolom} rows={steps} empty="Belum ada tahap." />
      {bills.length > 0 && <PreviewLines columns={kolomFaktur} rows={bills} testId="doc-preview-makloon-bills" />}
      <PreviewTotals rows={[{ label: "Biaya jasa rencana", value: doc.planned_service_cost != null ? formatCurrency(doc.planned_service_cost) : "", strong: true }]} />
    </div>
  );
}
