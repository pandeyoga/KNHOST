/**
 * LotGenealogyTree (FASE C · D-10) — asal dan turunan satu lot (benang → grey → kain jadi), berurut dari lot paling hulu ke
 * paling hilir, beserta dokumen yang membentuknya.
 */
import Button from "../../../components/Button";
import LoadingLine from "../../../components/LoadingLine";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";
import { LotStatusPill } from "./LotParts";
import { shortDate } from "./lotApi";

const HUBUNGAN = (n) => (n.relation === "self" ? "Lot ini" : `${n.relation === "ancestor" ? "Asal" : "Turunan"}${Math.abs(n.depth) > 1 ? ` tingkat ${Math.abs(n.depth)}` : ""}`);

export default function LotGenealogyTree({ data, loading, onOpenLot, labelOf }) {
  if (loading) return <LoadingLine text="Memuat asal dan turunan…" testId="lot-genealogy-loading" />;
  const nodes = [...(data?.nodes || [])].sort((a, b) => a.depth - b.depth);
  if (!nodes.length) return <p data-testid="lot-genealogy-empty">Asal lot ini belum tercatat.</p>;
  return (
    <div data-testid="lot-genealogy" className="grid gap-4">
      {(data.chain || []).length > 0 && <p data-testid="lot-genealogy-chain">Urutan tahap: <b>{data.chain.map((c) => labelOf("stage", c.stage)).join(", lalu ")}</b></p>}
      <ResponsiveTable testId="lot-silsilah" rows={nodes} rowKey="id" rowTestId={(n) => `lot-node-${n.id}`} activeKey={nodes.find((n) => n.relation === "self")?.id}
        actions={(n) => (n.relation !== "self" ? <Button kecil testId={`lot-node-open-${n.id}`} onClick={() => onOpenLot?.(n.id)}>Buka</Button> : null)}
        columns={[
          { key: "relation", header: "Hubungan", mobile: "badge", render: HUBUNGAN },
          { key: "lot_number", header: "Lot", mobile: "title", render: (n) => <b className="whitespace-nowrap">{n.lot_number}</b> },
          { key: "sku", header: "Barang", mobile: "subtitle" },
          { key: "stage", header: "Tahap", render: (n) => labelOf("stage", n.stage) },
          { key: "process", header: "Proses", lebar: 180, render: (n) => ((n.process || {}).process_type ? [labelOf("process_type", n.process.process_type), n.process.partner_name].filter(Boolean).join(", ") : n.source_label || labelOf("lot_source", n.source)) },
          { key: "dye_lot", header: "Dye lot" },
          { key: "roll_count", header: "Roll", align: "right" },
          { key: "qty_remaining", header: "Sisa", align: "right", mobile: "amount", render: (n) => `${formatQty(n.qty_remaining)} ${n.unit || ""}` },
          { key: "created_at", header: "Dibuat", render: (n) => shortDate(n.created_at) },
          { key: "lot_status", header: "Status", render: (n) => <LotStatusPill value={n.lot_status} label={labelOf("lot_status", n.lot_status)} /> },
        ]} />
      <section>
        <h4 className="mb-2 font-bold">Dokumen pembentuk</h4>
        <ResponsiveTable testId="lot-genealogy-documents" rows={data.documents || []} rowKey={(d, i) => `${d.lot_number}-${i}`} empty="Tidak ada dokumen tertaut." columns={[
          { key: "lot_number", header: "Lot", mobile: "title" },
          { key: "source", header: "Asal", mobile: "subtitle", render: (d) => d.source_label || d.source },
          { key: "ref_number", header: "Dokumen", render: (d) => d.ref_number || (d.ref_id ? "Tanpa nomor" : "Tanpa dokumen") },
          { key: "mitra", header: "Pemasok atau mitra", render: (d) => d.detail?.supplier_name || d.detail?.makloon_name },
        ]} />
      </section>
    </div>
  );
}
