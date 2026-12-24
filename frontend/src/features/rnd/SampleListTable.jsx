/**
 * SampleListTable — mode **Daftar** layar Sample R&D: `ResponsiveTable` (tabel di komputer, kartu di HP). Klik baris membuka
 * rincian yang sama dengan kartu papan. Testid baris `rnd-sample-row-<id>`. Uji ulang menampilkan nama kain yang diuji.
 */
import EntityBadge from "../../components/EntityBadge";
import { formatDateId } from "../../components/KNDatePicker";
import ResponsiveTable from "../../components/ResponsiveTable";
import { sampleRevisionCount } from "../../components/RevisionProgress";
import StatusBadge from "../../components/StatusBadge";
import { Samping } from "../purchasing/daftarBagian";
import { adaTerlambat } from "./SampleBoardCard";
import { nadaPil, sampleStatusMeta } from "./rndMeta";
import { sampleTypesOf, typeLabel } from "./sampleTypeMeta";

export default function SampleListTable({ rows, types, onOpen, ujiUlang = false, semuaPT = false, ...keadaan }) {
  const columns = [
    { key: "number", header: "Nomor", mobile: "title", render: (s) => <><span className="font-semibold text-kn-action">{s.number}</span>{semuaPT && <span className="ml-1.5"><EntityBadge entityId={s.entity_id} /></span>}</> },
    { key: "title", header: "Judul", mobile: "subtitle", lebar: ujiUlang ? 190 : 260 },
    ujiUlang && { key: "kain", header: "Kain yang diuji", priority: 1, lebar: 210, render: (s) => s.product_name || s.product_sku || "—" },
    { key: "types", header: "Jenis", priority: 2, render: (s) => <span data-testid={`rnd-sample-types-${s.id}`}>{sampleTypesOf(s).map((c) => typeLabel(c, types).split(" (")[0]).join(", ") || "—"}</span> },
    { key: "suppliers", header: "Pemasok", priority: 3, lebar: 190, render: (s) => (s.participants || []).map((p) => p.supplier_name).join(", ") || "Belum dikirim" },
    { key: "ronde", header: "Ronde", align: "right", priority: 5,
      render: (s) => <span data-testid={`rnd-sample-revision-${s.id}`}>{(s.rounds || []).length || "—"}{sampleRevisionCount(s) > 0 && <Samping>revisi ke-{sampleRevisionCount(s)}</Samping>}</span> },
    { key: "target", header: "Tenggat", priority: 4,
      render: (s) => <>{s.target_date ? formatDateId(s.target_date, "dd MMM yyyy") : "—"}{adaTerlambat(s) && <span className="ml-1.5 text-fs-12 font-semibold text-kn-danger-text">terlambat</span>}</> },
    { key: "status", header: "Status", mobile: "badge",
      render: (s) => { const m = sampleStatusMeta(s); return <StatusBadge status={s.status} tone={nadaPil(m.cls)} label={m.label} testId={`rnd-sample-status-${s.id}`} />; } },
  ];
  return <ResponsiveTable testId="rnd-sample" what="permintaan sample" rows={rows} rowKey="id" columns={columns} onRowClick={(s) => onOpen(s.id)} {...keadaan} />;
}
