/**
 * TodoView (G4-E, N5-1) — "Tugas Saya": daftar tugas manual & berulang per staf (view `todo-tasks`).
 *
 * Judul layar ada di bilah atas aplikasi (tidak diulang di sini); PT yang dilihat juga dipilih di sana.
 * Tab (menurut IZIN, bukan peran): Tugas saya (`task.view`) · Saya beri (`task.view`) · Tim (`task.view_team`) · Berulang
 * (`task.template_manage`). Saring/urut/cari/halaman dikerjakan server (`/api/todo/tasks`). Buat tugas = FormModal; rincian
 * (selesai, komentar, kembalikan, tugaskan ulang) = DetailPopup. Antrean "Tugas saya" di Meja Saya membuka layar ini
 * (`focusDoc` `todo_task` → rincian).
 */
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import PageTabs from "../../components/PageTabs";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import useFocusDoc from "../../hooks/useFocusDoc";
import { usePagedList } from "../../hooks/usePagedList";
import { notifySuccess } from "../../utils/feedback";
import { formatDate } from "../../utils/formatters";
import TemplatFormModal from "./TemplatFormModal";
import TodoDetailPopup from "./TodoDetailPopup";
import TodoFormModal from "./TodoFormModal";
import { PRIORITAS, STATUS_TUGAS, teksDilewati, teksJadwal, teksTarget, ubahTemplat } from "./todoApi";

const TEKS_BANTU = "Daftar pekerjaan Anda: tugas yang Anda buat sendiri, ditugaskan orang lain, atau dibuat otomatis dari templat "
  + "berulang. Tugas yang lewat tenggat tampil merah dan diberitahukan ke pemberi tugas. Tugas yang menunggu Anda juga muncul di "
  + "Meja Saya.";
const URUT = [
  { key: "due_date", label: "Tenggat terdekat dulu" },
  { key: "-created_at", label: "Terbaru dulu" },
  { key: "priority_rank", label: "Prioritas tertinggi dulu" },
  { key: "title", label: "Menurut judul" },
];
const STATUS_AWAL = "terbuka,menunggu_periksa";
const STATUS_OPSI = [
  { key: STATUS_AWAL, label: "Masih berjalan" },
  { key: "", label: "Semua status" },
  { key: "selesai", label: "Selesai" },
  { key: "batal", label: "Dibatalkan" },
];

