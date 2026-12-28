import apiErrorText from "../../utils/apiError";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Ban, CalendarDays, Plus, RefreshCw, X } from "lucide-react";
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
import usePagedRows from "../../hooks/usePagedRows";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import PageTabs from "../../components/PageTabs";
import { LEAVE_TYPE_LABEL, REQ_STATUS, recentMonths, curMonth, wibToday, countWorkdays, monthCells, employeeOptions } from "./leaveUtils";
import LeaveRequestFields from "./LeaveRequestFields";
import { DaftarFakta, StatusPengajuan, pilihanStatus } from "./hrShared";
import { can } from "../../config/roles";
import { askConfirm } from "../../services/confirmService";
import { formatDate, formatPeriod } from "../../utils/formatters";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { CSV_CUTI, unduhExcel } from "./hrCsv";

const WEEKDAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"];

const jenisCuti = (r) => LEAVE_TYPE_LABEL[r?.leave_type] || r?.leave_type || "—";
const tanggalCuti = (r) => (r.date_from === r.date_to ? formatDate(r.date_from) : `${formatDate(r.date_from)} – ${formatDate(r.date_to)}`);
/** Sisa cuti tahun itu, dibaca dari saldo yang tersimpan. */
const sisaCuti = (r) => (r?.saldo ? `${r.saldo.remaining} hari` : "Belum ada");

// Modal pengajuan cuti untuk karyawan (HRD).
function LeaveCreateModal({ open, onClose, employees, onSubmit }) {
  const [empId, setEmpId] = useState("");
  const [type, setType] = useState("cuti_tahunan");
  const [from, setFrom] = useState(wibToday());
  const [to, setTo] = useState(wibToday());
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { if (open) { setEmpId(""); setType("cuti_tahunan"); setFrom(wibToday()); setTo(wibToday()); setReason(""); setErr(""); setBusy(false); } }, [open]);
  if (!open) return null;
  const days = countWorkdays(from, to);

  async function submit() {
    if (!empId) { setErr("Pilih karyawan dulu."); return; }
    if (days < 1) { setErr("Rentang tanggal harus mengandung minimal 1 hari kerja."); return; }
    setBusy(true); setErr("");
    try {
      await onSubmit({ employee_id: empId, leave_type: type, date_from: from, date_to: to, reason });
      onClose();
    } catch (e) { setErr(apiErrorText(e, "Gagal mengajukan cuti.")); }
    finally { setBusy(false); }
  }

  // Audit UI 24 Okt (079): modal HR memakai FormModal standar (ikon, deskripsi, kaki terpisah).
  return (
    <FormModal open={open} onClose={onClose} title="Ajukan cuti atau izin untuk karyawan"
      subtitle="Dicatat atas nama karyawan, lalu menunggu persetujuan." icon={CalendarDays}
      testId="leave-create-modal" onSubmit={submit} submitLabel="Ajukan" submitTestId="leave-form-submit"
      busy={busy} error={err}>
        <div className="grid gap-2.5">
          <div className="grid gap-1">
            <label className="field-label">Karyawan <span className="req">*</span></label>
            <KNSelect data-testid="leave-form-employee" value={empId} onValueChange={setEmpId} className="field" placeholder="Pilih karyawan aktif" searchable
              options={employeeOptions(employees)} />
          </div>
          <LeaveRequestFields type={type} from={from} to={to} reason={reason} testPrefix="leave-form" reasonPlaceholder="Opsional"
            onChange={(k, v) => ({ type: setType, from: setFrom, to: setTo, reason: setReason })[k](v)} />
        </div>
    </FormModal>
  );
}

