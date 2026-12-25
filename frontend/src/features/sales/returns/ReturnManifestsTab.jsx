/** RQC-T13 — tab "Kiriman ke Rancamalang": daftar kiriman retur (KRT-) berhalaman + buat/buka kiriman (spec §5.5(4), §10.2).
 *  Kolom Biaya hanya untuk pemegang `sales_return.post_logistics` (uang kiriman = urusan Finance). */
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { can } from "../../../config/roles";
import PaginationBar from "../../../components/PaginationBar";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatCurrency } from "../../../utils/formatters";
import { fmtDate } from "../ReturnShared";
import ReturnManifestModal from "./ReturnManifestModal";
import { MANIFEST_STATUS_LABEL, MANIFEST_STATUS_TONE } from "./qc2Labels";

const TONE = { "pill-muted": "neutral", "pill-info": "info", "pill-success": "success", "pill-warning": "warning", "pill-danger": "danger" };
const STATUS_OPTIONS = [{ value: "", label: "Semua status" }, ...Object.entries(MANIFEST_STATUS_LABEL).map(([value, label]) => ({ value, label }))];
const asal = (m) => (m.origin?.kind === "gudang" ? `Gudang ${m.origin.warehouse_name || ""}`.trim()
  : `Toko${m.origin?.customer_name ? ` ${m.origin.customer_name}` : ""}`);
const tiba = (m) => (m.status === "arrived" ? (m.rolls || []).map((r) => r.arrived_at).filter(Boolean).sort().pop() || "" : "");
const dibawa = (m) => (m.mode === "third_party" ? m.carrier : m.driver) || "";

export default function ReturnManifestsTab({ currentUser }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(null);   // null = tertutup · "" = kiriman baru · id = buka kiriman
  const canCost = can(currentUser?.permissions, "sales_return", "post_logistics");
  const params = useMemo(() => (status ? { status } : {}), [status]);
  const paged = usePagedList("/sales-returns-manifests", { params, search, pageSize: 20 });
  const rows = paged.items;

  const columns = useMemo(() => [
    { key: "number", header: "Nomor" },
    { header: "Asal", get: asal },
    { key: "destination_warehouse_name", header: "Tujuan" },
    { header: "Cara kirim", get: (m) => m.mode_label || "" },
    { header: "Ekspedisi", get: dibawa },
    { key: "tracking_no", header: "Resi" },
    { header: "Jumlah roll", type: "int", get: (m) => (m.rolls || []).length },
    { header: "Status", get: (m) => MANIFEST_STATUS_LABEL[m.status] || m.status },
    ...(canCost ? [{ header: "Biaya", type: "num", get: (m) => m.cost?.amount ?? "" }] : []),
    { key: "dispatched_at", header: "Berangkat", type: "date" },
    { header: "Tiba", type: "date", get: tiba },
  ], [canCost]);

  const kolom = [
    { key: "number", header: "Nomor", mobile: "title" },
    { key: "asal", header: "Asal", mobile: "subtitle", render: asal },
    { key: "destination_warehouse_name", header: "Tujuan" },
    { key: "cara", header: "Cara kirim", render: (m) => m.mode_label },
    { key: "dibawa", header: "Ekspedisi atau sopir", render: dibawa },
    { key: "tracking_no", header: "Resi" },
    { key: "roll", header: "Roll", align: "right", render: (m) => (m.rolls || []).length },
    { key: "status", header: "Status", mobile: "badge", render: (m) => <StatusBadge status={m.status} tone={TONE[MANIFEST_STATUS_TONE[m.status]] || "neutral"} label={MANIFEST_STATUS_LABEL[m.status] || m.status} /> },
    canCost && { key: "biaya", header: "Biaya", align: "right", mobile: "amount", render: (m) => (m.cost?.amount ? formatCurrency(m.cost.amount) : null) },
    { key: "dispatched_at", header: "Berangkat", render: (m) => (m.dispatched_at ? fmtDate(m.dispatched_at) : null) },
    { key: "tiba", header: "Tiba", render: (m) => (tiba(m) ? fmtDate(tiba(m)) : null) },
  ].filter(Boolean);

  return (
    <div className="view-container" data-testid="return-manifests-tab">
      <ListToolbar testId="krt-toolbar" count={`${paged.total ?? 0} kiriman`}
        actions={<Button jenis="utama" icon={Plus} testId="krt-new" onClick={() => setOpen("")}>Kiriman baru</Button>}>
        <SearchInput testId="krt-search" placeholder="Cari nomor, resi, atau roll" value={search} onChange={setSearch} />
        <FilterSelect testId="krt-status-filter" ariaLabel="Status kiriman" value={status} onChange={setStatus} options={STATUS_OPTIONS.map((o) => ({ key: o.value, label: o.label }))} />
      </ListToolbar>
      <ResponsiveTable testId="krt-table" columns={kolom} rows={rows} loading={paged.loading} error={paged.error} onRetry={paged.refresh} what="kiriman"
        filtered={!!(search || status)} onReset={() => { setSearch(""); setStatus(""); }} onRowClick={(r) => setOpen(r.id)} rowTestId={(r) => `krt-row-${r.id}`}
        empty={<EmptyState title="Belum ada kiriman retur" text="Kumpulkan roll retur yang sudah disetujui dalam satu kiriman ke Gedung Retur Rancamalang." testId="krt-empty" />}
        footer={<PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore} loading={paged.loading}
          onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize} testId="krt-pager" label="kiriman"
          exportConfig={{ columns, rows, fetchAll: paged.fetchAll, filename: "kiriman-retur" }} />} />
      <ReturnManifestModal open={open !== null} manifestId={open || ""} currentUser={currentUser}
        onClose={() => setOpen(null)} onChanged={(m) => { if (m?.id && open === "") setOpen(m.id); paged.refresh(); }} />
    </div>
  );
}
