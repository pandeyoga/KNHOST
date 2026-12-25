/**
 * TransferList — SATU daftar transfer (antar gudang + antar PT) dengan kolom "Jenis" (fase 3 · P5, D-16).
 *
 * Dulu: kartu antar gudang di Operasi Gudang + kartu ungu antar-PT di sub-tab tersendiri (transfer antar-PT tampil
 * di keduanya, dengan dua gaya tombol Setujui). Kini satu `ResponsiveTable` (tabel ≥641 px, kartu di HP); klik
 * baris membuka satu `TransferDetailModal` yang aksinya menyesuaikan jenis. Testid lama baris dipertahankan
 * (`transfer-card-<id>`, `transfer-code-<id>`, `transfer-route-<id>`).
 */
import { ArrowRight } from "lucide-react";
import ResponsiveTable from "../../../components/ResponsiveTable";
import QtyDual from "../../../components/QtyDual";
import EntityBadge from "../../../components/EntityBadge";   // FIX-1 — label PT (daftar lintas PT)
import BaseStatusBadge from "../../../components/StatusBadge";   // FIX-8 — lencana kategori baku
import DocNumber, { docEntityId } from "../../../components/DocNumber";   // FIX-8 (UI-58) — nomor dokumen satu skema tampilan
import { formatDate } from "../../../utils/formatters";
import { StatusBadge } from "./transferConstants";
import { freshClass } from "../../../hooks/useLiveList";   // DS-T9 — sorot baris baru

/** Jenis transfer — record lama tanpa `transfer_kind` = antar gudang (sama dengan backend). */
export const transferKindOf = (t) => (t?.transfer_kind === "inter_entity" ? "inter_entity" : "intra_entity");
export const TRANSFER_KIND_LABEL = { intra_entity: "Antar gudang", inter_entity: "Antar PT" };

function KindPill({ t }) {
  const ic = transferKindOf(t) === "inter_entity";
  return (
    <BaseStatusBadge tone={ic ? "special" : "neutral"} icon="tag" testId={`transfer-kind-${t.id}`}>
      {TRANSFER_KIND_LABEL[transferKindOf(t)]}
    </BaseStatusBadge>
  );
}

const gudang = (nama) => nama || "gudang belum diisi";

function Route({ t }) {
  const ic = transferKindOf(t) === "inter_entity";
  return (
    <span data-testid={`transfer-route-${t.id}`} className="text-kn-neutral">
      {ic && (t.source_entity_name || t.dest_entity_name) ? (
        <>
          <b>{t.source_entity_name || "PT belum diisi"}</b> <ArrowRight size={11} className="inline" aria-label="ke" /> <b>{t.dest_entity_name || "PT belum diisi"}</b>
          {(t.source_warehouse_name || t.dest_warehouse_name) && (
            <span className="block text-fs-12 text-kn-text-2">{gudang(t.source_warehouse_name)} ke {gudang(t.dest_warehouse_name)}</span>
          )}
        </>
      ) : (
        <>{gudang(t.source_warehouse_name)} <ArrowRight size={11} className="inline" aria-label="ke" /> {gudang(t.dest_warehouse_name)}</>
      )}
    </span>
  );
}

function Items({ t }) {
  const items = t.items || [];
  if (!items.length) return null;
  const first = items[0];
  return (
    <span className="text-kn-neutral">
      {first.product_name || first.sku}
      {items.length > 1 ? <span className="text-kn-text-2"> dan {items.length - 1} barang lain</span> : null}
      {items.length === 1 && (first.qty || first.qty_rolls) ? (
        <span className="block text-fs-12 text-kn-text-2">
          <QtyDual rolls={first.qty_rolls} measure={first.qty} unit={first.unit} compact />
        </span>
      ) : null}
    </span>
  );
}

const COLUMNS = [
  { key: "code", header: "Nomor", mobile: "title",
    render: (t) => <span className="inline-flex items-center gap-1.5"><span data-testid={`transfer-code-${t.id}`} className="text-kn-action"><DocNumber number={t.code} entityId={docEntityId(t)} /></span>{t.work_entity_id && <EntityBadge entityId={t.work_entity_id} />}</span> },
  { key: "kind", header: "Jenis", mobile: "badge", render: (t) => <KindPill t={t} /> },
  { key: "route", header: "Dari dan ke", mobile: "subtitle", render: (t) => <Route t={t} /> },
  { key: "items", header: "Barang", priority: 1, render: (t) => <Items t={t} /> },
  { key: "requested_by", header: "Diajukan", priority: 2,
    render: (t) => (
      <span>{t.requested_by}
        {t.created_at ? <span className="block text-fs-12 text-kn-text-2">{formatDate(t.created_at)}</span> : null}
      </span>
    ) },
  { key: "approved_by", header: "Disetujui", priority: 4, render: (t) => t.approved_by || "" },
  { key: "status", header: "Status", mobile: "badge", priority: 3, render: (t) => <StatusBadge status={t.status} /> },
];

/** Kolom yang boleh disembunyikan lewat "Tampilan" (FIX-8, K-B4-12) — kunci = `saved_view_service.LISTS`. */
export const TRANSFER_OPTIONAL_COLUMNS = [
  { key: "items", label: "Barang" }, { key: "requested_by", label: "Diajukan" }, { key: "approved_by", label: "Disetujui" },
];

/** FIX-8 (B4 §3.10) — keadaan memuat/galat/tanpa izin/saringan kosong lewat EmptyState baku (ResponsiveTable).
 *  DS-T9 — `freshIds` = transfer yang baru muncul lewat muat ulang seketika → baris/kartu disorot `kn-live-fresh`. */
export default function TransferList({
  rows = [], loading = false, onOpen, emptyText = "Belum ada transfer.", error = null, onRetry, filtered = false,
  onReset, hidden = [], freshIds = null,
}) {
  const cols = hidden.length ? COLUMNS.filter((c) => !hidden.includes(c.key)) : COLUMNS;
  return (
    <ResponsiveTable testId="transfer-list" rows={rows} rowKey="id" loading={loading} columns={cols}
      rowClassName={(t) => freshClass(freshIds, t.id)}
      onRowClick={onOpen} rowTestId={(t) => `transfer-card-${t.id}`} empty={emptyText} error={error} onRetry={onRetry}
      filtered={filtered} onReset={onReset} what="transfer" />
  );
}
