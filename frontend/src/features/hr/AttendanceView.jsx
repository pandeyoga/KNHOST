import KNDatePicker from "@/components/KNDatePicker";
import apiErrorText from "../../utils/apiError";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNMonthPicker from "@/components/KNMonthPicker";
import KNTimePicker from "@/components/KNTimePicker";
import { AlertTriangle, CheckCircle2, Clock, Plus, RefreshCw, Upload, UserX } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip, ListToolbar, MetricRow, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import usePagedRows from "../../hooks/usePagedRows";
import { formatDate, formatPeriod } from "../../utils/formatters";
import { DaftarFakta, StatusKehadiran, pilihanStatus } from "./hrShared";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import PageTabs from "../../components/PageTabs";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import { Bagian, Kotak } from "../../components/Kotak";
import { can } from "../../config/roles";
import { CSV_KEHADIRAN, unduhExcel } from "./hrCsv";

// UAT 24 Okt (audit UI tahap 2) — G5-31: istilah Indonesia ("Perlu ditinjau", "Alpa"; dulu "Perlu Review"/"Alpha").
export const STATUS_PILL = {
  hadir: { cls: "pill-success", label: "Hadir" },
  telat: { cls: "pill-warning", label: "Telat" },
  flagged: { cls: "pill-danger", label: "Perlu ditinjau" },
  izin: { cls: "pill-info", label: "Izin" },
  cuti: { cls: "pill-info", label: "Cuti" },
  alpha: { cls: "pill-danger", label: "Alpa" },
  libur: { cls: "pill-muted", label: "Libur" },
};
const METHOD_LABEL = { geo: "GPS", fingerprint: "Sidik jari", manual: "Manual", leave: "Cuti disetujui" };
const SARING_STATUS = { hadir: "Hadir", telat: "Telat", flagged: "Perlu ditinjau", izin: "Izin", cuti: "Cuti", alpha: "Alpa", libur: "Libur" };
// UAT 24 Okt (audit UI tahap 2) — G5-04: placeholder multi-baris harus ekspresi JS; string atribut JSX
// menampilkan "\n" mentah.
const CSV_PLACEHOLDER = "user_id,timestamp\n1001,2026-05-04 08:01:00\n1001,2026-05-04 17:05:00";
const STATUS_OPTS = ["hadir", "telat", "izin", "cuti", "alpha", "libur"].map((v) => ({ value: v, label: STATUS_PILL[v]?.label || v }));

