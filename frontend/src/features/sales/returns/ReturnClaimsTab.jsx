/** RQC-T13 — tab "Klaim pemasok": draf klaim retur ke pemasok / makloon (KRP-) dari hasil QC Rancamalang (spec §5.5(7), §10.2).
 *  Nilai uang (total) hanya bila server mengirimnya (pemegang `sales_return.post` / `costing.view`). */
import { useMemo, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import PaginationBar from "../../../components/PaginationBar";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatCurrency } from "../../../utils/formatters";
import { fmtDate } from "../ReturnShared";
import ReturnClaimModal from "./ReturnClaimModal";
import { CLAIM_PARTY_LABEL, CLAIM_STATUS_LABEL } from "./qc2Labels";

const TONE = { draf: "pill-muted", diperiksa: "pill-info", diteruskan: "pill-success", dibatalkan: "pill-danger" };
const OPTIONS = [{ value: "", label: "Semua status" }, { value: "draf,diperiksa", label: "Perlu ditindak" },
  ...Object.entries(CLAIM_STATUS_LABEL).map(([value, label]) => ({ value, label }))];
const pihak = (k) => `${CLAIM_PARTY_LABEL[k.party_type] || k.party_type || ""}${k.party_name ? ` · ${k.party_name}` : ""}`;

export default function ReturnClaimsTab({ currentUser, onOpenReturn }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(null);
  const params = useMemo(() => (status ? { status } : {}), [status]);
  const paged = usePagedList("/sales-returns-claims", { params, search, pageSize: 20 });
  const rows = paged.items;
  const showMoney = rows.some((k) => k.total !== undefined);
  const columns = useMemo(() => [
    { key: "number", header: "Nomor" }, { key: "return_number", header: "Retur" },
    { header: "Jenis pihak", get: (k) => CLAIM_PARTY_LABEL[k.party_type] || k.party_type || "" },
    { key: "party_name", header: "Pihak" },
    { header: "Jumlah roll", type: "int", get: (k) => (k.lines || []).length },
    { header: "Status", get: (k) => CLAIM_STATUS_LABEL[k.status] || k.status },
    ...(showMoney ? [{ header: "Total", type: "num", get: (k) => k.total ?? "" }] : []),
    { key: "created_at", header: "Dibuat", type: "date" },
  ], [showMoney]);

  return (
    <div className="view-container" data-testid="return-claims-tab">
      <ListToolbar testId="krp-toolbar" count={`${paged.total ?? 0} klaim`}>
        <SearchInput testId="krp-search" placeholder="Cari nomor / retur / pihak / roll…" value={search} onChange={setSearch} className="min-w-[220px] flex-1 sm:max-w-[320px]" />
        <KNSelect data-testid="krp-status-filter" aria-label="Status klaim" searchable={false} value={status} onValueChange={(v) => setStatus(v || "")}
          className="!h-auto !w-auto min-w-[160px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13" options={OPTIONS} />
      </ListToolbar>
      {paged.error && <ErrorNotice message={paged.error} onRetry={paged.refresh} testId="krp-list-error" />}
      {!paged.loading && rows.length === 0 ? (
        <div className="empty-state" data-testid="krp-empty"><ClipboardCheck size={28} style={{ opacity: 0.3 }} />
          <p className="font-semibold">Belum ada klaim pemasok.</p>
          <p className="text-sm text-muted">Draf klaim lahir otomatis saat nasib roll cacat dari pemasok/makloon diterapkan.</p></div>
      ) : (
        <div className="table-wrap" data-testid="krp-table">
          <table className="data-table" style={{ minWidth: 820 }}>
            <thead><tr><th>Nomor</th><th>Retur</th><th>Pihak</th><th className="text-right">Roll</th>{showMoney && <th className="text-right">Total</th>}<th>Status</th><th>Dibuat</th></tr></thead>
            <tbody>
              {rows.map((k) => (
                <tr key={k.id} className="cursor-pointer" data-testid={`krp-row-${k.id}`} onClick={() => setOpen(k.id)}>
                  <td><span className="font-mono font-semibold">{k.number}</span></td>
                  <td className="font-mono text-xs">{k.return_number}</td><td>{pihak(k) || "—"}</td>
                  <td className="text-right tabular-nums">{(k.lines || []).length}</td>
                  {showMoney && <td className="text-right tabular-nums" data-testid={`krp-total-${k.number}`}>{k.total !== undefined ? formatCurrency(k.total) : "—"}</td>}
                  <td><span className={`status-pill ${TONE[k.status] || "pill-muted"}`}>{CLAIM_STATUS_LABEL[k.status] || k.status}</span></td>
                  <td className="text-muted">{k.created_at ? fmtDate(k.created_at) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore} loading={paged.loading}
            onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize} testId="krp-pager" label="klaim"
            exportConfig={{ columns, rows, fetchAll: paged.fetchAll, filename: "klaim-pemasok" }} />
        </div>
      )}
      <ReturnClaimModal claimId={open || ""} open={!!open} currentUser={currentUser} onClose={() => setOpen(null)}
        onChanged={() => paged.refresh()} onOpenReturn={onOpenReturn} />
    </div>
  );
}
