/** RQC-T13 — tab "Kiriman ke Rancamalang": daftar kiriman retur (KRT-) berhalaman + buat/buka kiriman (spec §5.5(4), §10.2).
 *  Kolom Biaya hanya untuk pemegang `sales_return.post_logistics` (uang kiriman = urusan Finance). */
import { useMemo, useState } from "react";
import { Plus, Truck } from "lucide-react";
import { can } from "../../../config/roles";
import PaginationBar from "../../../components/PaginationBar";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatCurrency } from "../../../utils/formatters";
import { fmtDate } from "../ReturnShared";
import ReturnManifestModal from "./ReturnManifestModal";
import { MANIFEST_STATUS_LABEL, MANIFEST_STATUS_TONE } from "./qc2Labels";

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

  return (
    <div className="view-container" data-testid="return-manifests-tab">
      <ListToolbar testId="krt-toolbar" count={`${paged.total ?? 0} kiriman`}
        actions={<button type="button" className="primary-button" data-testid="krt-new" onClick={() => setOpen("")}><Plus size={14} /> Kiriman baru</button>}>
        <SearchInput testId="krt-search" placeholder="Cari nomor / resi / roll…" value={search} onChange={setSearch} className="min-w-[220px] flex-1 sm:max-w-[320px]" />
        <KNSelect data-testid="krt-status-filter" aria-label="Status kiriman" searchable={false} value={status} onValueChange={(v) => setStatus(v || "")}
          className="!h-auto !w-auto min-w-[160px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13" options={STATUS_OPTIONS} />
      </ListToolbar>
      {paged.error && <ErrorNotice message={paged.error} onRetry={paged.refresh} testId="krt-list-error" />}
      {!paged.loading && rows.length === 0 ? (
        <div className="empty-state" data-testid="krt-empty"><Truck size={28} style={{ opacity: 0.3 }} />
          <p className="font-semibold">Belum ada kiriman retur.</p>
          <p className="text-sm text-muted">Kumpulkan roll retur yang sudah disetujui dalam satu kiriman ke Gedung Retur Rancamalang.</p></div>
      ) : (
        <div className="table-wrap" data-testid="krt-table">
          <table className="data-table" style={{ minWidth: 980 }}>
            <thead><tr><th>Nomor</th><th>Asal</th><th>Tujuan</th><th>Cara kirim</th><th>Ekspedisi / sopir</th><th>Resi</th>
              <th className="text-right">Roll</th><th>Status</th>{canCost && <th className="text-right">Biaya</th>}<th>Berangkat</th><th>Tiba</th></tr></thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.id} className="cursor-pointer" data-testid={`krt-row-${m.id}`} onClick={() => setOpen(m.id)}>
                  <td><span className="font-mono font-semibold">{m.number}</span></td>
                  <td>{asal(m)}</td><td>{m.destination_warehouse_name || "-"}</td><td>{m.mode_label || "-"}</td>
                  <td>{dibawa(m) || "-"}</td><td className="font-mono text-xs">{m.tracking_no || "-"}</td>
                  <td className="text-right tabular-nums">{(m.rolls || []).length}</td>
                  <td><span className={`status-pill ${MANIFEST_STATUS_TONE[m.status] || "pill-muted"}`}>{MANIFEST_STATUS_LABEL[m.status] || m.status}</span></td>
                  {canCost && <td className="text-right tabular-nums">{m.cost?.amount ? formatCurrency(m.cost.amount) : "—"}</td>}
                  <td className="text-muted">{m.dispatched_at ? fmtDate(m.dispatched_at) : "—"}</td>
                  <td className="text-muted">{tiba(m) ? fmtDate(tiba(m)) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore} loading={paged.loading}
            onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize} testId="krt-pager" label="kiriman"
            exportConfig={{ columns, rows, fetchAll: paged.fetchAll, filename: "kiriman-retur" }} />
        </div>
      )}
      <ReturnManifestModal open={open !== null} manifestId={open || ""} currentUser={currentUser}
        onClose={() => setOpen(null)} onChanged={(m) => { if (m?.id && open === "") setOpen(m.id); paged.refresh(); }} />
    </div>
  );
}
