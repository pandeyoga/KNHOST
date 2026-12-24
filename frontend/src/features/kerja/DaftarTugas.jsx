// Daftar tugas berhalaman dari server (`/api/todo/tasks`): tab "Tim saya" (`tim`) dan "Selesai" (`selesai`) di Kotak Kerja.
import { useMemo, useState } from "react";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { useLive } from "../../hooks/useLive";
import { usePagedList } from "../../hooks/usePagedList";
import { formatDate } from "../../utils/formatters";
import { PRIORITAS, STATUS_TUGAS } from "../todo/todoApi";

const AKTIF = "terbuka,menunggu_periksa";
const URUT = [
  { key: "due_date", label: "Tenggat terdekat dulu" },
  { key: "-created_at", label: "Terbaru dulu" },
  { key: "priority_rank", label: "Prioritas tertinggi dulu" },
];
const pelaksana = (t) => (t.penerima_nonaktif
  ? <span className="text-kn-danger-text" title="Penerimanya sudah tidak aktif. Teruskan ke orang lain.">{t.assignee_name}, sudah tidak aktif</span>
  : t.assignee_name || t.tim_nama || "Belum diambil");

export default function DaftarTugas({ tampil, selectedEntity, onBuka, aksi }) {
  const [cari, setCari] = useState("");
  const [urut, setUrut] = useState("due_date");
  const tim = tampil === "tim";
  const params = useMemo(() => ({
    ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), tampil,
    ...(tim ? { status: AKTIF, sort: urut } : {}),
  }), [selectedEntity, tampil, tim, urut]);
  const h = usePagedList("/todo/tasks", { pageSize: 20, params, search: cari });
  useLive(["todo", "kerja"], () => h.refresh());
  const rows = h.items || [];
  const kolom = [
    { key: "title", header: "Tugas", mobile: "title", lebar: 300, render: (t) => <span className="font-semibold max-sm:whitespace-normal" title={t.title}>{t.title}</span> },
    { key: "assignee_name", header: "Dikerjakan oleh", mobile: "subtitle", lebar: 200, render: pelaksana },
    { key: "created_by_name", header: "Dari", lebar: 180, render: (t) => (t.source === "otomatis" ? "Otomatis" : t.created_by_name) },
    { key: "doc", header: "Dokumen", render: (t) => t.doc_ref?.number || null },
    tim ? { key: "due_date", header: "Tenggat", render: (t) => (t.due_date
      ? <span className={t.lewat_tenggat ? "text-kn-danger-text" : ""}>{formatDate(t.due_date)}{t.lewat_tenggat ? " · lewat" : ""}</span> : null) }
      : { key: "done_at", header: "Ditutup", render: (t) => (t.done_at ? formatDate(t.done_at) : null) },
    ...(tim ? [{ key: "priority", header: "Prioritas", render: (t) => PRIORITAS.find((p) => p.value === t.priority)?.label || t.priority }] : []),
    { key: "status", header: "Status", mobile: "badge", render: (t) => {
      const st = STATUS_TUGAS[t.status] || STATUS_TUGAS.terbuka;
      return <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`todo-status-${t.id}`} />;
    } },
  ];
  return (
    <div data-testid={`kotak-${tampil}`}>
      <ListToolbar testId="todo-toolbar" count={h.total > 0 ? `${h.total} tugas` : null} actions={aksi}>
        <SearchInput testId="todo-search" placeholder="Cari judul, dokumen, atau nama" value={cari} onChange={setCari} />
        {tim && <FilterSelect testId="todo-urut" ariaLabel="Urutan" value={urut} options={URUT} onChange={(v) => setUrut(v || "due_date")} />}
      </ListToolbar>
      <ResponsiveTable testId="todo-table" what="tugas" columns={kolom} rows={rows} loading={h.loading && rows.length === 0} error={h.error} onRetry={h.refresh}
        rowTestId={(t) => `todo-row-${t.id}`} onRowClick={(t) => onBuka(t.id)} filtered={!!cari.trim()} onReset={() => setCari("")}
        empty={cari.trim() ? "Tidak ada yang cocok dengan pencarian." : tim ? "Tidak ada tugas tim yang masih berjalan." : "Belum ada tugas yang selesai."}
        footer={!h.error && h.total > 0 && (
          <PaginationBar page={h.page} pageSize={h.pageSize} total={h.total} hasMore={h.hasMore} loading={h.loading} onPrev={h.prev} onNext={h.next}
            testId="todo-pager" label="tugas" exportSpec={null}
            exportConfig={{ filename: tim ? "tugas-tim" : "tugas-selesai", rows, fetchAll: h.fetchAll, columns: [
              { key: "title", header: "Tugas" }, { key: "assignee_name", header: "Dikerjakan oleh" }, { key: "created_by_name", header: "Dari" },
              { key: "due_date", header: "Tenggat", type: "date" }, { key: "status", header: "Status" }] }} />
        )} />
    </div>
  );
}
