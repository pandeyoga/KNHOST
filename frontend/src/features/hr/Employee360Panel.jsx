import { useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { Download, Pencil } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate, formatDecimal, formatPeriod } from "../../utils/formatters";
import EmployeeCompensationSection from "./EmployeeCompensationSection";
import EmployeeTaxOpeningSection from "./EmployeeTaxOpeningSection";   // PY-T3 — saldo awal pajak
import { can } from "../../config/roles";
import { fmtMin, fmtTime } from "./AttendanceView";
import { DaftarFakta, StatusGaji, StatusKaryawan, StatusKehadiran, StatusPengajuan } from "./hrShared";
import { bacaSkor } from "./kpiUtils";

const money = (v) => formatCurrency(Number(v || 0));
// PY-T2 — tunjangan master berbentuk daftar [{name, amount}] (nilai turunan riwayat kompensasi); bentuk lama angka/objek tetap.
const sumAllow = (a) => (typeof a === "number" ? a : Array.isArray(a) ? a.reduce((s, v) => s + (Number(v?.amount ?? v) || 0), 0)
  : (a && typeof a === "object" ? Object.values(a).reduce((s, v) => s + (Number(v) || 0), 0) : 0));

const TIPE = { tetap: "Tetap", kontrak: "Kontrak", harian: "Harian", borongan: "Borongan" };
const periode = (p) => (/^\d{4}-\d{2}$/.test(p || "") ? formatPeriod(p) : p || "—");

