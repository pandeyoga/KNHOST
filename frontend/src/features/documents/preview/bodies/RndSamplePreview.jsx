/**
 * Isi pratinjau sample R&D (Meja MD): produk/kode sample, putaran + hasilnya (terakhir di fakta), biaya total, status.
 * Data dari `GET /rnd/samples/{id}` (sudah termuat; `spec` ikut bila ada).
 * "Menunggu SKU" = pemenang sudah diputus tetapi SKU gagal lahir dan spesifikasinya masih draf/review (kriteria sama dengan
 * antrean meja di `work_desk_service`: status `decided` + `decision.master_error` + spesifikasi `draft|review`).
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatCurrency, formatDate } from "../../../../utils/formatters";
import { docStatusLabel } from "../../../../utils/docStatus";
import { DocPill } from "../../../finance/cards/partyCards";
import { ROUND_RESULT_META, SAMPLE_STATUS_META, SAMPLE_TYPE_LABEL, sampleStatusMeta } from "../../../rnd/rndMeta";
import { PreviewFacts, PreviewLines, PreviewTotals } from "../previewParts";

const SPEC_BELUM_LENGKAP = ["draft", "review"];

/** Status tampil: `sku_pending` bila sudah diputus tetapi SKU belum lahir. */
const sampleStatusOf = (doc) => (
  doc.status === "decided" && doc.decision?.master_error && SPEC_BELUM_LENGKAP.includes(doc.spec?.status) ? "sku_pending" : doc.status
);

/**
 * Label status = nama di layar R&D lebih dulu (`sampleStatusMeta`: "Ada yang ACC", "Pemenang dipilih", "Lulus uji ulang"),
 * peta bersama `docStatus` hanya cadangan (`sku_pending` "Menunggu SKU", status tak dikenal) — satu keadaan, satu nama.
 */
const statusLabelOf = (doc, status) => (
  status !== "sku_pending" && SAMPLE_STATUS_META[status] ? sampleStatusMeta(doc).label : docStatusLabel(status)
);

const hasil = (r) => (ROUND_RESULT_META[r?.result || ""] || ROUND_RESULT_META[""]).label;
const jenis = (code) => SAMPLE_TYPE_LABEL[code] || (code ? code.charAt(0).toUpperCase() + code.slice(1) : "");

const kolom = [
  { key: "round_no", label: "Putaran", render: (r) => `Ronde ${r.round_no}` },
  { key: "type", label: "Jenis", render: (r) => jenis(r.type_code) },
  { key: "supplier", label: "Pelaksana", render: (r) => r.supplier_name || r.makloon_name || "" },
  { key: "result", label: "Hasil", render: (r) => hasil(r) },
  { key: "cost", label: "Biaya", align: "right", render: (r) => (Number(r.cost) > 0 ? formatCurrency(r.cost) : "") },
];

export default function RndSamplePreview({ doc }) {
  const { entities } = useEntityScope();
  const rounds = (Array.isArray(doc.rounds) ? doc.rounds : []).slice().sort((a, b) => (Number(a.round_no) || 0) - (Number(b.round_no) || 0));
  const last = rounds[rounds.length - 1];
  const status = sampleStatusOf(doc);
  const produk = [doc.product_sku, doc.product_name].filter(Boolean).join(" · ");
  const jenisSample = (Array.isArray(doc.sample_types) ? doc.sample_types : []).map(jenis).join(", ");
  return (
    <div className="grid gap-3" data-testid="doc-preview-md-sample">
      <PreviewFacts items={[
        { key: "status", label: "Status", content: status ? <DocPill status={status} label={statusLabelOf(doc, status)} testId="doc-preview-status" /> : "" },
        { key: "title", label: "Judul", content: doc.title },
        { key: "product", label: "Produk", content: produk },
        { key: "spec", label: "Spesifikasi", content: doc.spec_number },
        { key: "types", label: "Jenis sample", content: jenisSample },
        { key: "entity", label: "PT", content: doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "" },
        { key: "target", label: "Target selesai", content: doc.target_date ? formatDate(doc.target_date) : "" },
        { key: "last", label: "Putaran terakhir", content: last ? `Ronde ${last.round_no} · ${hasil(last)}` : "Belum ada putaran" },
        { key: "decision", label: "Catatan SKU", content: status === "sku_pending" ? doc.decision?.master_error : "" },
      ]} />
      <PreviewLines columns={kolom} rows={rounds} empty="Belum ada putaran." />
      <PreviewTotals rows={[{ label: "Biaya total", value: doc.cost_total != null ? formatCurrency(doc.cost_total) : "", strong: true }]} />
    </div>
  );
}