export default function LeaveView({ currentUser, selectedEntity }) {
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const [tab, setTab] = useState("requests");
  const [q, setQ] = useState("");
  const [detail, setDetail] = useState(null);
  const [balances, setBalances] = useState([]);
  const [calendar, setCalendar] = useState({ month: curMonth(), leaves: [] });
  const [employees, setEmployees] = useState([]);
  const [month, setMonth] = useState("");
  const [status, setStatus] = useState("");
  const [calMonth, setCalMonth] = useState(curMonth());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [rejectTarget, setRejectTarget] = useState(null);
  const [cancelTarget, setCancelTarget] = useState(null);

  const canManage = can(currentUser?.permissions, "hr", "manage_attendance");   // Sisir gerbang peran (2026-10-20) — endpoint absensi/cuti/lembur/KPI
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);
  const saring = useMemo(() => ({ ...params, ...(month ? { month } : {}), ...(status ? { status } : {}) }), [params, month, status]);
  const daftar = usePagedList("/hr/leave-requests", { params: saring, search: q, pageSize: 20, enabled: tab === "requests" });
  const loadRequests = daftar.refresh;
  const empName = useMemo(() => Object.fromEntries(employees.map((e) => [e.id, e.name])), [employees]);

  useEffect(() => { loadEmployees(); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => { if (tab === "balance") loadBalances(); }, [tab, selectedEntity]); // eslint-disable-line
  useEffect(() => { if (tab === "calendar") loadCalendar(); }, [tab, calMonth, selectedEntity]); // eslint-disable-line

  async function loadEmployees() {
    try { const r = await axios.get(`${API}/hr/employees`, { params }); setEmployees(Array.isArray(r.data) ? r.data : []); } catch (_) { /* noop */ }
  }
  async function loadBalances() {
    setLoading(true);
    try { const r = await axios.get(`${API}/hr/leave-balances`, { params }); setBalances(Array.isArray(r.data) ? r.data : []); setError(""); }
    catch (e) { setError(apiErrorText(e, "Gagal memuat saldo cuti.")); }
    finally { setLoading(false); }
  }
  async function loadCalendar() {
    setLoading(true);
    try { const r = await axios.get(`${API}/hr/leave-calendar`, { params: { ...params, month: calMonth } }); setCalendar(r.data || { month: calMonth, leaves: [] }); setError(""); }
    catch (e) { setError(apiErrorText(e, "Gagal memuat kalender cuti.")); }
    finally { setLoading(false); }
  }

  async function createLeave(payload) {
    await axios.post(`${API}/hr/leave-requests`, payload);
    setNotice("Pengajuan cuti dibuat."); loadRequests();
  }
  // UAT 24 Okt (audit UI tahap 2) — G5-29: ✓ Setujui dulu langsung POST (✗ Tolak berdialog) → kini dikonfirmasi.
  async function approve(r) {
    const ok = await askConfirm({
      title: `Setujui cuti ${r.employee_name || ""}?`,
      message: [`${jenisCuti(r)}, ${tanggalCuti(r)}, ${r.days} hari kerja.`, `Alasan: ${r.reason || "tidak diisi"}.`,
        r.saldo ? `Sisa cuti ${r.saldo.remaining} hari${r.memotong_cuti ? `, menjadi ${r.saldo.sesudah} hari setelah disetujui` : " (jenis ini tidak memotong cuti)"}.` : "Saldo cuti tahun itu belum ada.",
        "Kehadiran pada tanggal itu ikut diperbarui."].join(" "),
      confirmLabel: "Setujui",
    });
    if (!ok) return;
    try { await axios.post(`${API}/hr/leave-requests/${r.id}/approve`); setNotice("Cuti disetujui."); setError(""); setDetail(null); loadRequests(); }
    catch (e) { setError(apiErrorText(e, "Gagal menyetujui.")); }
  }
  async function doReject(reason) {
    return tutupBilaBerhasil(() => axios.post(`${API}/hr/leave-requests/${rejectTarget.id}/reject`, { reason }), () => {
      setRejectTarget(null); setNotice("Cuti ditolak."); setError(""); setDetail(null); loadRequests();
    }, "Gagal menolak.");
  }
  async function doCancel(reason) {
    return tutupBilaBerhasil(() => axios.post(`${API}/hr/leave-requests/${cancelTarget.id}/cancel`, { reason }), () => {
      setCancelTarget(null); setNotice("Cuti dibatalkan."); setError(""); setDetail(null); loadRequests();
    }, "Gagal membatalkan.");
  }

  const calMonthOpts = recentMonths(15).map((m) => ({ key: m, label: formatPeriod(m) }));
  const statusOpts = pilihanStatus(Object.fromEntries(Object.entries(REQ_STATUS).map(([k, v]) => [k, v.label])), daftar.raw);
  const tersaring = Boolean(q || status || month);
  const resetSaring = () => { setQ(""); setStatus(""); setMonth(""); };
  const saldoCari = useMemo(() => {
    const kata = q.trim().toLowerCase();
    const nama = (b) => empName[b.employee_id] || b.employee_name || "—";
    return balances.filter((b) => !kata || nama(b).toLowerCase().includes(kata)).sort((x, y) => nama(x).localeCompare(nama(y), "id"));
  }, [balances, empName, q]);
  const halSaldo = usePagedRows(saldoCari, { pageSize: 50, testId: "leave-balance-pager" });

  // index leaves per tanggal untuk kalender
  const leavesByDate = useMemo(() => {
    const map = {};
    (calendar.leaves || []).forEach((lv) => {
      (lv.work_dates || []).forEach((d) => { (map[d] = map[d] || []).push(lv); });
    });
    return map;
  }, [calendar]);

  const TABS = [
    { id: "requests", label: "Pengajuan" },
    { id: "calendar", label: "Kalender" },
    { id: "balance", label: "Saldo Cuti" },
  ];
  const muatUlang = () => { if (tab === "requests") loadRequests(); else if (tab === "calendar") loadCalendar(); else loadBalances(); };
  const tombol = (
    <>
      <IconButton icon={RefreshCw} label="Muat ulang" testId="leave-refresh" onClick={muatUlang} />
      {canManage && <Button jenis="utama" icon={Plus} testId="leave-create-button" onClick={() => setCreateOpen(true)}>Ajukan untuk karyawan</Button>}
    </>
  );
  const aksi = (r) => {
    if (!canManage) return null;
    if (r.status === "pending") return (
      <span className="inline-flex items-center gap-1.5">
        <Button kecil testId={`leave-approve-${r.id}`} onClick={() => approve(r)}>Setujui</Button>
        <RowMenu label={`Aksi lain cuti ${r.employee_name}`} testId={`leave-menu-${r.id}`} items={[
          { key: "tolak", label: "Tolak", icon: X, bahaya: true, testId: `leave-reject-${r.id}`, onClick: () => setRejectTarget(r) }]} />
      </span>
    );
    if (r.status === "approved") return (
      <RowMenu label={`Aksi cuti ${r.employee_name}`} testId={`leave-menu-${r.id}`} items={[
        { key: "batal", label: "Batalkan cuti", icon: Ban, bahaya: true, testId: `leave-cancel-${r.id}`, onClick: () => setCancelTarget(r) }]} />
    );
    return null;
  };

  return (
    <div data-testid="leave-view">
      <ErrorNotice message={detail ? "" : error} onRetry={muatUlang} onDismiss={() => setError("")} testId="leave-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="leave-notice" />
      <PageTabs testId="leave-tabs" value={tab} onChange={setTab} ariaLabel="Cuti & Izin" className="mb-3"
        tabs={TABS.map((t) => ({ key: t.id, label: t.label, testId: `leave-tab-${t.id}` }))} />

      {tab === "requests" && (
        <>
          <ListToolbar testId="leave-bilah" count={daftar.raw ? `${daftar.total} pengajuan` : null} actions={tombol}>
            <SearchInput testId="leave-search" value={q} onChange={setQ} placeholder="Cari karyawan atau alasan" />
            <FilterSelect testId="leave-filter-status" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")} options={statusOpts} />
            <FilterSelect testId="leave-filter-month" ariaLabel="Periode" value={month} onChange={(v) => setMonth(v || "")}
              options={[{ key: "", label: "Semua periode" }, ...recentMonths().map((m) => ({ key: m, label: formatPeriod(m) }))]} />
          </ListToolbar>
          <ResponsiveTable testId="leave-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={loadRequests} what="pengajuan cuti"
            rowTestId={(r) => `leave-row-${r.id}`} onRowClick={setDetail} filtered={tersaring} onReset={resetSaring}
            empty={tersaring ? "Tidak ada pengajuan yang cocok." : <EmptyState compact testId="leave-empty" title="Belum ada pengajuan cuti atau izin." text="Karyawan mengajukan dari Profil Saya, atau Anda mengajukannya untuk mereka." />}
            columns={[
              { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <><b>{r.employee_name}</b> {semuaPt && <EntityBadge entityId={r.entity_id} />}</> },
              { key: "leave_type", header: "Jenis", mobile: "subtitle", render: jenisCuti },
              { key: "tanggal", header: "Tanggal", mobile: "field", mobileWrap: true, priority: 0, render: tanggalCuti },
              { key: "days", header: "Hari kerja", align: "right", mobile: "amount", render: (r) => <>{r.days}<span className="md:hidden"> hari</span></> },
              { key: "reason", header: "Alasan", mobile: "field", mobileWrap: true, priority: 1, lebar: 240, render: (r) => <span title={r.reason}>{r.reason || "—"}</span> },
              { key: "saldo", header: "Sisa cuti", align: "right", mobile: "field", priority: 2, render: (r) => <span data-testid={`leave-sisa-${r.id}`}>{sisaCuti(r)}</span> },
              { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusPengajuan status={r.status} /> },
            ]}
            actions={canManage ? aksi : undefined}
            footer={<PaginationBar {...propHalaman(daftar)}
              exportConfig={{ columns: CSV_CUTI, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "cuti-izin" }}
              exportSpec={unduhExcel("hr_leave_requests", "cuti-izin", [status && ["status", "eq", status]], Boolean(q || month))} testId="leave-pager" label="pengajuan" />} />
        </>
      )}

      {tab === "calendar" && (
        <div data-testid="leave-calendar">
          <ListToolbar testId="leave-calendar-bilah" count="Cuti dan izin yang sudah disetujui" actions={tombol}>
            <FilterSelect testId="leave-calendar-month" ariaLabel="Bulan" value={calMonth} onChange={(v) => setCalMonth(v || curMonth())} options={calMonthOpts} />
          </ListToolbar>
          {/* Lebar penuh: kisi bulan. Layar sempit: daftar per tanggal, supaya namanya terbaca. */}
          <div className="section-card section-pad hidden md:block">
            <div className="mb-1 grid grid-cols-7 gap-1">
              {WEEKDAYS.map((w) => <div key={w} className="text-center text-fs-12 font-semibold text-kn-text-2">{w}</div>)}
            </div>
            <div className="grid grid-cols-7 gap-1">
              {monthCells(calMonth).map((d, i) => (
                <div key={d || `kosong-${i}`} className={`min-h-[72px] rounded-md border p-1 ${d ? "border-kn-divider bg-white" : "border-transparent"}`}>
                  {d && <p className="mb-0.5 text-fs-12 text-kn-text-2">{Number(d.slice(-2))}</p>}
                  {(leavesByDate[d] || []).slice(0, 3).map((lv) => (
                    <div key={lv.id + d} title={`${lv.employee_name}, ${jenisCuti(lv)}`}
                      className={`mb-0.5 truncate rounded px-1 py-0.5 text-fs-12 leading-tight text-kn-text ${String(lv.leave_type || "").startsWith("cuti") ? "bg-kn-action-soft" : "bg-kn-warning-soft"}`}>{lv.employee_name}</div>
                  ))}
                  {(leavesByDate[d] || []).length > 3 && (
                    <p className="text-fs-12 text-kn-text-2" title={leavesByDate[d].slice(3).map((lv) => lv.employee_name).join(", ")}>+{leavesByDate[d].length - 3} orang</p>)}
                </div>
              ))}
            </div>
          </div>
          <ul className="section-card section-pad divide-y divide-kn-divider md:hidden" data-testid="leave-calendar-daftar">
            {Object.keys(leavesByDate).filter((d) => d.startsWith(calMonth)).sort().map((d) => (
              <li key={d} className="py-2 text-fs-14">
                <p className="font-semibold">{formatDate(d)}</p>
                {leavesByDate[d].map((lv) => <p key={lv.id} className="text-kn-text-2">{lv.employee_name}, {jenisCuti(lv)}</p>)}
              </li>
            ))}
          </ul>
          {loading ? <p className="mt-2 text-fs-13 text-kn-text-2">Memuat kalender…</p>
            : !Object.keys(leavesByDate).some((d) => d.startsWith(calMonth)) && (
              <div className="mt-3"><EmptyState compact testId="leave-calendar-empty" title={`Tidak ada cuti atau izin yang disetujui pada ${formatPeriod(calMonth)}.`} /></div>)}
        </div>
      )}

      {tab === "balance" && (
        <div data-testid="leave-balance-tab">
          <ListToolbar testId="leave-balance-bilah" count={loading ? null : `${saldoCari.length} karyawan`} actions={tombol}>
            <SearchInput testId="leave-balance-search" value={q} onChange={setQ} placeholder="Cari karyawan" />
          </ListToolbar>
          <ResponsiveTable testId="leave-balance-table" rows={halSaldo.pageRows} loading={loading} what="saldo cuti" rowTestId={(b) => `leave-balance-row-${b.employee_id}`}
            filtered={Boolean(q)} onReset={() => setQ("")} footer={halSaldo.pager}
            empty={q ? "Tidak ada karyawan yang cocok." : <EmptyState compact testId="leave-balance-empty" title="Belum ada saldo cuti." text="Saldo terisi saat karyawan pertama kali mengajukan cuti." />}
            columns={[
              { key: "employee_id", header: "Karyawan", mobile: "title", render: (b) => <><b>{empName[b.employee_id] || b.employee_name || "—"}</b> {semuaPt && <EntityBadge entityId={b.entity_id} />}</> },
              { key: "entitlement", header: "Jatah (hari)", align: "right", mobile: "field" },
              // Angka 0 netral; hanya "Menunggu" yang berisi ditandai.
              { key: "used", header: "Terpakai (hari)", align: "right", mobile: "field", render: (b) => <span data-testid={`leave-balance-used-${b.employee_id}`} className={Number(b.used) > 0 ? "" : "text-kn-text-2"}>{b.used}</span> },
              { key: "pending", header: "Menunggu (hari)", align: "right", mobile: "field", render: (b) => <span data-testid={`leave-balance-pending-${b.employee_id}`} className={Number(b.pending) > 0 ? "font-semibold text-kn-warning-text" : "text-kn-text-2"}>{b.pending}</span> },
              { key: "remaining", header: "Sisa (hari)", align: "right", mobile: "amount", render: (b) => <b data-testid={`leave-balance-remaining-${b.employee_id}`} className={Number(b.remaining) > 0 ? "" : "text-kn-text-2"}>{b.remaining}</b> },
            ]} />
        </div>
      )}

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="leave-detail" maxWidth="max-w-lg"
        title={detail?.employee_name || "Pengajuan cuti"} subtitle={detail ? `${jenisCuti(detail)}, ${tanggalCuti(detail)}` : ""}
        badges={detail && <StatusPengajuan status={detail.status} />}
        footer={detail && canManage && detail.status === "pending" ? (
          <>
            <Button jenis="bahaya" testId="leave-detail-reject" onClick={() => setRejectTarget(detail)}>Tolak</Button>
            <Button jenis="utama" testId="leave-detail-approve" onClick={() => approve(detail)}>Setujui</Button>
          </>
        ) : null}>
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="leave-detail-error" />
        {detail && (
          <DaftarFakta rows={[
            { label: "Hari kerja", value: `${detail.days} hari` },
            { label: "Alasan", value: detail.reason, testId: "leave-detail-reason" },
            { label: "Sisa cuti", value: detail.saldo ? `${detail.saldo.remaining} dari ${detail.saldo.entitlement} hari (${detail.saldo.year})` : "Belum ada saldo cuti", testId: "leave-detail-saldo" },
            detail.status === "pending" && detail.saldo && { label: "Sisa setelah disetujui", value: detail.memotong_cuti ? `${detail.saldo.sesudah} hari` : "Tetap, jenis ini tidak memotong cuti" },
            detail.number && { label: "Nomor", value: detail.number },
            { label: "Diajukan", value: formatDate(detail.created_at) },
            detail.approver && { label: "Diputuskan oleh", value: detail.approver },
            detail.reject_reason && { label: detail.status === "cancelled" ? "Alasan dibatalkan" : "Alasan ditolak", value: detail.reject_reason },
            detail.cancel_reason && { label: "Alasan dibatalkan", value: detail.cancel_reason },
          ]} />
        )}
      </DetailPopup>

      <LeaveCreateModal open={createOpen} onClose={() => setCreateOpen(false)} employees={employees} onSubmit={createLeave} />
      <ConfirmModal open={!!rejectTarget} title="Tolak pengajuan cuti" message={`Tolak cuti ${rejectTarget?.employee_name || ""}?`} confirmLabel="Tolak" danger withReason reasonLabel="Alasan penolakan" reasonRequired={false} onConfirm={doReject} onCancel={() => setRejectTarget(null)} testId="leave-reject-modal" />
      {/* G5-29: tombol tutup "Kembali" vs eksekusi "Batalkan cuti" (dulu "Batal" vs "Batalkan" mudah tertukar); alasan wajib. */}
      <ConfirmModal open={!!cancelTarget} title={`Batalkan cuti ${cancelTarget?.employee_name || ""}?`} message={`${cancelTarget ? `${formatDate(cancelTarget.date_from)} – ${formatDate(cancelTarget.date_to)}. ` : ""}Cuti yang sudah disetujui akan dibatalkan; saldo & status absensi terkait dikembalikan.`} confirmLabel="Batalkan cuti" cancelLabel="Kembali" danger withReason reasonLabel="Alasan pembatalan" reasonRequired onConfirm={doCancel} onCancel={() => setCancelTarget(null)} testId="leave-cancel-modal" />
    </div>
  );
}