export default function TodoView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const perms = currentUser?.permissions;
  const bolehTim = can(perms, "task", "view_team");
  const bolehTemplat = can(perms, "task", "template_manage");
  const bolehMenugaskan = can(perms, "task", "assign");
  const bolehBuat = can(perms, "task", "create") || bolehMenugaskan;
  const scoped = selectedEntity && selectedEntity !== "all";
  const [tab, setTab] = useState("saya");
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState(STATUS_AWAL);
  const [urut, setUrut] = useState("due_date");
  const [buat, setBuat] = useState(false);
  const [buatTpl, setBuatTpl] = useState(false);
  const [detailId, setDetailId] = useState("");
  const [err, setErr] = useState("");
  const templat = tab === "berulang";

  const params = useMemo(() => (templat ? { ...(scoped ? { entity_id: selectedEntity } : {}), sort: "-created_at" } : {
    ...(scoped ? { entity_id: selectedEntity } : {}), tampil: tab, sort: urut, ...(status ? { status } : {}) }),
  [templat, scoped, selectedEntity, tab, urut, status]);
  const paged = usePagedList(templat ? "/todo/templates" : "/todo/tasks", { pageSize: 20, params, search: cari });
  const rows = paged.items || [];

  useFocusDoc(focusDoc, ["todo_task"], (id) => { setDetailId(id); return true; }, onClearFocus);   // Meja Saya → rincian tugas

  const tabs = [
    { key: "saya", label: "Tugas saya" }, { key: "dibuat", label: "Saya beri" },
    ...(bolehTim ? [{ key: "tim", label: "Tim" }] : []), ...(bolehTemplat ? [{ key: "berulang", label: "Berulang" }] : []),
  ];

  async function alihAktif(t) {
    try { await ubahTemplat(t.id, { active: !t.active }); await paged.refresh(); notifySuccess(t.active ? "Templat dinonaktifkan." : "Templat diaktifkan."); }
    catch (e) { setErr(e.response?.data?.detail || "Templat belum bisa diubah."); }
  }

  const orangKolom = tab === "saya" ? { key: "created_by_name", header: "Dari" } : { key: "assignee_name", header: "Dikerjakan oleh" };
  const kolomTugas = [
    { key: "title", header: "Tugas", mobile: "title", lebar: 420,
      render: (t) => <span className="font-semibold" title={t.title} data-testid={`todo-open-${t.id}`}>{t.title}</span> },
    { ...orangKolom, mobile: "subtitle", lebar: 180 },
    { key: "due_date", header: "Tenggat", render: (t) => (
      <span className={`inline-flex items-center gap-1.5 ${t.lewat_tenggat ? "font-semibold text-kn-danger-text" : ""}`}>
        {t.due_date ? formatDate(t.due_date) : null}
        {t.lewat_tenggat && <span data-testid={`todo-lewat-${t.id}`} title="Tenggatnya sudah lewat">(lewat)</span>}
      </span>) },
    { key: "priority", header: "Prioritas", render: (t) => PRIORITAS.find((p) => p.value === t.priority)?.label || t.priority },
    { key: "source", header: "Asal", render: (t) => (t.source === "berulang" ? "Berulang" : "Dibuat manual") },
    { key: "jumlah_komentar", header: "Komentar", align: "right", render: (t) => t.jumlah_komentar || null },
    { key: "status", header: "Status", mobile: "badge", render: (t) => {
      const st = STATUS_TUGAS[t.status] || STATUS_TUGAS.terbuka;
      return <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`todo-status-${t.id}`} />;
    } },
  ];
  const kolomTemplat = [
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
  const adaSaringan = !!cari.trim() || (!templat && status !== STATUS_AWAL);

  return (
    <div className="view-container" data-testid="todo-view">
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="todo-error" />
      <PageTabs testId="todo-tabs" ariaLabel="Kelompok tugas" tabs={tabs} value={tab} tabTestId={(k) => `todo-tab-${k}`}
        onChange={(k) => { setTab(k); setCari(""); }} />
      <ListToolbar testId="todo-toolbar" count={paged.total > 0 ? <span data-testid="todo-count">{paged.total} {templat ? "templat" : "tugas"}</span> : null}
        actions={<>
          <HelpTip text={TEKS_BANTU} label="Tentang Tugas Saya" />
          {templat ? bolehTemplat && <Button jenis="utama" icon={Plus} testId="todo-buat-templat" onClick={() => setBuatTpl(true)}>Templat baru</Button>
            : bolehBuat && <Button jenis="utama" icon={Plus} testId="todo-buat" onClick={() => setBuat(true)}>Buat tugas</Button>}
        </>}>
        <SearchInput testId="todo-search" placeholder={templat ? "Cari judul templat" : "Cari judul, catatan, atau nama"} value={cari} onChange={setCari} />
        {!templat && (
          <>
            <FilterSelect testId="todo-status" ariaLabel="Status tugas" value={status} options={STATUS_OPSI} onChange={(v) => setStatus(v ?? "")} />
            <FilterSelect testId="todo-urut" ariaLabel="Urutan" value={urut} options={URUT} onChange={(v) => setUrut(v || "due_date")} />
          </>
        )}
      </ListToolbar>

      <div data-testid="todo-list">
        <ResponsiveTable testId={templat ? "todo-table-templat" : "todo-table"} what={templat ? "templat" : "tugas"}
          columns={templat ? kolomTemplat : kolomTugas} rows={rows} loading={paged.loading && rows.length === 0} error={paged.error} onRetry={paged.refresh}
          rowTestId={(t) => `${templat ? "todo-templat" : "todo-row"}-${t.id}`} onRowClick={templat ? undefined : (t) => setDetailId(t.id)}
          filtered={adaSaringan} onReset={() => { setCari(""); setStatus(STATUS_AWAL); }}
          empty={adaSaringan ? "Tidak ada yang cocok dengan pencarian atau saringan."
            : templat ? "Belum ada templat tugas berulang." : tab === "saya" ? "Tidak ada tugas yang menunggu Anda." : "Tidak ada tugas yang masih berjalan."}
          actions={templat ? (t) => (
            <Button kecil testId={`todo-templat-alih-${t.id}`} onClick={() => alihAktif(t)}>{t.active ? "Nonaktifkan" : "Aktifkan"}</Button>) : undefined}
          footer={!paged.error && paged.total > 0 && (
            <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
              loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="todo-pager" label={templat ? "templat" : "tugas"}
              exportConfig={{ columns: templat
                ? [{ key: "title", header: "Judul" }, { key: "priority", header: "Prioritas" }, { key: "active", header: "Aktif" }]
                : [{ key: "title", header: "Tugas" }, { key: "assignee_name", header: "Dikerjakan oleh" }, { key: "created_by_name", header: "Pemberi" },
                  { key: "due_date", header: "Tenggat", type: "date" }, { key: "status", header: "Status" }],
              rows, fetchAll: paged.fetchAll, filename: templat ? "templat-tugas" : "tugas" }}
              exportSpec={null} />
          )} />
      </div>

      {buat && <TodoFormModal bolehMenugaskan={bolehMenugaskan} onClose={() => setBuat(false)}
        onDone={async (t) => { setBuat(false); notifySuccess("Tugas dibuat."); await paged.refresh(); setDetailId(t.id); }} />}
      {buatTpl && <TemplatFormModal onClose={() => setBuatTpl(false)}
        onDone={async () => { setBuatTpl(false); notifySuccess("Templat disimpan. Tugasnya dibuat otomatis tiap periode."); await paged.refresh(); }} />}
      {detailId && (
        <DetailModal open size="lg" framed label="Rincian tugas" testId="todo-detail-modal"
          onClose={() => { setDetailId(""); onClearFocus?.(); }}>
          <TodoDetailPopup tugasId={detailId} currentUser={currentUser} bolehMenugaskan={bolehMenugaskan}
            onChanged={() => paged.refresh()} />
        </DetailModal>
      )}
    </div>
  );
}
