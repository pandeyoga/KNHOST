/** RQC-T13 — tab "Klaim Pemasok & Mitra": draf klaim retur ke pemasok / makloon (KRP-) dari hasil QC Rancamalang (spec §5.5(7), §10.2).
 *  Nilai uang (total) hanya bila server mengirimnya (pemegang `sales_return.post` / `costing.view`). */
import { useMemo, useState } from "react";
import PaginationBar from "../../../components/PaginationBar";
import EmptyState from "../../../components/EmptyState";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatCurrency } from "../../../utils/formatters";
import { fmtDate } from "../ReturnShared";
import PilihJenisKlaim from "./PilihJenisKlaim";
import ReturnClaimModal from "./ReturnClaimModal";
import { CLAIM_PARTY_LABEL, CLAIM_STATUS_LABEL } from "./qc2Labels";

const TONE = { draf: "neutral", diperiksa: "info", diteruskan: "success", dibatalkan: "danger" };
const OPTIONS = [{ value: "", label: "Semua status" }, { value: "draf,diperiksa", label: "Perlu ditindak" },
  ...Object.entries(CLAIM_STATUS_LABEL).map(([value, label]) => ({ value, label }))];
const pihak = (k) => `${CLAIM_PARTY_LABEL[k.party_type] || k.party_type || ""}${k.party_name ? ` ${k.party_name}` : ""}`;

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

  const kolom = [
    { key: "number", header: "Nomor", mobile: "subtitle" },
    { key: "pihak", header: "Pihak", mobile: "title", render: pihak },
    { key: "return_number", header: "Retur" },
    { key: "roll", header: "Roll", align: "right", render: (k) => (k.lines || []).length },
    showMoney && { key: "total", header: "Total", align: "right", mobile: "amount", render: (k) => (k.total !== undefined ? <span data-testid={`krp-total-${k.number}`}>{formatCurrency(k.total)}</span> : null) },
    { key: "status", header: "Status", mobile: "badge", render: (k) => <StatusBadge status={k.status} tone={TONE[k.status] || "neutral"} label={CLAIM_STATUS_LABEL[k.status] || k.status} /> },
    { key: "created_at", header: "Dibuat", render: (k) => (k.created_at ? fmtDate(k.created_at) : null) },
  ].filter(Boolean);

  return (
    <div className="view-container" data-testid="return-claims-tab">
      <ListToolbar testId="krp-toolbar" count={`${paged.total ?? 0} klaim`}>
        <SearchInput testId="krp-search" placeholder="Cari nomor, retur, pihak, atau roll" value={search} onChange={setSearch} />
        <PilihJenisKlaim jenis="return-claims" />
        <FilterSelect testId="krp-status-filter" ariaLabel="Status klaim" value={status} onChange={setStatus} options={OPTIONS.map((o) => ({ key: o.value, label: o.label }))} />
      </ListToolbar>
      <ResponsiveTable testId="krp-table" columns={kolom} rows={rows} loading={paged.loading} error={paged.error} onRetry={paged.refresh} what="klaim"
        filtered={!!(search || status)} onReset={() => { setSearch(""); setStatus(""); }} onRowClick={(r) => setOpen(r.id)} rowTestId={(r) => `krp-row-${r.id}`}
        empty={<EmptyState title="Belum ada klaim barang cacat" text="Draf klaim lahir sendiri saat nasib roll cacat dari pemasok atau makloon diterapkan." testId="krp-empty" />}
        footer={<PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore} loading={paged.loading}
          onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize} testId="krp-pager" label="klaim"
          exportConfig={{ columns, rows, fetchAll: paged.fetchAll, filename: "klaim-pemasok" }} />} />
      <ReturnClaimModal claimId={open || ""} open={!!open} currentUser={currentUser} onClose={() => setOpen(null)}
        onChanged={() => paged.refresh()} onOpenReturn={onOpenReturn} />
    </div>
  );
}