export const fmtTime = (iso) => (iso && iso.length >= 16 ? iso.slice(11, 16) : "—");
export const fmtMin = (m) => {
  m = Number(m) || 0;
  if (m <= 0) return "—";
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}j ${m % 60 ? `${m % 60}m` : ""}`.trim();
};
const todayStr = () => new Date(Date.now() + 7 * 3600 * 1000).toISOString().slice(0, 10);
const monthStr = () => new Date(Date.now() + 7 * 3600 * 1000).toISOString().slice(0, 7);

export default function AttendanceView({ currentUser, selectedEntity }) {
  const [tab, setTab] = useState("harian");
  const canManage = can(currentUser?.permissions, "hr", "manage_attendance");   // Sisir gerbang peran (2026-10-20) — endpoint absensi/cuti/lembur/KPI
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // daily
  const [date, setDate] = useState(todayStr());
  const [statusFilter, setStatusFilter] = useState("");
  const [cari, setCari] = useState("");
  const [lihatBelum, setLihatBelum] = useState(false);
  const [detail, setDetail] = useState(null);
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const saring = useMemo(() => ({ ...params, date_from: date, date_to: date, belum_absen: 1, ...(statusFilter ? { status: statusFilter } : {}) }), [params, date, statusFilter]);
  const harian = usePagedList("/hr/attendance", { params: saring, search: cari, pageSize: 50, enabled: tab === "harian" });
  const loadDaily = harian.refresh;
  const belum = harian.raw?.belum_absen;
  const [approveTarget, setApproveTarget] = useState(null);

  // recap
  const [month, setMonth] = useState(monthStr());
  const [recap, setRecap] = useState(null);
  const [loadingRecap, setLoadingRecap] = useState(false);

  // employees (for manual)
  const [employees, setEmployees] = useState([]);
  const [showManual, setShowManual] = useState(false);
  const [manual, setManual] = useState({ employee_id: "", date: todayStr(), clock_in: "", clock_out: "", status: "hadir", note: "" });
  const [savingManual, setSavingManual] = useState(false);
  const [manualErr, setManualErr] = useState("");

  // import
  const [csvText, setCsvText] = useState("");
  const [fileName, setFileName] = useState("");
  const [devices, setDevices] = useState([]);
  const [deviceId, setDeviceId] = useState("");
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [importErr, setImportErr] = useState("");

  useEffect(() => { axios.get(`${API}/hr/employees`, { params }).then((r) => setEmployees(Array.isArray(r.data) ? r.data : [])).catch(() => {}); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => { if (tab === "rekap") loadRecap(); }, [tab, month, selectedEntity]); // eslint-disable-line
  useEffect(() => { if (tab === "import") axios.get(`${API}/hr/devices`, { params }).then((r) => setDevices(Array.isArray(r.data) ? r.data : [])).catch(() => {}); }, [tab, selectedEntity]); // eslint-disable-line

  async function loadRecap() {
    setLoadingRecap(true);
    try {
      const r = await axios.get(`${API}/hr/attendance/recap`, { params: { ...params, month } });
      setRecap(r.data || null); setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat rekap.")); }
    finally { setLoadingRecap(false); }
  }

  async function approve(rec) {
    try {
      await axios.patch(`${API}/hr/attendance/${rec.id}`, { data: { approved: true, status: "hadir" }, dari: rec.updated_at });
      setNotice(`Absen ${rec.employee_name} disetujui.`); setApproveTarget(null); setDetail(null); loadDaily();
      return { ok: true };
    } catch (e) {
      const error = apiErrorText(e, "Gagal menyetujui absen.");
      if (e?.response?.status === 409) { setApproveTarget(null); setDetail(null); await loadDaily(); setError(error); }   // sudah diubah orang lain
      return { ok: false, error };
    }
  }

  // UAT 24 Okt (audit UI tahap 2) — G5-31: galat validasi/simpan input manual & impor tampil DI DEKAT form
  // (dulu banner galat global dengan "Coba lagi" yang malah memuat ulang data harian).
  async function submitManual() {
    if (!manual.employee_id) { setManualErr("Pilih karyawan dulu."); return; }
    if (!manual.date) { setManualErr("Isi tanggal dulu."); return; }
    setSavingManual(true); setManualErr("");
    try {
      await axios.post(`${API}/hr/attendance/manual`, manual);
      setNotice("Absen manual tersimpan."); setShowManual(false);
      setManual({ employee_id: "", date: todayStr(), clock_in: "", clock_out: "", status: "hadir", note: "" });
      if (manual.date === date) loadDaily();
    } catch (e) { setManualErr(apiErrorText(e, "Gagal menyimpan absen manual.")); }
    finally { setSavingManual(false); }
  }

  function handleFile(e) {
    const f = e.target.files?.[0]; if (!f) return;
    const r = new FileReader();
    r.onload = () => { setCsvText(String(r.result || "")); setImportResult(null); setImportErr(""); };
    r.readAsText(f); setFileName(f.name);
  }
  async function runImport() {
    if (!csvText.trim()) { setImportErr("Pilih berkas CSV atau tempel data terlebih dahulu."); return; }
    setImporting(true); setImportResult(null); setImportErr("");
    try {
      const body = { csv_text: csvText, device_id: deviceId || "" };
      if (selectedEntity && selectedEntity !== "all") body.entity_id = selectedEntity;
      const r = await axios.post(`${API}/hr/attendance/import`, body);
      setImportResult(r.data); setNotice(`Impor selesai: ${r.data.imported || 0} kehadiran.`);
    } catch (e) { setImportErr(apiErrorText(e, "Gagal mengimpor CSV.")); }
    finally { setImporting(false); }
  }

  const jumlah = harian.raw?.counts || {};
  const angka = (v) => (harian.raw ? String(v || 0) : "—");
  const saringKartu = (v) => ({ onClick: () => setStatusFilter((s) => (s === v ? "" : v)), active: statusFilter === v });
  const tersaring = Boolean(cari || statusFilter);
  const catatManual = (employeeId = "") => { setShowManual(true); setManualErr(""); setManual((m) => ({ ...m, date, ...(employeeId ? { employee_id: employeeId } : {}) })); };
  const [cariRekap, setCariRekap] = useState("");
  const barisRekap = useMemo(() => {
    const kata = cariRekap.trim().toLowerCase();
    return (recap?.rows || []).filter((r) => !kata || `${r.employee_name} ${r.code || ""} ${r.department_name || ""}`.toLowerCase().includes(kata));
  }, [recap, cariRekap]);
  const halRekap = usePagedRows(barisRekap, { pageSize: 50, testId: "recap-pager" });
  // Hanya karyawan aktif yang bisa diberi absen manual (karyawan keluar/nonaktif tidak ditawarkan).
  const empOpts = employees.filter((e) => (e.status || "active") === "active")
    .map((e) => ({ value: e.id, label: e.code ? `${e.name} (${e.code})` : e.name }));
  const closeManual = () => { if (!savingManual) { setShowManual(false); setManualErr(""); } };
  const lbl = "field-label";

  return (
    <div data-testid="attendance-view">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="attendance-notice" />
      <ErrorNotice message={error} onRetry={tab === "rekap" ? loadRecap : loadDaily} onDismiss={() => setError("")} testId="attendance-error" />
      <PageTabs testId="attendance-tabs" value={tab} onChange={setTab} ariaLabel="Presensi" className="mb-3"
        tabs={[
          { key: "harian", label: "Kehadiran Harian", testId: "attendance-tab-harian" },
          { key: "rekap", label: "Rekap Periode", testId: "attendance-tab-rekap" },
          { key: "import", label: "Impor Sidik Jari", testId: "attendance-tab-import", hidden: !canManage },
        ]} />

      {tab === "harian" && (
        <>
          {/* Yang belum absen disebut paling atas: namanya langsung terbaca, daftar lengkapnya satu klik. */}
          {belum?.total > 0 && (
            <div className="notice-bar warning mb-3" data-testid="attendance-belum">
              <span><b>{belum.total} karyawan belum absen{date === todayStr() ? " hari ini" : ` pada ${formatDate(date)}`}:</b> {belum.items.slice(0, 5).map((e) => e.employee_name).join(", ")}{belum.total > 5 ? `, dan ${belum.total - 5} lainnya` : ""}.</span>
              <Button jenis="teks" testId="attendance-belum-buka" onClick={() => setLihatBelum(true)}>Lihat daftar</Button>
            </div>
          )}
          <div className="mb-3"><MetricRow testId="attendance-stats" items={[
            { label: "Belum absen", icon: UserX, value: belum ? String(belum.total) : "—", onClick: () => setLihatBelum(true), testId: "attendance-stat-belum", hint: belum?.libur ? `Libur: ${belum.libur}` : undefined },
            { label: "Hadir", icon: CheckCircle2, value: angka(jumlah.hadir), testId: "attendance-stat-hadir", ...saringKartu("hadir") },
            { label: "Telat", icon: Clock, value: angka(jumlah.telat), testId: "attendance-stat-telat", ...saringKartu("telat") },
            { label: "Perlu ditinjau", icon: AlertTriangle, value: angka(jumlah.flagged), testId: "attendance-stat-flagged", ...saringKartu("flagged") },
          ]} /></div>
          <ListToolbar testId="attendance-bilah" count={harian.raw ? `${harian.total} kehadiran` : null} actions={(
            <>
              <IconButton icon={RefreshCw} label="Muat ulang" testId="attendance-refresh" onClick={loadDaily} />
              {canManage && <Button jenis="utama" icon={Plus} testId="attendance-manual-button" onClick={() => catatManual()}>Input absen manual</Button>}
            </>
          )}>
            <div className="w-[180px]"><KNDatePicker data-testid="attendance-date" value={date} onChange={(v) => setDate(v || date)} clearable={false} /></div>
            <SearchInput testId="attendance-search" value={cari} onChange={setCari} placeholder="Cari karyawan atau shift" />
            <FilterSelect testId="attendance-status-filter" ariaLabel="Status" value={statusFilter} onChange={(v) => setStatusFilter(v || "")} options={pilihanStatus(SARING_STATUS, harian.raw)} />
          </ListToolbar>
          {/* UAT 24 Okt (audit UI tahap 2) — G5-31: input manual sebagai pop-up standar berlabel (dulu 5 isian
              tanpa label menempel di kartu filter, tanggal/jam terpotong, tanpa Batal). */}
          <FormModal open={showManual && canManage} onClose={closeManual} title="Input absen manual"
            subtitle="Untuk karyawan yang tidak terekam GPS atau mesin sidik jari." icon={Clock} size="sm"
            testId="attendance-manual-panel" submitTestId="manual-save" onSubmit={submitManual} submitLabel="Simpan absen"
            busy={savingManual} error={manualErr} submitDisabled={!manual.employee_id || !manual.date}>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2"><label className={lbl}>Karyawan *</label>
                <KNSelect data-testid="manual-employee" value={manual.employee_id} onValueChange={(v) => { setManual((m) => ({ ...m, employee_id: v })); setManualErr(""); }} className="field" placeholder="Pilih karyawan aktif" searchable options={empOpts} /></div>
              <div><label className={lbl}>Tanggal *</label>
                <KNDatePicker data-testid="manual-date" value={manual.date} onChange={(v) => setManual((m) => ({ ...m, date: v }))} /></div>
              <div><label className={lbl}>Status *</label>
                <KNSelect data-testid="manual-status" value={manual.status} onValueChange={(v) => setManual((m) => ({ ...m, status: v }))} className="field" options={STATUS_OPTS} /></div>
              <div><label className={lbl}>Jam masuk (opsional)</label>
                <KNTimePicker data-testid="manual-in" placeholder="Pilih jam" value={manual.clock_in} onChange={(v) => setManual((m) => ({ ...m, clock_in: v }))} /></div>
              <div><label className={lbl}>Jam keluar (opsional)</label>
                <KNTimePicker data-testid="manual-out" placeholder="Pilih jam" value={manual.clock_out} onChange={(v) => setManual((m) => ({ ...m, clock_out: v }))} /></div>
            </div>
          </FormModal>

          <ResponsiveTable testId="attendance-table" rows={harian.items} loading={harian.loading} error={harian.error} onRetry={loadDaily} what="kehadiran"
            rowTestId={(r) => `attendance-row-${r.id}`} onRowClick={setDetail} filtered={tersaring} onReset={() => { setCari(""); setStatusFilter(""); }}
            empty={tersaring ? "Tidak ada kehadiran yang cocok." : <EmptyState compact testId="attendance-empty" title={`Belum ada kehadiran pada ${formatDate(date)}.`} text={belum?.libur ? `Hari itu libur: ${belum.libur}. Pilih tanggal lain, atau catat absen manual.` : "Pilih tanggal lain, atau catat absen manual."} />}
            columns={[
              { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <><b>{r.employee_name}</b> {semuaPt && <EntityBadge entityId={r.entity_id} />}</> },
              { key: "employee_code", header: "Kode", priority: 5 },
              { key: "shift_name", header: "Shift", mobile: "subtitle" },
              { key: "clock_in", header: "Masuk", mobile: "field", render: (r) => fmtTime(r.clock_in) },
              { key: "clock_out", header: "Keluar", mobile: "field", priority: 1, render: (r) => fmtTime(r.clock_out) },
              { key: "late_min", header: "Telat", align: "right", mobile: "field", priority: 2, render: (r) => <span className={r.late_min > 0 ? "text-kn-warning-text" : "text-kn-text-2"}>{fmtMin(r.late_min)}</span> },
              { key: "work_min", header: "Lama kerja", align: "right", mobile: "field", priority: 3, render: (r) => fmtMin(r.work_min) },
              { key: "method", header: "Cara absen", priority: 4, render: (r) => METHOD_LABEL[r.method] || r.method },
              { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusKehadiran status={r.status} testId={`attendance-status-${r.id}`} /> },
            ]}
            actions={canManage ? (r) => (r.status === "flagged"
              ? <Button kecil testId={`approve-attendance-${r.id}`} onClick={() => setApproveTarget(r)}>Setujui</Button> : null) : undefined}
            footer={<PaginationBar {...propHalaman(harian)}
              exportConfig={{ columns: CSV_KEHADIRAN, rows: harian.items, fetchAll: harian.fetchAll, filename: "kehadiran" }}
              exportSpec={unduhExcel("hr_attendance", "kehadiran", [["date", "eq", date], statusFilter && ["status", "eq", statusFilter]], Boolean(cari))} testId="attendance-pager" label="kehadiran" />} />

          <DetailPopup open={lihatBelum} onClose={() => setLihatBelum(false)} testId="attendance-belum-daftar" maxWidth="max-w-xl"
            title={`Belum absen, ${formatDate(date)}`} subtitle={belum?.cuti ? `${belum.cuti} karyawan yang sedang cuti atau izin tidak dihitung.` : "Karyawan aktif yang hari itu masuk kerja tetapi belum tercatat."}>
            <ResponsiveTable testId="attendance-belum-table" rows={belum?.items || []} rowKey="employee_id" rowTestId={(r) => `attendance-belum-${r.employee_id}`}
              empty={belum?.libur ? `Hari itu libur: ${belum.libur}.` : "Semua karyawan yang masuk kerja hari itu sudah absen."}
              columns={[
                { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <><b>{r.employee_name}</b> {semuaPt && <EntityBadge entityId={r.entity_id} />}</> },
                { key: "employee_code", header: "Kode", mobile: "subtitle" },
              ]}
              actions={canManage ? (r) => <Button kecil testId={`attendance-belum-catat-${r.employee_id}`} onClick={() => { setLihatBelum(false); catatManual(r.employee_id); }}>Catat absen</Button> : undefined} />
          </DetailPopup>

          <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="attendance-detail" maxWidth="max-w-lg"
            title={detail?.employee_name || "Kehadiran"} subtitle={detail ? `${formatDate(detail.date)}, ${detail.shift_name || "tanpa shift"}` : ""}
            badges={detail && <StatusKehadiran status={detail.status} />}
            footer={detail && canManage && detail.status === "flagged" ? <Button jenis="utama" testId="attendance-detail-approve" onClick={() => setApproveTarget(detail)}>Setujui</Button> : null}>
            {detail && (
              <DaftarFakta rows={[
                { label: "Jam masuk", value: fmtTime(detail.clock_in) },
                { label: "Jam keluar", value: fmtTime(detail.clock_out) },
                { label: "Telat", value: fmtMin(detail.late_min) },
                { label: "Lama kerja", value: fmtMin(detail.work_min) },
                { label: "Lembur", value: fmtMin(detail.overtime_min) },
                { label: "Cara absen", value: METHOD_LABEL[detail.method] || detail.method },
                detail.geo?.geofence_name && { label: "Lokasi", value: `${detail.geo.geofence_name}${detail.geo.distance_m != null ? `, ${Math.round(detail.geo.distance_m)} m dari titiknya` : ""}` },
                { label: "Catatan", value: detail.note },
              ]} />
            )}
          </DetailPopup>
        </>
      )}

      {tab === "rekap" && (
        <>
          <ListToolbar testId="recap-bilah" count={loadingRecap ? null : (
            <span data-testid="recap-stats">{recap?.totals?.employees ?? 0} karyawan, {recap?.totals?.present_days ?? 0} hari hadir, {recap?.totals?.late_days ?? 0} hari telat, lembur {fmtMin(recap?.totals?.total_overtime_min)}</span>)}
            actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="recap-refresh" onClick={loadRecap} />}>
            <div className="w-[190px]"><KNMonthPicker data-testid="recap-month" value={month} onChange={setMonth} /></div>
            <SearchInput testId="recap-search" value={cariRekap} onChange={setCariRekap} placeholder="Cari nama, kode, atau departemen" />
          </ListToolbar>
          <ResponsiveTable testId="recap-table" rows={halRekap.pageRows} rowKey="employee_id" loading={loadingRecap} what="rekap kehadiran"
            rowTestId={(r) => `recap-row-${r.employee_id}`} filtered={Boolean(cariRekap)} onReset={() => setCariRekap("")} footer={halRekap.pager}
            empty={cariRekap ? "Tidak ada karyawan yang cocok." : <EmptyState compact testId="recap-empty" title={`Belum ada kehadiran pada ${formatPeriod(month)}.`} text="Pilih bulan lain." />}
            columns={[
              { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <b>{r.employee_name}</b> },
              { key: "code", header: "Kode", mobile: "subtitle" },
              { key: "department_name", header: "Departemen", priority: 5 },
              { key: "present_days", header: "Hadir (hari)", align: "right", mobile: "amount" },
              { key: "late_days", header: "Telat (hari)", align: "right", mobile: "field", priority: 1, render: (r) => <span className={r.late_days ? "text-kn-warning-text" : "text-kn-text-2"}>{r.late_days}</span> },
              { key: "flagged_days", header: "Perlu ditinjau (hari)", align: "right", mobile: "field", priority: 2, render: (r) => <span className={r.flagged_days ? "text-kn-danger-text" : "text-kn-text-2"}>{r.flagged_days}</span> },
              { key: "total_overtime_min", header: "Lembur", align: "right", mobile: "field", priority: 3, render: (r) => fmtMin(r.total_overtime_min) },
            ]} />
        </>
      )}

      {tab === "import" && canManage && (
        <div className="grid max-w-3xl gap-3">
          <Kotak kelasIsi="grid gap-3">
            <div>
              <span className={lbl}>Berkas CSV dari mesin sidik jari</span>
              {/* G5-31: input berkas bawaan ("Choose File") disembunyikan; tombol berlabel Indonesia. */}
              <div className="flex flex-wrap items-center gap-2">
                <label className="secondary-button inline-flex cursor-pointer items-center gap-1.5" data-testid="import-file-button">
                  <Upload size={14} aria-hidden="true" /> Pilih berkas CSV
                  <input data-testid="import-file" type="file" accept=".csv,text/csv" onChange={handleFile} className="sr-only" />
                </label>
                <span className="text-fs-13 text-kn-text-2">{fileName || "Belum ada berkas dipilih."}</span>
                <HelpTip label="Bentuk berkas" testId="import-bantuan" text="Dua kolom: user_id (nomor karyawan di mesin, sama dengan ID mesin sidik jari di data karyawan) dan timestamp (YYYY-MM-DD HH:MM:SS). Beberapa kali pindai sehari digabung: masuk = pindai pertama, keluar = pindai terakhir. Aman diimpor ulang, data yang sama tidak digandakan." />
              </div>
            </div>
            <div>
              <label className={lbl} htmlFor="import-csv">Atau tempel isinya</label>
              <textarea id="import-csv" data-testid="import-textarea" value={csvText} onChange={(e) => { setCsvText(e.target.value); setImportResult(null); setImportErr(""); }} rows="6" className="field font-mono text-fs-13" placeholder={CSV_PLACEHOLDER} />
            </div>
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[200px] flex-1"><label className={lbl}>Perangkat (opsional)</label>
                <KNSelect data-testid="import-device" value={deviceId} onValueChange={setDeviceId} className="field" placeholder="Tanpa perangkat"
                  options={[{ value: "", label: "Tanpa perangkat" }, ...devices.map((d) => ({ value: d.id, label: d.name }))]} /></div>
              <Button jenis="utama" icon={Upload} testId="import-run" sibuk={importing} disabled={!csvText.trim()} onClick={runImport}
                title={!csvText.trim() ? "Pilih berkas CSV atau tempel isinya dulu" : undefined}>Impor</Button>
            </div>
            {importErr && <p data-testid="import-error" className="rounded-md border border-kn-danger-text bg-kn-danger-soft px-2.5 py-1.5 text-fs-13 font-semibold text-kn-danger-text">{importErr}</p>}
          </Kotak>
          {importResult && (
            <Bagian judul="Hasil impor" testId="import-result">
              <p className="mb-2 text-fs-14 font-semibold" data-testid="import-stats">{importResult.imported || 0} kehadiran tercatat, {importResult.skipped_rows || 0} baris dilewati.</p>
              {importResult.message && <p className="mb-2 text-fs-13 text-kn-warning-text">{importResult.message}</p>}
              <ResponsiveTable testId="import-hasil" rows={importResult.records || []} rowKey={(r) => `${r.employee_id || r.employee_name}-${r.date}`} empty="Tidak ada kehadiran yang terbentuk dari berkas ini."
                columns={[
                  { key: "employee_name", header: "Karyawan", mobile: "title" },
                  { key: "date", header: "Tanggal", mobile: "subtitle", render: (r) => formatDate(r.date) },
                  { key: "punches", header: "Jumlah pindai", align: "right", mobile: "amount" },
                  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusKehadiran status={r.status} /> },
                ]} />
            </Bagian>
          )}
        </div>
      )}

      <ConfirmModal open={!!approveTarget} title={`Setujui absen ${approveTarget?.employee_name || ""}?`}
        message="Absen ini dilakukan di luar lokasi kerja. Setelah disetujui statusnya menjadi Hadir." confirmLabel="Setujui"
        onConfirm={() => approve(approveTarget)} onCancel={() => setApproveTarget(null)} testId="approve-attendance-modal" />
    </div>
  );
}
