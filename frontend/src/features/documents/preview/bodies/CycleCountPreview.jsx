/**
 * Isi pratinjau opname stok (sesi `GET /cycle-count/sessions/{id}`): gudang, nama sesi, status, pencacah, lalu tabel baris
 * dengan baris BERSELISIH lebih dulu (sistem `expected_qty` vs hitung `actual_qty` vs selisih). Baris belum dihitung
 * (`actual_qty` kosong) tampil "—" tanpa selisih dan tidak dihitung berselisih. Hanya-baca: Setujui / Tolak di Operasi Gudang › Opname.
 */
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate, formatDecimal } from "../../../../utils/formatters";
import { DocPill } from "../../../finance/cards/partyCards";
import { PreviewFacts, PreviewLines } from "../previewParts";
import OpnamePerPt from "../../../inventory/OpnamePerPt";   // G3-A

const BATAS = 0.001;
const sudahDihitung = (it) => it.actual_qty !== null && it.actual_qty !== undefined && it.actual_qty !== "";
const selisihBaris = (it) => (sudahDihitung(it) ? Number(it.actual_qty) - Number(it.expected_qty || 0) : null);
const berselisih = (it) => { const s = selisihBaris(it); return s !== null && Math.abs(s) > BATAS; };

/** Urutan: berselisih (terbesar dulu) → belum dihitung → sama. Urutan asal dipertahankan di dalam kelompok. */
const peringkat = (it) => (berselisih(it) ? 0 : sudahDihitung(it) ? 2 : 1);

export default function CycleCountPreview({ doc }) {
  const { entities } = useEntityScope() || {};
  const items = Array.isArray(doc.items) ? doc.items : [];
  const urut = items
    .map((it, i) => ({ it, i }))
    .sort((a, b) => peringkat(a.it) - peringkat(b.it)
      || (peringkat(a.it) === 0 ? Math.abs(selisihBaris(b.it)) - Math.abs(selisihBaris(a.it)) : 0) || a.i - b.i)
    .map((x) => x.it);
  // G3-A — sesi satu gudang bisa berisi barang beberapa PT: sebut semuanya, bukan hanya PT pencatat sesinya.
  const perPt = Array.isArray(doc.per_pt) ? doc.per_pt : [];
  const pt = perPt.length > 1 ? perPt.map((p) => entityShortById(entities, p.entity_id, "")).filter(Boolean).join(", ")
    : (doc.entity_id ? entityShortById(entities, doc.entity_id, "") : "");
  const jumlahSelisih = items.filter(berselisih).length;
  const kolom = [
    { key: "product", label: "Barang", render: (it) => (
      <div>
        <span className="font-semibold">{it.product_name}</span>
        {it.sku && <span className="block text-fs-12 text-kn-text-2">{it.sku}</span>}
      </div>) },
    { key: "bin", label: "Lokasi", render: (it) => it.bin_code || "" },
    { key: "expected", label: "Sistem", align: "right", render: (it) => <span className="tabular-nums">{formatDecimal(it.expected_qty)}</span> },
    { key: "actual", label: "Hitung", align: "right", render: (it) => <span className="tabular-nums">{sudahDihitung(it) ? formatDecimal(it.actual_qty) : "—"}</span> },
    { key: "diff", label: "Selisih", align: "right", render: (it) => {
      const s = selisihBaris(it);
      return <span className={`tabular-nums ${berselisih(it) ? "font-semibold" : ""}`}>{s === null ? "" : formatDecimal(s)}</span>;
    } },
  ];
  return (
    <div className="grid gap-3" data-testid="doc-preview-cycle-count">
      <PreviewFacts items={[
        { key: "warehouse", label: "Gudang", content: [doc.warehouse_name, doc.warehouse_city].filter(Boolean).join(" · ") },
        { key: "name", label: "Sesi", content: doc.name },
        { key: "status", label: "Status", content: doc.status ? <DocPill status={doc.status} testId="doc-preview-status" /> : "" },
        { key: "entity", label: "PT", content: pt },
        { key: "by", label: "Pencacah", content: doc.created_by },
        { key: "submitted", label: "Diajukan oleh", content: doc.submitted_by },
        { key: "date", label: "Dibuat", content: doc.created_at ? formatDate(doc.created_at) : "" },
        { key: "notes", label: "Catatan", content: doc.notes },
        { key: "diffs", label: "Selisih", strong: true, content: items.length ? `${jumlahSelisih} baris berselisih dari ${items.length}` : "" },
      ]} />
      <OpnamePerPt rows={perPt} ditutup={doc.tindak_lanjut?.ditutup} testId="doc-preview-per-pt" />
      <PreviewLines columns={kolom} rows={urut} empty="Belum ada barang yang dihitung." />
    </div>
  );
}
