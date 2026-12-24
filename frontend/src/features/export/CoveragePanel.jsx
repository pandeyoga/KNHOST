/** CoveragePanel — data apa saja yang sudah bisa diunduh, yang sengaja tidak, dan yang belum: tidak ada yang hilang diam-diam. */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { errText } from "./exportTeks";

const META = { mapped: ["Bisa diunduh", "success"], excluded: ["Sengaja tidak", "neutral"], unmapped: ["Belum bisa", "warning"] };
const isiBaris = (r) => (r.datasets ? r.datasets.join(", ") : r.reason);

const CSV = [{ header: "Data atau alasannya", get: isiBaris }, { header: "Status", get: (r) => META[r.status]?.[0] || r.status },
  { key: "rows", header: "Jumlah catatan", type: "num" }, { key: "collection", header: "Nama penyimpanan" }];

export default function CoveragePanel() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState(null);
  const load = () => { setError(""); axios.get(`${API}/export-center/coverage`).then((r) => setData(r.data)).catch((e) => setError(errText(e))); };
  useEffect(load, []);
  const rows = (data?.collections || []).filter((r) => !status || r.status === status);
  const d = useDaftarLokal(rows, (r) => [r.collection, isiBaris(r)], { pageSize: 25, reset: status || "" });
  return (
    <div data-testid="export-coverage-panel">
      <ListToolbar testId="export-coverage-toolbar" count={data ? `${d.shown.length} kelompok catatan` : null}>
        <SearchInput testId="export-coverage-search" value={d.q} onChange={d.setQ} placeholder="Cari data atau keterangan" />
        <FilterSelect testId="export-coverage-filter" ariaLabel="Status cakupan" value={status} onChange={setStatus} clearable allLabel={`Semua status (${data?.summary?.total ?? 0})`}
          options={Object.entries(META).map(([key, [label]]) => ({ key, label, count: data?.summary?.[key] }))} />
      </ListToolbar>
      <ResponsiveTable testId="export-coverage" rows={d.pageRows} rowKey="collection" what="catatan" loading={!data && !error} error={error} onRetry={load}
        rowTestId={(r) => `export-coverage-row-${r.collection}`} filtered={!!(d.q || status)} onReset={() => { d.setQ(""); setStatus(null); }}
        empty="Tidak ada catatan yang cocok."
        columns={[
          { key: "isi", header: "Data atau alasannya", mobile: "title", lebar: 460, render: isiBaris },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={META[r.status]?.[1]} label={META[r.status]?.[0] || r.status} /> },
          { key: "rows", header: "Jumlah catatan", align: "right", render: (r) => r.rows.toLocaleString("id-ID") },
          { key: "collection", header: "Nama penyimpanan", mobile: "subtitle", render: (r) => <span className="text-kn-text-2">{r.collection}</span> },
        ]}
        footer={data && <PaginationBar {...d.pager} label="kelompok catatan" testId="export-coverage-pager"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "cakupan-data-export" }} />} />
    </div>
  );
}
