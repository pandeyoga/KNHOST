import KNDatePicker from "@/components/KNDatePicker";
import apiErrorText from "../../utils/apiError";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Plus, RefreshCw, Timer, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { usePagedList } from "../../hooks/usePagedList";
import { DaftarFakta, StatusPengajuan, pilihanStatus } from "./hrShared";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import DecimalInput from "../../components/DecimalInput";
import { REQ_STATUS, recentMonths, wibToday, employeeOptions } from "./leaveUtils";
import { can } from "../../config/roles";
import { formatDate, formatDecimal, formatPeriod } from "../../utils/formatters";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { askConfirm } from "../../services/confirmService";
import { CSV_LEMBUR, unduhExcel } from "./hrCsv";
import { parseDecimal } from "../../utils/decimalInput";

const jam = (n) => `${formatDecimal(n)} jam`;

function OvertimeCreateModal({ open, onClose, employees, onSubmit }) {
  const [empId, setEmpId] = useState("");
  const [date, setDate] = useState(wibToday());
  const [hours, setHours] = useState("2");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { if (open) { setEmpId(""); setDate(wibToday()); setHours("2"); setReason(""); setErr(""); setBusy(false); } }, [open]);
  if (!open) return null;

  async function submit() {
    if (!empId) { setErr("Pilih karyawan dulu."); return; }
    const h = parseDecimal(hours);
    if (!(h > 0 && h <= 12)) { setErr("Jam lembur harus lebih dari 0 dan paling banyak 12."); return; }
    setBusy(true); setErr("");
    try { await onSubmit({ employee_id: empId, date, hours: h, reason }); onClose(); }
    catch (e) { setErr(apiErrorText(e, "Gagal mengajukan lembur.")); }
    finally { setBusy(false); }
  }

  // Audit UI 24 Okt (080): modal HR memakai FormModal standar (ikon, deskripsi, kaki terpisah).
  return (
    <FormModal open={open} onClose={onClose} title="Ajukan lembur untuk karyawan"
      subtitle="Dicatat atas nama karyawan, lalu menunggu persetujuan." icon={Timer}
      testId="overtime-create-modal" onSubmit={submit} submitLabel="Ajukan" submitTestId="overtime-form-submit"
      busy={busy} error={err}>
        <div className="grid gap-2.5">
          <div className="grid gap-1"><label className="field-label">Karyawan <span className="req">*</span></label>
            <KNSelect data-testid="overtime-form-employee" value={empId} onValueChange={setEmpId} className="field" placeholder="Pilih karyawan aktif" searchable
              options={employeeOptions(employees)} /></div>
          <div className="grid grid-cols-2 gap-2">
            <div className="grid gap-1"><label className="field-label">Tanggal <span className="req">*</span></label>
              <KNDatePicker data-testid="overtime-form-date" value={date} onChange={setDate} /></div>
            <div className="grid gap-1"><label className="field-label">Jam (paling banyak 12) <span className="req">*</span></label>
              <DecimalInput data-testid="overtime-form-hours" min="0" max="12" className="form-input" value={hours} onChange={(v) => setHours(v)} /></div>
          </div>
          <div className="grid gap-1"><label className="field-label">Alasan</label>
            <textarea data-testid="overtime-form-reason" className="form-input" rows="2" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Opsional" /></div>
        </div>
    </FormModal>
  );
}

