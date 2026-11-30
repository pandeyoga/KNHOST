/**
 * TodoView (G4-E, N5-1) — "Tugas Saya": daftar tugas manual & berulang per staf (view `todo-tasks`).
 *
 * Tab (menurut IZIN, bukan peran): Tugas saya (`task.view`) · Saya beri (`task.view`) · Tim (`task.view_team`) · Berulang
 * (`task.template_manage`). Saring/urut/cari/halaman dikerjakan server (`/api/todo/tasks`). Buat tugas = FormModal; rincian
 * (selesai, komentar, kembalikan, tugaskan ulang) = DetailPopup. Antrean "Tugas saya" di Meja Saya membuka layar ini
 * (`focusDoc` `todo_task` → rincian).
 */
import { useMemo, useState } from "react";
import { ListChecks, Plus } from "lucide-react";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import KNSelect from "../../components/KNSelect";
import PaginationBar from "../../components/PaginationBar";
import StatusBadge from "../../components/StatusBadge";
import { ListToolbar, PageHeader, SearchInput, StatusTabs } from "../../components/ListPageParts";
import { can } from "../../config/roles";
import useFocusDoc from "../../hooks/useFocusDoc";
import { usePagedList } from "../../hooks/usePagedList";
import { notifySuccess } from "../../utils/feedback";
import { formatDate } from "../../utils/formatters";
import TemplatFormModal from "./TemplatFormModal";
import TodoDetailPopup from "./TodoDetailPopup";
import TodoFormModal from "./TodoFormModal";
import { STATUS_TUGAS, teksDilewati, teksJadwal, teksTarget, ubahTemplat } from "./todoApi";

const TEKS_BANTU = "Daftar pekerjaan Anda: tugas yang Anda buat sendiri, ditugaskan orang lain, atau dibuat otomatis dari templat "
  + "berulang. Tugas yang lewat tenggat tampil merah dan diberitahukan ke pemberi tugas. Tugas yang menunggu Anda juga muncul di "
  + "Meja Saya.";
