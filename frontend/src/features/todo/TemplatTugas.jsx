// Templat tugas berulang (G4-E; tab "Berulang" di Kotak Kerja). Izin server: `task.template_manage`.
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { usePagedList } from "../../hooks/usePagedList";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import TemplatFormModal from "./TemplatFormModal";
import { teksDilewati, teksJadwal, teksTarget, ubahTemplat } from "./todoApi";

const KOLOM = [
  { key: "title", header: "Judul", mobile: "title", lebar: 320, render: (t) => <span className="font-semibold">{t.title}</span> },
  { key: "jadwal", header: "Jadwal", mobile: "subtitle", render: (t) => teksJadwal(t.jadwal) },
  { key: "tenggat_hari", header: "Tenggat", render: (t) => (t.tenggat_hari ? `${t.tenggat_hari} hari sesudah jadwal` : "Hari itu juga") },
  { key: "target", header: "Penerima", wrap: true, render: (t) => (
    <>{teksTarget(t.target)}
      {(t.penerima_dilewati || []).length > 0 && (
        <span className="block text-fs-12 text-kn-warning-text" data-testid={`todo-templat-lewati-${t.id}`}>{teksDilewati(t.penerima_dilewati)}</span>)}</>) },
  { key: "active", header: "Status", mobile: "badge",
    render: (t) => <StatusBadge tone={t.active ? "success" : "neutral"} icon={t.active ? "check" : "pause"} label={t.active ? "Aktif" : "Nonaktif"} /> },
];

export default function TemplatTugas({ selectedEntity }) {
  const [cari, setCari] = useState("");
  const [buat, setBuat] = useState(false);
  const [err, setErr] = useState("");
  const params = useMemo(() => ({ ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), sort: "-created_at" }), [selectedEntity]);
  const h = usePagedList("/todo/templates", { pageSize: 20, params, search: cari });
  const rows = h.items || [];
  async function alih(t) {
    try { await ubahTemplat(t.id, { active: !t.active }); await h.refresh(); notifySuccess(t.active ? "Templat dinonaktifkan." : "Templat diaktifkan."); }
    catch (e) { setErr(apiErrorText(e, "Templat belum bisa diubah.")); }
  }
  return (
    <div data-testid="kotak-berulang">
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="todo-error" />
      <ListToolbar testId="todo-toolbar" count={h.total > 0 ? `${h.total} templat` : null}
        actions={<Button jenis="utama" icon={Plus} testId="todo-buat-templat" onClick={() => setBuat(true)}>Templat baru</Button>}>
        <SearchInput testId="todo-search" placeholder="Cari judul templat" value={cari} onChange={setCari} />
      </ListToolbar>
      <ResponsiveTable testId="todo-table-templat" what="templat" columns={KOLOM} rows={rows} loading={h.loading && rows.length === 0} error={h.error} onRetry={h.refresh}
        rowTestId={(t) => `todo-templat-${t.id}`} filtered={!!cari.trim()} onReset={() => setCari("")}
        empty={cari.trim() ? "Tidak ada yang cocok dengan pencarian." : "Belum ada templat tugas berulang."}
        actions={(t) => <Button kecil testId={`todo-templat-alih-${t.id}`} onClick={() => alih(t)}>{t.active ? "Nonaktifkan" : "Aktifkan"}</Button>}
        footer={!h.error && h.total > 0 && (
          <PaginationBar page={h.page} pageSize={h.pageSize} total={h.total} hasMore={h.hasMore} loading={h.loading} onPrev={h.prev} onNext={h.next}
            testId="todo-pager" label="templat" exportSpec={null} exportConfig={{ filename: "templat-tugas", rows, fetchAll: h.fetchAll, columns: [
              { key: "title", header: "Judul" }, { key: "priority", header: "Prioritas" }, { key: "active", header: "Aktif" }] }} />
        )} />
      {buat && <TemplatFormModal onClose={() => setBuat(false)}
        onDone={async () => { setBuat(false); notifySuccess("Templat disimpan. Tugasnya dibuat otomatis tiap periode."); await h.refresh(); }} />}
    </div>
  );
}