export default function OvertimeView({ currentUser, selectedEntity }) {
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const [q, setQ] = useState("");
  const [detail, setDetail] = useState(null);
  const [employees, setEmployees] = useState([]);
  const [month, setMonth] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [rejectTarget, setRejectTarget] = useState(null);

  const canManage = can(currentUser?.permissions, "hr", "manage_attendance");   // Sisir gerbang peran (2026-10-20) — endpoint absensi/cuti/lembur/KPI
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);

  useEffect(() => { loadEmployees(); }, [selectedEntity]); // eslint-disable-line
  const saring = useMemo(() => ({ ...params, ...(month ? { month } : {}), ...(status ? { status } : {}) }), [params, month, status]);
  const daftar = usePagedList("/hr/overtime", { params: saring, search: q, pageSize: 20 });
  const load = daftar.refresh;

  async function loadEmployees() {
    try { const r = await axios.get(`${API}/hr/employees`, { params }); setEmployees(Array.isArray(r.data) ? r.data : []); } catch (_) { /* noop */ }
  }
  async function createOt(payload) { await axios.post(`${API}/hr/overtime`, payload); setNotice("Pengajuan lembur dibuat."); load(); }
  // UAT 24 Okt (audit UI tahap 2) — G5-29: Setujui meminta konfirmasi (dulu langsung POST).
  async function approve(r) {
    const ok = await askConfirm({
      title: `Setujui lembur ${r.employee_name || ""}?`,
      message: `${formatDate(r.date)}, ${jam(r.hours)}. Alasan: ${r.reason || "tidak diisi"}. Lembur yang disetujui masuk perhitungan gaji.`,
      confirmLabel: "Setujui",
    });
    if (!ok) return;
    try { await axios.post(`${API}/hr/overtime/${r.id}/approve`); setNotice("Lembur disetujui & masuk perhitungan gaji."); setError(""); setDetail(null); load(); }
    catch (e) { setError(apiErrorText(e, "Gagal menyetujui.")); }
  }
  async function doReject(reason) {
    return tutupBilaBerhasil(() => axios.post(`${API}/hr/overtime/${rejectTarget.id}/reject`, { reason }), () => {
      setRejectTarget(null); setNotice("Lembur ditolak."); setError(""); setDetail(null); load();
    }, "Gagal menolak.");
  }

  const statusOpts = pilihanStatus(Object.fromEntries(Object.entries(REQ_STATUS).filter(([v]) => v !== "cancelled").map(([k, v]) => [k, v.label])), daftar.raw);
  const tersaring = Boolean(q || status || month);

  return (
    <div data-testid="overtime-view">
      <ErrorNotice message={detail ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="overtime-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="overtime-notice" />
      <ListToolbar testId="overtime-bilah" count={daftar.raw ? `${daftar.total} pengajuan` : null} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="overtime-refresh" onClick={load} />
          {canManage && <Button jenis="utama" icon={Plus} testId="overtime-create-button" onClick={() => setCreateOpen(true)}>Ajukan untuk karyawan</Button>}
        </>
      )}>
        <SearchInput testId="overtime-search" value={q} onChange={setQ} placeholder="Cari karyawan atau alasan" />
        <FilterSelect testId="overtime-filter-status" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")} options={statusOpts} />
        <FilterSelect testId="overtime-filter-month" ariaLabel="Periode" value={month} onChange={(v) => setMonth(v || "")}
          options={[{ key: "", label: "Semua periode" }, ...recentMonths().map((m) => ({ key: m, label: formatPeriod(m) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="overtime-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={load} what="pengajuan lembur"
        rowTestId={(r) => `overtime-row-${r.id}`} onRowClick={setDetail} filtered={tersaring} onReset={() => { setQ(""); setStatus(""); setMonth(""); }}
        empty={tersaring ? "Tidak ada pengajuan yang cocok." : <EmptyState compact testId="overtime-empty" title="Belum ada pengajuan lembur." text="Karyawan mengajukan dari Profil Saya, atau Anda mengajukannya untuk mereka." />}
        columns={[
          { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <><b>{r.employee_name}</b> {semuaPt && <EntityBadge entityId={r.entity_id} />}</> },
          { key: "date", header: "Tanggal", mobile: "subtitle", render: (r) => formatDate(r.date) },
          { key: "hours", header: "Lama", align: "right", mobile: "amount", render: (r) => <b>{jam(r.hours)}</b> },
          { key: "reason", header: "Alasan", mobile: "field", mobileWrap: true, priority: 1, lebar: 380, render: (r) => <span title={r.reason}>{r.reason || "—"}</span> },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusPengajuan status={r.status} /> },
        ]}
        actions={canManage ? (r) => (r.status === "pending" ? (
          <span className="inline-flex items-center gap-1.5">
            <Button kecil testId={`overtime-approve-${r.id}`} onClick={() => approve(r)}>Setujui</Button>
            <RowMenu label={`Aksi lain lembur ${r.employee_name}`} testId={`overtime-menu-${r.id}`} items={[
              { key: "tolak", label: "Tolak", icon: X, bahaya: true, testId: `overtime-reject-${r.id}`, onClick: () => setRejectTarget(r) }]} />
          </span>
        ) : null) : undefined}
        footer={<PaginationBar {...propHalaman(daftar)}
          exportConfig={{ columns: CSV_LEMBUR, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "lembur" }}
          exportSpec={unduhExcel("hr_overtime", "lembur", [status && ["status", "eq", status]], Boolean(q || month))} testId="overtime-pager" label="pengajuan" />} />

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="overtime-detail" maxWidth="max-w-lg"
        title={detail?.employee_name || "Pengajuan lembur"} subtitle={detail ? `${formatDate(detail.date)}, ${jam(detail.hours)}` : ""}
        badges={detail && <StatusPengajuan status={detail.status} />}
        footer={detail && canManage && detail.status === "pending" ? (
          <>
            <Button jenis="bahaya" testId="overtime-detail-reject" onClick={() => setRejectTarget(detail)}>Tolak</Button>
            <Button jenis="utama" testId="overtime-detail-approve" onClick={() => approve(detail)}>Setujui</Button>
          </>
        ) : null}>
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="overtime-detail-error" />
        {detail && (
          <DaftarFakta rows={[
            { label: "Alasan", value: detail.reason },
            detail.number && { label: "Nomor", value: detail.number },
            { label: "Diajukan", value: formatDate(detail.created_at) },
            detail.approver && { label: "Diputuskan oleh", value: detail.approver },
            detail.reject_reason && { label: detail.status === "cancelled" ? "Alasan dibatalkan" : "Alasan ditolak", value: detail.reject_reason },
          ]} />
        )}
      </DetailPopup>

      <OvertimeCreateModal open={createOpen} onClose={() => setCreateOpen(false)} employees={employees} onSubmit={createOt} />
      <ConfirmModal open={!!rejectTarget} title="Tolak pengajuan lembur" message={`Tolak lembur ${rejectTarget?.employee_name || ""}?`} confirmLabel="Tolak" danger withReason reasonLabel="Alasan penolakan" reasonRequired={false} onConfirm={doReject} onCancel={() => setRejectTarget(null)} testId="overtime-reject-modal" />
    </div>
  );
}
