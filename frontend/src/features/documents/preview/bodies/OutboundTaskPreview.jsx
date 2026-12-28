/**
 * Isi pratinjau satu tugas barang keluar: untuk siapa, ke mana, kapan, lalu roll yang harus diambil beserta raknya. Data dari
 * `GET /outbound/tasks/{id}/pick-list` (izin `wms.view`), yang sama dengan "Roll yang harus diambil" di layar Barang Keluar.
 */
import StatusBadge from "../../../../components/StatusBadge";
import { useEntityScope } from "../../../../context/EntityScopeContext";
import { entityShortById } from "../../../../utils/entityLabel";
import { formatDate, formatQty } from "../../../../utils/formatters";
import { BarangKode, NomorPesanan, Pita, PreviewFacts, PreviewLines } from "../previewParts";

export default function OutboundTaskPreview({ doc, push, canPush }) {
  const { entities } = useEntityScope();
  const t = doc.tugas || {};
  const ambil = t.cara_kirim === "ambil";
  const rolls = Array.isArray(doc.rolls) ? doc.rolls : [];
  const potong = Array.isArray(doc.pending_cuts) ? doc.pending_cuts : [];
  const satuan = t.unit || doc.unit || "";
  return (
    <div className="grid gap-3" data-testid="doc-preview-outbound-task">
      <PreviewFacts items={[
        { key: "customer", label: "Pelanggan", content: t.customer_name, strong: true },
        { key: "order", label: "Pesanan", content: t.order_number && <NomorPesanan doc={t} push={push} canPush={canPush} /> },
        { key: "address", label: ambil ? "Penyerahan" : "Kirim ke", content: ambil ? "Diambil sendiri di gudang" : [t.penerima, t.alamat_tujuan].filter(Boolean).join(", ") || "Alamat belum diisi" },
        { key: "date", label: ambil ? "Tanggal ambil" : "Tanggal kirim", content: t.tanggal_kirim
          ? <span className={t.terlambat ? "text-kn-danger-text" : ""}>{formatDate(t.tanggal_kirim)}{t.terlambat ? ", terlambat" : ""}</span> : "Belum ditentukan" },
        { key: "carrier", label: "Dibawa oleh", content: ambil ? "" : t.pengantar || t.kurir_rencana || "Belum ditentukan" },
        { key: "seq", label: "Kiriman", content: t.kiriman_ke ? `Kiriman ke-${t.kiriman_ke}` : "" },
        { key: "warehouse", label: "Gudang", content: t.warehouse_name },
        { key: "entity", label: "PT", content: t.entity_id ? entityShortById(entities, t.entity_id, "") : "" },
        { key: "product", label: "Barang", content: <BarangKode b={t} /> },
        { key: "qty", label: "Diambil", content: `${formatQty(t.picked_qty || 0)} dari ${formatQty(t.quantity || 0)} ${satuan}` },
      ]} />
      {potong.length > 0 && <Pita nada="warning">Potong dulu {potong.map((c) => `${c.roll_no} (${formatQty(c.qty)} ${satuan})`).join(", ")}.</Pita>}
      <PreviewLines rows={rolls} empty="Belum ada roll yang disisihkan di gudang ini." columns={[
        { key: "roll", label: "Roll", render: (r) => <><span className="font-semibold">{r.roll_no}</span>{r.lot && <span className="block text-fs-12 text-kn-text-2">{r.lot}</span>}</> },
        { key: "rak", label: "Rak", render: (r) => r.bin_code || r.location_code || "Belum diisi" },
        { key: "keadaan", label: "Keadaan", render: (r) => (r.ditolak ? <StatusBadge tone="danger" icon="alert" label={r.ditolak.label || "Ditolak"} />
          : r.picked ? <StatusBadge tone="success" icon="check" label="Sudah diambil" /> : <StatusBadge tone="neutral" label="Belum diambil" />) },
        { key: "qty", label: "Jumlah", align: "right", render: (r) => `${formatQty(r.length_remaining)} ${r.unit || satuan}` },
      ]} />
    </div>
  );
}