const URUT = [
  { value: "due_date", label: "Urut: tenggat terdekat" },
  { value: "-created_at", label: "Urut: terbaru" },
  { value: "priority_rank", label: "Urut: prioritas" },
  { value: "title", label: "Urut: judul" },
];
const STATUS_OPSI = [
  { value: "terbuka,menunggu_periksa", label: "Masih berjalan" },
  { value: "", label: "Semua status" },
  { value: "selesai", label: "Selesai" },
  { value: "batal", label: "Dibatalkan" },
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
  const [status, setStatus] = useState("terbuka,menunggu_periksa");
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

  return (
    <div className="space-y-3" data-testid="todo-view">
      <PageHeader icon={ListChecks} title="Tugas Saya" help={TEKS_BANTU} testId="todo-header"
        actions={templat ? (bolehTemplat && (
          <button type="button" className="primary-button whitespace-nowrap" data-testid="todo-buat-templat" onClick={() => setBuatTpl(true)}>
            <Plus size={14} aria-hidden="true" /> Templat baru</button>))
          : (bolehBuat && (
            <button type="button" className="primary-button whitespace-nowrap" data-testid="todo-buat" onClick={() => setBuat(true)}>
              <Plus size={14} aria-hidden="true" /> Buat tugas</button>))} />
      <EntityScopeBanner testId="todo-scope" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="todo-error" />
      <StatusTabs tabs={tabs} value={tab} onChange={(k) => { setTab(k); setCari(""); }} testIdPrefix="todo-tab" />
      <ListToolbar testId="todo-toolbar" count={paged.total > 0 ? <span data-testid="todo-count">{paged.total} {templat ? "templat" : "tugas"}</span> : null}>
        <SearchInput testId="todo-search" placeholder={templat ? "Cari judul templat" : "Cari judul / catatan / nama"} value={cari}
          onChange={setCari} className="min-w-[200px] flex-1 sm:max-w-[300px]" />
        {!templat && (
          <>
            <KNSelect data-testid="todo-status" aria-label="Status" className="field !w-auto min-w-[170px]" value={status}
              options={STATUS_OPSI} onValueChange={(v) => setStatus(v ?? "")} />
            <KNSelect data-testid="todo-urut" aria-label="Urutan" className="field !w-auto min-w-[190px]" value={urut}
              options={URUT} onValueChange={(v) => setUrut(v || "due_date")} />
          </>
        )}
      </ListToolbar>

      <div className="section-card" data-testid="todo-list">
        {paged.error ? (
          <div className="section-pad"><ErrorNotice message={paged.error} onRetry={paged.refresh} testId="todo-list-error" /></div>
        ) : paged.loading && rows.length === 0 ? (
          <div className="section-pad text-fs-13 text-kn-text-2" role="status">Memuat…</div>
        ) : rows.length === 0 ? (
          <div className="section-pad text-center text-fs-13 text-kn-text-2" data-testid="todo-empty">
            {cari.trim() ? "Tidak ada yang cocok dengan pencarian." : templat ? "Belum ada templat tugas berulang." : "Tidak ada tugas."}
          </div>
        ) : templat ? (
          <div className="overflow-x-auto">
            <table className="data-table head-wrap w-full" data-testid="todo-table-templat">
              <thead><tr><th>Judul</th><th>Jadwal</th><th>Penerima</th><th>Status</th><th className="text-right">Aksi</th></tr></thead>
              <tbody>{rows.map((t) => (
                <tr key={t.id} data-testid={`todo-templat-${t.id}`}>
                  <td className="font-semibold">{t.title}</td>
                  <td>{teksJadwal(t.jadwal)}{t.tenggat_hari ? ` · tenggat +${t.tenggat_hari} hari` : ""}</td>
                  <td>{teksTarget(t.target)}
                    {(t.penerima_dilewati || []).length > 0 && (
                      <span className="block text-fs-12 text-kn-warning-text" data-testid={`todo-templat-lewati-${t.id}`}>
                        {teksDilewati(t.penerima_dilewati)}</span>)}</td>
                  <td><StatusBadge tone={t.active ? "success" : "neutral"} icon={t.active ? "check" : "pause"} label={t.active ? "Aktif" : "Nonaktif"} /></td>
                  <td className="text-right"><button type="button" className="secondary-button" data-testid={`todo-templat-alih-${t.id}`}
                    onClick={() => alihAktif(t)}>{t.active ? "Nonaktifkan" : "Aktifkan"}</button></td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table head-wrap w-full" data-testid="todo-table">
              <thead><tr><th>Tugas</th><th>{tab === "saya" ? "Dari" : "Dikerjakan oleh"}</th><th>Tenggat</th><th>Status</th></tr></thead>
              <tbody>{rows.map((t) => {
                const st = STATUS_TUGAS[t.status] || STATUS_TUGAS.terbuka;
                return (
                  <tr key={t.id} data-testid={`todo-row-${t.id}`}>
                    <td className="min-w-[220px]">
                      <button type="button" className="link-button font-semibold" data-testid={`todo-open-${t.id}`}
                        onClick={() => setDetailId(t.id)}>{t.title}</button>
                      <span className="block text-fs-12 text-kn-text-2">
                        {t.source === "berulang" ? "Berulang · " : ""}Prioritas {t.priority}{t.jumlah_komentar ? ` · ${t.jumlah_komentar} komentar` : ""}</span>
                    </td>
                    <td>{tab === "saya" ? t.created_by_name || "—" : t.assignee_name || "—"}</td>
                    <td className="whitespace-nowrap">
                      {t.due_date ? formatDate(t.due_date) : "—"}
                      {t.lewat_tenggat && <span className="block text-fs-12 text-kn-danger-text" data-testid={`todo-lewat-${t.id}`}>Lewat tenggat</span>}
                    </td>
                    <td><StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`todo-status-${t.id}`} /></td>
                  </tr>);
              })}</tbody>
            </table>
          </div>
        )}
        {!paged.error && paged.total > 0 && (
          <div className="px-3 pb-3">
            <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
              loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="todo-pager" label={templat ? "templat" : "tugas"}
              exportConfig={{ columns: templat
                ? [{ key: "title", header: "Judul" }, { key: "priority", header: "Prioritas" }, { key: "active", header: "Aktif" }]
                : [{ key: "title", header: "Tugas" }, { key: "assignee_name", header: "Dikerjakan oleh" }, { key: "created_by_name", header: "Pemberi" },
                  { key: "due_date", header: "Tenggat", type: "date" }, { key: "status", header: "Status" }],
              rows, fetchAll: paged.fetchAll, filename: templat ? "templat-tugas" : "tugas" }}
              exportSpec={null} />
          </div>
        )}
      </div>

      {buat && <TodoFormModal bolehMenugaskan={bolehMenugaskan} onClose={() => setBuat(false)}
        onDone={async (t) => { setBuat(false); notifySuccess("Tugas dibuat."); await paged.refresh(); setDetailId(t.id); }} />}
      {buatTpl && <TemplatFormModal onClose={() => setBuatTpl(false)}
        onDone={async () => { setBuatTpl(false); notifySuccess("Templat disimpan — tugas lahir otomatis tiap periode."); await paged.refresh(); }} />}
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
