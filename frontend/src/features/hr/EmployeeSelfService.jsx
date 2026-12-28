import { Fragment, useEffect, useState } from "react";
import apiErrorText from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { CheckCircle2, LogIn, LogOut, MapPin } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import { AngkaDua, Kotak } from "../../components/Kotak";
import { KartuSandi } from "../../components/GantiSandi";
import OkNotice from "../../components/OkNotice";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { STATUS_PILL, fmtTime, fmtMin } from "./AttendanceView";
import { MyPayslipCard } from "./MyPayslipCard";
import MyIncentiveCard from "../incentive/MyIncentiveCard";
import { MyLeaveCard } from "./MyLeaveCard";
import { MyKpiCard } from "./MyKpiCard";
import MyDesignerKpiSection, { showMyDesignerKpi } from "./MyDesignerKpiSection";
import { parseDecimal } from "../../utils/decimalInput";

// Audit UI 24 Okt (140): nilai mentah ("tetap", "TK0", "2023-01-15") → label manusiawi.
const EMP_TYPE_LABEL = { tetap: "Tetap", kontrak: "Kontrak", harian: "Harian", borongan: "Borongan" };
const ptkpLabel = (v) => {
  const m = /^(TK|K)\/?(\d)$/i.exec(String(v || "").trim());
  if (!m) return v || "—";
  const kawin = m[1].toUpperCase() === "K";
  return `${m[1].toUpperCase()}/${m[2]} (${kawin ? "kawin" : "tidak kawin"}, ${m[2]} tanggungan)`;
};

/** Pasangan nama–nilai; yang kosong tidak ditampilkan, kotak yang semuanya kosong tidak digambar. */
function KotakData({ judul, items, testId }) {
  const isi = items.filter((x) => x[1]);
  if (isi.length === 0) return null;
  return (
    <Kotak judul={judul} testId={testId}>
      <dl className="grid grid-cols-[minmax(0,140px)_minmax(0,1fr)] gap-x-3 gap-y-2 text-fs-13">
        {isi.map(([nama, nilai]) => (
          <Fragment key={nama}>
            <dt className="text-kn-text-2">{nama}</dt>
            <dd className="min-w-0 break-words font-medium text-kn-text" data-testid={`ess-${nama.toLowerCase().replace(/[^a-z]+/g, "-")}`}>{nilai}</dd>
          </Fragment>
        ))}
      </dl>
    </Kotak>
  );
}

function getPosition() {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  });
}

/** Jam masuk–keluar satu hari; belum absen keluar = kalimat, bukan tanda hubung ganda. */
const jamAbsen = (r) => (r.clock_in && !r.clock_out ? `${fmtTime(r.clock_in)}, belum keluar` : `${fmtTime(r.clock_in)}–${fmtTime(r.clock_out)}`);