/** Rincian karyawan (jendela) — profil + ringkasan absensi + cuti + slip gaji + KPI + dokumen. */
export default function Employee360Panel({ employeeId, currentUser, onBack, onEdit, onError }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("attendance");
  const [slip, setSlip] = useState(null);
  const [dl, setDl] = useState("");
  const [galatUnduh, setGalatUnduh] = useState("");
  const canManage = can(currentUser?.permissions, "hr", "update");   // Sisir gerbang peran (2026-10-20) — ubah karyawan

  useEffect(() => { load(); }, [employeeId]); // eslint-disable-line
  async function load() {
    setLoading(true);
    try { const r = await axios.get(`${API}/hr/employees/${employeeId}/360`); setData(r.data); }
    catch (e) { onError?.(apiErrorText(e, "Gagal memuat detail karyawan.")); onBack?.(); }
    finally { setLoading(false); }
  }

  async function downloadPayslip(slip) {
    setDl(slip.id); setGalatUnduh("");
    try {
      const r = await axios.get(`${API}/hr/payslips/${slip.id}/pdf`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = `slip-gaji-${slip.number || slip.period || slip.id}.pdf`;
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (e) { setGalatUnduh("Slip gaji belum bisa diunduh. Coba lagi."); }
    finally { setDl(""); }
  }

  if (!data) return (
    <DetailPopup open onClose={onBack} title="Rincian karyawan" testId="employee-360-panel" maxWidth="max-w-5xl">
      <p className="py-10 text-center text-fs-14 text-kn-text-2" data-testid="employee-360-loading">{loading ? "Memuat rincian karyawan…" : "Rincian belum bisa dimuat."}</p>
    </DetailPopup>
  );

  const summ = data.attendance_summary || {};
  const attendance = data.attendance || [];
  const leaves = data.leave_requests || [];
  const payslips = data.payslips || [];
  const kpis = data.kpi_entries || [];
  const pii = data.can_view_pii;
  const totalAllow = sumAllow(data.allowances);

  const rp = (v) => (pii ? money(v) : "•••");
  const pribadi = (v, isi = v) => (pii ? isi || "—" : "•••");
  const bpjs = (nyala, no) => (nyala ? (pii ? no || "Aktif" : "Aktif") : "—");
  const tabs = [
    { key: "attendance", label: "Kehadiran", count: attendance.length },
    { key: "leave", label: "Cuti dan izin", count: leaves.length },
    { key: "payslips", label: "Slip gaji", count: payslips.length },
    { key: "kpi", label: "KPI", count: kpis.length },
  ];

  return (
    <>
      <DetailPopup open onClose={onBack} testId="employee-360-panel" maxWidth="max-w-5xl"
        title={data.name}
        subtitle={[data.code, data.position_name, data.department_name].filter(Boolean).join(", ")}
        badges={<StatusKaryawan status={data.status} />}
        actions={canManage ? <Button kecil icon={Pencil} testId="employee-360-edit" onClick={() => onEdit?.(data)}>Ubah</Button> : null}>
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <section>
            <h4 className="mb-1.5 text-fs-14 font-bold">Kepegawaian</h4>
            <DaftarFakta rows={[
              { label: "Tipe", value: TIPE[data.employment_type] || data.employment_type },
              { label: "Tanggal masuk", value: data.join_date ? formatDate(data.join_date) : "" },
              { label: "Gaji pokok", value: rp(data.base_salary), testId: "employee-360-salary" },
              { label: "Total tunjangan", value: rp(totalAllow) },
              { label: "PTKP", value: data.ptkp_status },
              { label: "Bank", value: pribadi(data.bank_name, [data.bank_name, data.bank_acc_no].filter(Boolean).join(" ")) },
            ]} />
          </section>
          <section>
            <h4 className="mb-1.5 text-fs-14 font-bold">Data pribadi dan kontak</h4>
            <DaftarFakta rows={[
              { label: "Telepon", value: data.phone },
              { label: "Surel", value: data.email },
              { label: "Alamat", value: data.address },
              { label: "NIK", value: pribadi(data.nik) },
              { label: "NPWP", value: pribadi(data.npwp) },
              { label: "BPJS Kesehatan", value: bpjs(data.bpjs_kes_enabled, data.bpjs_kes_no) },
              { label: "BPJS Ketenagakerjaan", value: bpjs(data.bpjs_tk_enabled, data.bpjs_tk_no) },
            ]} />
          </section>
        </div>
        <p className="mt-4 text-fs-14 text-kn-text-2" data-testid="employee-360-att-present">
          30 hari terakhir: <b className="text-kn-text">{summ.present || 0} hadir</b>, {summ.late || 0} telat, {summ.leave || 0} cuti atau izin, {summ.absent || 0} alpa.
        </p>
        <PageTabs testId="employee-360-tabs" value={tab} onChange={setTab} ariaLabel="Riwayat karyawan" className="mb-2 mt-3"
          tabs={tabs.map((t) => ({ ...t, showZero: true, testId: `employee-360-tab-${t.key}` }))} />
        {tab === "attendance" && (
          <ResponsiveTable testId="employee-360-list-attendance" rows={attendance} empty="Belum ada kehadiran."
            columns={[
              { key: "date", header: "Tanggal", mobile: "title", render: (a) => formatDate(a.date) },
              { key: "clock_in", header: "Masuk", mobile: "field", render: (a) => fmtTime(a.clock_in) },
              { key: "clock_out", header: "Keluar", mobile: "field", render: (a) => fmtTime(a.clock_out) },
              { key: "late_min", header: "Telat", align: "right", mobile: "field", render: (a) => fmtMin(a.late_min) },
              { key: "status", header: "Status", mobile: "badge", render: (a) => <StatusKehadiran status={a.status} /> },
            ]} />
        )}
        {tab === "leave" && (
          <ResponsiveTable testId="employee-360-list-leave" rows={leaves} empty="Belum ada pengajuan cuti atau izin."
            columns={[
              { key: "leave_type", header: "Jenis", mobile: "title", render: (l) => l.leave_label || l.leave_type },
              { key: "date_from", header: "Tanggal", mobile: "subtitle", render: (l) => (l.date_from === l.date_to ? formatDate(l.date_from) : `${formatDate(l.date_from)} – ${formatDate(l.date_to)}`) },
              { key: "days", header: "Hari", align: "right", mobile: "amount" },
              { key: "reason", header: "Alasan", mobile: "field", lebar: 260 },
              { key: "status", header: "Status", mobile: "badge", render: (l) => <StatusPengajuan status={l.status} /> },
            ]} />
        )}
        {tab === "payslips" && (
          <ResponsiveTable testId="employee-360-list-payslips" rows={payslips} empty="Belum ada slip gaji." rowTestId={(p) => `employee-360-payslip-${p.id}`} onRowClick={setSlip}
            columns={[
              { key: "period", header: "Periode", mobile: "title", render: (p) => <b className="text-kn-action">{periode(p.period)}</b> },
              { key: "number", header: "Nomor", mobile: "subtitle" },
              { key: "net", header: "Dibawa pulang", align: "right", mobile: "amount", render: (p) => rp(p.net) },
              { key: "status", header: "Status", mobile: "badge", render: (p) => <StatusGaji status={p.status} /> },
            ]} />
        )}
        {tab === "kpi" && (
          <ResponsiveTable testId="employee-360-list-kpi" rows={kpis} rowKey={(k) => k.id || `${k.metric}-${k.period}`} empty="Belum ada KPI."
            columns={[
              { key: "metric", header: "Ukuran", mobile: "title", lebar: 320, render: (k) => k.metric || k.name || "—" },
              { key: "period", header: "Periode", mobile: "subtitle", render: (k) => periode(k.period) },
              { key: "score", header: "Skor", align: "right", mobile: "amount", render: (k) => (k.score ?? k.value) == null ? "—" : formatDecimal(k.score ?? k.value, 1) },
              { key: "hasil", header: "Hasil", mobile: "badge", render: (k) => <StatusBadge {...bacaSkor(k)} /> },
            ]} />
        )}
        {/* PY-T2 — Riwayat Kompensasi & Penugasan PT: hanya bagi pemegang izin melihat data pribadi (nilai gaji). */}
        {pii && <div className="mt-4"><EmployeeCompensationSection employee={data} currentUser={currentUser} onChanged={load} /></div>}
        {pii && <div className="mt-4"><EmployeeTaxOpeningSection employee={data} currentUser={currentUser} /></div>}
      </DetailPopup>

      <DetailPopup open={Boolean(slip)} onClose={() => setSlip(null)} error={galatUnduh} onDismissError={() => setGalatUnduh("")} testId="employee-360-slip" maxWidth="max-w-lg"
        title={slip ? `Slip gaji ${periode(slip.period)}` : "Slip gaji"} subtitle={slip?.number || ""} badges={slip && <StatusGaji status={slip.status} />}
        actions={slip && <Button kecil icon={Download} sibuk={dl === slip.id} testId="employee-360-payslip-download" onClick={() => downloadPayslip(slip)}>Unduh slip PDF</Button>}>
        {slip && (
          <>
            <DaftarFakta rows={[
              { label: "Gaji pokok", value: rp(slip.base_salary) },
              { label: "Tunjangan", value: rp(sumAllow(slip.allowances)) },
              { label: "Lembur", value: rp(slip.overtime) },
              { label: "Bruto", value: rp(slip.gross) },
              { label: "PPh 21", value: rp(slip.pph21) },
              { label: "BPJS bagian karyawan", value: rp(slip.bpjs_emp_total ?? slip.bpjs_emp) },
              { label: "Dibawa pulang", value: <b>{rp(slip.net)}</b> },
            ]} />
            {!pii && <p className="mt-3 text-fs-13 text-kn-text-2">Nilai gaji disembunyikan karena akun Anda tidak berizin melihat data pribadi karyawan.</p>}
          </>
        )}
      </DetailPopup>
    </>
  );
}
