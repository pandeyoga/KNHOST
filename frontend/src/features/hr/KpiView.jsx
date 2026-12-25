import { useEffect, useMemo, useState } from "react";
import apiErrorText from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { Plus, RefreshCw, Target, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import { ListToolbar } from "../../components/ListPageParts";
import DecimalInput from "../../components/DecimalInput";
import { formatDecimal, formatPeriod } from "../../utils/formatters";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { DaftarFakta } from "./hrShared";
import { activeEmployees } from "./leaveUtils";
import { arahBelumDipilih, bacaSkor, curMonth, dugaanMakinKecil, isCalendarMonth, lastMonths, weightedAvg } from "./kpiUtils";
import { can } from "../../config/roles";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

// FASE H5 — KPI Design (input KPI manual per karyawan/periode + rekap). Keputusan 2a.
export default function KpiView({ currentUser, selectedEntity }) {
  const canManage = can(currentUser?.permissions, "hr", "manage_attendance");   // Sisir gerbang peran (2026-10-20) — endpoint absensi/cuti/lembur/KPI
  const [rows, setRows] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [period, setPeriod] = useState(curMonth());
  const [empFilter, setEmpFilter] = useState("");
  // modal
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(blankForm());
  const [busy, setBusy] = useState(false);
  const [fErr, setFErr] = useState("");
  const [delTarget, setDelTarget] = useState(null);
  const [detail, setDetail] = useState(null);

  const params = useMemo(
    () => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
    [selectedEntity]
  );

  useEffect(() => { loadEmployees(); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => { load(); }, [period, empFilter, selectedEntity]); // eslint-disable-line

  // UAT 24 Okt (audit UI tahap 2) — G5-35: galat muat karyawan ditampilkan (dulu `catch (_) { /* noop */ }` →
  // pemilih karyawan diam-diam kosong).
  async function loadEmployees() {
    try {
      const r = await axios.get(`${API}/hr/employees`, { params });
      setEmployees(Array.isArray(r.data) ? r.data : []);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat daftar karyawan — pemilih karyawan kosong.")); }
  }
  async function load() {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/hr/kpi`, {
        params: { ...params, ...(period ? { period } : {}), ...(empFilter ? { employee_id: empFilter } : {}) },
      });
      setRows(Array.isArray(r.data) ? r.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data KPI."));
    } finally {
      setLoading(false);
    }
  }

  function blankForm() {
    return { employee_id: "", period: curMonth(), metric: "", target: "", actual: "", score: "", weight: "1", note: "", direction: "up" };
  }
  function openCreate() { setEditing(null); setForm(blankForm()); setFErr(""); setOpen(true); }
  function openEdit(r) {
    setEditing(r);
    setForm({ employee_id: r.employee_id, period: r.period, metric: r.metric, target: teksBaku(r.target ?? ""), actual: teksBaku(r.actual ?? ""), score: "", weight: teksBaku(r.weight ?? "1"), note: r.note || "",
      direction: r.direction || (dugaanMakinKecil(r.metric) ? "down" : "up") });
    setFErr(""); setOpen(true);
  }

  async function save() {
    if (!editing && !form.employee_id) { setFErr("Pilih karyawan."); return; }
    if (!form.metric.trim()) { setFErr("Nama ukuran wajib diisi."); return; }
    if (!isCalendarMonth(form.period)) { setFErr("Periode harus bulan kalender YYYY-MM (01–12)."); return; }
    setBusy(true); setFErr("");
    const payload = {
      period: form.period, metric: form.metric.trim(),
      target: parseDecimal(form.target) || 0, actual: parseDecimal(form.actual) || 0,
      weight: form.weight === "" ? 1 : parseDecimal(form.weight), note: form.note, direction: form.direction,
    };
    if (form.score !== "" && !Number.isNaN(parseDecimal(form.score))) payload.score = parseDecimal(form.score);
    try {
      if (editing) await axios.put(`${API}/hr/kpi/${editing.id}`, payload);
      else await axios.post(`${API}/hr/kpi`, { ...payload, employee_id: form.employee_id });
      setOpen(false); await load();
    } catch (e) {
      setFErr(apiErrorText(e, "Gagal menyimpan KPI."));
    } finally { setBusy(false); }
  }
  async function doDelete(r) {
    return tutupBilaBerhasil(() => axios.delete(`${API}/hr/kpi/${r.id}`), () => { setDelTarget(null); load(); }, "Gagal menghapus KPI.");
  }

  const periodOpts = lastMonths(12).map((m) => ({ value: m, label: formatPeriod(m) }));
  const avg = weightedAvg(rows);
  const tanpaArah = rows.filter(arahBelumDipilih).length;

  return (
    <div data-testid="kpi-view">
      <ListToolbar testId="kpi-bilah" count={loading ? null : (
        <span data-testid="kpi-recap">{rows.length} KPI{avg == null || !rows.length ? "" : <>, rata-rata skor <b data-testid="kpi-recap-avg" title="Tertimbang menurut bobot; 100 = sesuai target">{formatDecimal(avg, 1)}</b></>}</span>)}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="kpi-refresh-button" onClick={load} />
            {canManage && <Button jenis="utama" icon={Plus} testId="kpi-add-button" onClick={openCreate}>Tambah KPI</Button>}
          </>
        )}>
        <FilterSelect testId="kpi-period-filter" ariaLabel="Periode" value={period} onChange={setPeriod} options={periodOpts.map((o) => ({ key: o.value, label: o.label }))} />
        <FilterSelect testId="kpi-emp-filter" ariaLabel="Karyawan" value={empFilter} onChange={(v) => setEmpFilter(v || "")}
          options={[{ key: "", label: "Semua karyawan" }, ...employees.map((e) => ({ key: e.id, label: e.name }))]} />
      </ListToolbar>
      {error && <ErrorNotice message={error} onRetry={load} testId="kpi-error" />}
      {!loading && tanpaArah > 0 && canManage && (
        <div className="notice-bar warning mb-3" data-testid="kpi-arah-notice">
          <span>{tanpaArah} ukuran tampaknya makin kecil makin baik (mis. selisih), tetapi skornya masih dihitung makin besar makin baik. Tekan Ubah di barisnya, pilih arahnya, lalu simpan.</span>
        </div>
      )}
      <ResponsiveTable testId="kpi-table" rows={rows} loading={loading} what="KPI" rowTestId={(r) => `kpi-row-${r.id}`} onRowClick={setDetail}
        filtered={Boolean(empFilter)} onReset={() => setEmpFilter("")}
        empty={empFilter ? "Karyawan ini belum punya KPI di periode ini."
          : <EmptyState compact testId="kpi-empty" title={`Belum ada KPI untuk ${formatPeriod(period)}.`} text={canManage ? "Isi KPI pertama lewat tombol Tambah KPI." : undefined} />}
        columns={[
          { key: "employee_name", header: "Karyawan", mobile: "title", render: (r) => <b>{r.employee_name}</b> },
          { key: "metric", header: "Ukuran", mobile: "subtitle", lebar: 300, render: (r) => (
            <span title={r.note || r.metric}>{r.metric}{r.direction === "down" ? <span className="text-kn-text-2"> (makin kecil makin baik)</span> : null}</span>) },
          { key: "target", header: "Target", align: "right", priority: 2, render: (r) => formatDecimal(r.target) },
          { key: "actual", header: "Aktual", align: "right", priority: 1, render: (r) => formatDecimal(r.actual) },
          { key: "weight", header: "Bobot", align: "right", priority: 3, render: (r) => formatDecimal(r.weight) },
          { key: "score", header: "Skor", align: "right", mobile: "amount", render: (r) => <b>{formatDecimal(r.score, 1)}</b> },
          { key: "hasil", header: "Hasil", mobile: "badge", render: (r) => <StatusBadge {...bacaSkor(r)} testId={`kpi-hasil-${r.id}`} /> },
        ]}
        actions={canManage ? (r) => (
          <span className="inline-flex items-center gap-1.5">
            <Button kecil testId={`kpi-edit-${r.id}-button`} onClick={() => openEdit(r)}>Ubah</Button>
            <RowMenu label={`Aksi lain KPI ${r.metric}`} testId={`kpi-menu-${r.id}`} items={[
              { key: "hapus", label: "Hapus KPI", icon: Trash2, bahaya: true, testId: `kpi-delete-${r.id}-button`, onClick: () => setDelTarget(r) }]} />
          </span>
        ) : undefined} />

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="kpi-detail" maxWidth="max-w-xl" title={detail?.employee_name || "KPI"} subtitle={detail ? `${detail.metric}, ${formatPeriod(detail.period)}` : ""}
        badges={detail && <StatusBadge {...bacaSkor(detail)} />}
        actions={detail && canManage && <Button kecil testId="kpi-detail-edit" onClick={() => { const r = detail; setDetail(null); openEdit(r); }}>Ubah</Button>}>
        {detail && (
          <DaftarFakta rows={[
            { label: "Target", value: formatDecimal(detail.target) },
            { label: "Aktual", value: formatDecimal(detail.actual) },
            { label: "Skor", value: <b>{formatDecimal(detail.score, 1)}</b> },
            { label: "Bobot", value: formatDecimal(detail.weight) },
            { label: "Arah ukuran", value: detail.direction === "down" ? "Makin kecil makin baik" : detail.direction === "up" ? "Makin besar makin baik" : "Belum dipilih (dihitung makin besar makin baik)" },
            { label: "Catatan", value: detail.note, testId: "kpi-detail-note" },
          ]} />
        )}
      </DetailPopup>

      {/* Modal create/edit — G5-35: FormModal standar (× , deskripsi, kaki) & judul "Ubah KPI" (dulu `.modal-card`
          polos & "Edit KPI"). Fase 3 · P6 (L-03): label membungkus isiannya (crawl: "isian tanpa label"). */}
      <FormModal open={open} onClose={() => { if (!busy) setOpen(false); }} title={editing ? "Ubah KPI" : "Tambah KPI"}
        subtitle="KPI manual per karyawan per bulan; skor bisa dihitung otomatis dari target & aktual." icon={Target} size="sm"
        testId="kpi-modal" onSubmit={save} submitLabel={editing ? "Simpan perubahan" : "Simpan KPI"} submitTestId="kpi-form-submit"
        busy={busy} error={fErr}>
            <div className="grid gap-2.5">
              {!editing && (
                <label className="grid gap-1"><span className="field-label">Karyawan *</span>
                  <KNSelect data-testid="kpi-form-employee" value={form.employee_id} onValueChange={(v) => setForm({ ...form, employee_id: v })} options={activeEmployees(employees).map((e) => ({ value: e.id, label: e.name }))} className="field" placeholder="Pilih karyawan aktif" searchable /></label>
              )}
              {editing && <p className="text-fs-12 text-kn-text-2">Karyawan: <b>{editing.employee_name}</b></p>}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <label className="grid gap-1"><span className="field-label">Periode *</span>
                  <KNSelect data-testid="kpi-form-period" value={form.period} onValueChange={(v) => setForm({ ...form, period: v })} options={periodOpts} className="field" /></label>
                <label className="grid gap-1"><span className="field-label">Bobot</span>
                  <DecimalInput data-testid="kpi-form-weight" min="0" className="form-input" value={form.weight} onChange={(v) => setForm({ ...form, weight: v })} /></label>
              </div>
              <label className="grid gap-1"><span className="field-label">Ukuran *</span>
                <input data-testid="kpi-form-metric" className="form-input" value={form.metric} onChange={(e) => setForm({ ...form, metric: e.target.value })} placeholder="mis. Jumlah Desain Baru" /></label>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <label className="grid gap-1"><span className="field-label">Target</span>
                  <DecimalInput data-testid="kpi-form-target" className="form-input" value={form.target} onChange={(v) => setForm({ ...form, target: v })} /></label>
                <label className="grid gap-1"><span className="field-label">Aktual</span>
                  <DecimalInput data-testid="kpi-form-actual" className="form-input" value={form.actual} onChange={(v) => setForm({ ...form, actual: v })} /></label>
                <label className="grid gap-1"><span className="field-label">Skor (opsional)</span>
                  <DecimalInput data-testid="kpi-form-score" className="form-input" value={form.score} onChange={(v) => setForm({ ...form, score: v })} placeholder="auto" /></label>
              </div>
              <label className="grid gap-1"><span className="field-label">Arah ukuran</span>
                <KNSelect data-testid="kpi-form-direction" value={form.direction} onValueChange={(v) => setForm({ ...form, direction: v })} className="field"
                  options={[{ value: "up", label: "Makin besar makin baik (omzet, kunjungan)" }, { value: "down", label: "Makin kecil makin baik (selisih, keluhan)" }]} /></label>
              <p className="text-fs-12 text-kn-text-2">Kosongkan skor untuk dihitung otomatis: {form.direction === "down" ? "target ÷ aktual" : "aktual ÷ target"} × 100, paling tinggi 150.</p>
              <label className="grid gap-1"><span className="field-label">Catatan</span>
                <textarea data-testid="kpi-form-note" className="form-input" rows="2" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="Opsional" /></label>
            </div>
      </FormModal>

      <ConfirmModal open={!!delTarget} title="Hapus KPI?" message={delTarget ? `Hapus KPI "${delTarget.metric}" untuk ${delTarget.employee_name}?` : ""} confirmLabel="Hapus" danger onConfirm={() => doDelete(delTarget)} onCancel={() => setDelTarget(null)} testId="kpi-delete-modal" />
    </div>
  );
}