function AttendanceClockCard() {
  const [me, setMe] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => { load(); }, []); // eslint-disable-line
  async function load() {
    setLoading(true);
    try { const r = await axios.get(`${API}/hr/attendance/me`); setMe(r.data || null); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat absensi.")); }
    finally { setLoading(false); }
  }
  async function clock(action) {
    setBusy(action); setMsg(""); setErr("");
    const pos = await getPosition();
    try {
      const r = await axios.post(`${API}/hr/attendance/${action}`, pos || {});
      setMsg(action === "clock-in"
        ? `Absen masuk tercatat pukul ${fmtTime(r.data.clock_in)} (${STATUS_PILL[r.data.status]?.label || r.data.status}).`
        : `Absen keluar tercatat pukul ${fmtTime(r.data.clock_out)}, kerja ${fmtMin(r.data.work_min)}.`);
      await load();
    } catch (e) { setErr(apiErrorText(e, "Gagal mencatat absen.")); }
    finally { setBusy(""); }
  }

  const today = me?.today;
  const nada = (st) => <span className={`status-pill ${(STATUS_PILL[st] || STATUS_PILL.hadir).cls}`}>{(STATUS_PILL[st] || STATUS_PILL.hadir).label}</span>;
  const riwayat = (me?.recent || []).slice(0, 5);
  return (
    <Kotak judul="Absen hari ini" testId="ess-attendance-card">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="ess-clock-notice" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="ess-clock-error" />
      {loading ? (
        <p className="py-3 text-fs-13 text-kn-text-2" data-testid="ess-clock-loading">Memuat…</p>
      ) : (
        <>
          <AngkaDua kiri={["Masuk", fmtTime(today?.clock_in), "ess-clock-in-time"]} kanan={["Keluar", fmtTime(today?.clock_out), "ess-clock-out-time"]} />
          {me?.shift?.name && <p className="mt-2 text-fs-12 text-kn-text-2">{me.shift.name}, {me.shift.jam_in}–{me.shift.jam_out}</p>}
          {today && (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-fs-12">
              <span data-testid="ess-today-status">{nada(today.status)}</span>
              {today.outside_geofence && <span className="flex items-center gap-1 text-kn-danger-text"><MapPin size={12} aria-hidden="true" /> di luar lokasi</span>}
              {today.late_min > 0 && <span className="text-kn-warning-text">telat {fmtMin(today.late_min)}</span>}
            </div>
          )}
          <div className="mt-3">
            {!today?.clock_in ? (
              <Button jenis="utama" icon={LogIn} testId="ess-clock-in-button" sibuk={busy === "clock-in"} onClick={() => clock("clock-in")} className="w-full justify-center">Absen masuk</Button>
            ) : !today?.clock_out ? (
              <Button jenis="utama" icon={LogOut} testId="ess-clock-out-button" sibuk={busy === "clock-out"} onClick={() => clock("clock-out")} className="w-full justify-center">Absen keluar</Button>
            ) : (
              <p className="flex items-center justify-center gap-1.5 py-1.5 text-fs-13 font-semibold text-kn-success-text" data-testid="ess-clock-done">
                <CheckCircle2 size={14} aria-hidden="true" /> Absensi hari ini lengkap</p>
            )}
          </div>
          {riwayat.length > 0 && (
            <ul className="mt-3 border-t border-kn-divider pt-1 text-fs-12" aria-label="Riwayat absen terakhir">
              {riwayat.map((r) => (
                <li key={r.id} className="grid grid-cols-[1fr_1fr_auto] items-center gap-2 py-1">
                  <span className="text-kn-text-2">{formatDate(r.date)}</span>
                  <span className="tabular-nums">{jamAbsen(r)}</span>
                  {nada(r.status)}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Kotak>
  );
}

export default function EmployeeSelfService({ currentUser }) {
  const [emp, setEmp] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  // PR-T7 (tabel 2) — data sesi membawa `employee_id` (tautan karyawan dari sisi HR, sumber yang sama dengan
  // `/hr/employees/me`). Kosong = akun belum tertaut → tidak memanggil endpoint yang pasti 404. Field tidak ada (sesi
  // tersimpan sebelum perubahan ini) = perilaku lama: tetap memanggil.
  const unlinked = !!currentUser && currentUser.employee_id === "";

  useEffect(() => { load(); }, [unlinked]); // eslint-disable-line

  async function load() {
    if (unlinked) { setEmp(null); setNotFound(false); setError(""); setLoading(false); return; }
    setLoading(true); setNotFound(false);
    try {
      const res = await axios.get(`${API}/hr/employees/me`);
      setEmp(res.data || null);
      setError("");
    } catch (e) {
      if (e.response?.status === 404) setNotFound(true);
      else setError(apiErrorText(e, "Gagal memuat profil."));
    } finally {
      setLoading(false);
    }
  }

  const totalAllowance = (emp?.allowances || []).reduce((s, a) => s + (parseDecimal(a.amount) || 0), 0);

  return (
    <div data-testid="ess-view" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="ess-error" />

      {loading ? (
        <p className="py-12 text-center text-fs-13 text-kn-text-2" data-testid="ess-loading">Memuat profil…</p>
      ) : unlinked ? (
        <EmptyState testId="ess-unlinked" title="Akun ini belum ditautkan ke data karyawan." text="Minta Admin menautkannya di Akun & Akses." />
      ) : notFound ? (
        <EmptyState testId="ess-empty" title="Profil karyawan belum tersedia untuk akun Anda." text="Minta HRD menautkan akun Anda ke data karyawan." />
      ) : emp && (
        <>
          <section className="section-card section-pad" data-testid="ess-profile-card">
            <div className="flex items-center gap-3">
              <div aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-kn-action-soft text-fs-16 font-bold text-kn-action">
                {(emp.name || "?").charAt(0).toUpperCase()}
              </div>
              <div className="min-w-0">
                <h2 className="truncate text-fs-16 font-bold" data-testid="ess-name">{emp.name}</h2>
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-13 text-kn-text-2">
                  <span>{[emp.code, emp.position_name].filter(Boolean).join(", ")}</span>
                  <EntityBadge entityId={emp.entity_id} />
                </p>
              </div>
            </div>
          </section>

          {/* Absen (H1) · cuti & lembur (H3) · KPI (H5, hanya bila ada nilainya) */}
          <div className="grid grid-cols-1 items-start gap-3 md:grid-cols-2 xl:grid-cols-3">
            <AttendanceClockCard />
            <MyLeaveCard />
            <MyKpiCard hideWhenEmpty />
          </div>

          {/* PY-T5 — Slip Gaji Saya: kartu selebar halaman (ringkasan + riwayat per tahun + rincian komponen). */}
          <MyPayslipCard />

          {/* KM-T5 — "Capaian & Insentif Saya" di bawah kartu slip; tampil hanya bila capaian atau lembar berisi. */}
          <MyIncentiveCard hideWhenEmpty testId="ess-my-incentive" />

          <div className="grid grid-cols-1 items-start gap-3 md:grid-cols-2">
            <KotakData judul="Data kepegawaian" items={[
              ["Departemen", emp.department_name], ["Jabatan", emp.position_name],
              ["Tipe", EMP_TYPE_LABEL[emp.employment_type] || emp.employment_type],
              ["Tanggal masuk", emp.join_date ? formatDate(emp.join_date) : ""], ["Telepon", emp.phone], ["Email", emp.email]]} />
            <KotakData judul="Gaji dan rekening" items={[
              ["Gaji pokok", emp.base_salary ? formatCurrency(emp.base_salary) : ""],
              ["Total tunjangan", totalAllowance ? formatCurrency(totalAllowance) : ""],
              ["Bank", emp.bank_name], ["No rekening", emp.bank_acc_no], ["NPWP", emp.npwp],
              ["Status PTKP", emp.ptkp_status ? ptkpLabel(emp.ptkp_status) : ""]]} />
          </div>
        </>
      )}

      {/* PS-18 — KPI Saya: nilai milik SENDIRI (server menyaring; nilai rekan tidak pernah terkirim).
          UAT 24 Okt (audit UI tahap 2) — G5-30: hanya untuk peran yang mengerjakan desain/ronde sample R&D.
          Fase 3 · P6 (D-08) — satu kartu bertab (ronde sample R&D + pekerjaan DSR; dulu "Rapor Saya" di Permintaan
          Desain) dan tampil walau profil karyawan belum tertaut (angkanya dari akun, bukan data HR). */}
      {!loading && showMyDesignerKpi(currentUser) && (
        <MyDesignerKpiSection currentUser={currentUser} />
      )}

      {/* G2-C (D9) — milik akun, bukan data karyawan: tampil juga untuk akun yang belum ditautkan ke karyawan. */}
      {!loading && <KartuSandi user={currentUser} />}
    </div>
  );
}
