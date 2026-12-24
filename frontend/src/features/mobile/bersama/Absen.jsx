/** Absen — satu tombol: masuk, lalu keluar. Di bawahnya cuti, slip gaji, dan data diri milik akun ini. */
import { useState } from "react";
import { CheckCircle2, LogIn, LogOut, MapPin } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { KartuSandi } from "../../../components/GantiSandi";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate } from "../../../utils/formatters";
import { STATUS_PILL, fmtMin, fmtTime } from "../../hr/AttendanceView";
import { MyLeaveCard } from "../../hr/MyLeaveCard";
import { MyPayslipCard } from "../../hr/MyPayslipCard";
import { Judul, Keadaan, Rinci, useMuat } from "./bagian";

const tempat = () => new Promise((jadi) => {
  if (!navigator.geolocation) { jadi(null); return; }
  navigator.geolocation.getCurrentPosition((p) => jadi({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }), () => jadi(null), { enableHighAccuracy: true, timeout: 8000 });
});

export default function Absen({ user }) {
  const terhubung = user?.employee_id !== "";
  const m = useMuat(terhubung ? "/hr/attendance/me" : "", { topik: ["hr"] });
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const hari = m.data?.today;
  const keluar = Boolean(hari?.clock_in);
  const lengkap = keluar && Boolean(hari?.clock_out);
  const catat = async () => {
    setSibuk(true); setGalat("");
    const pos = await tempat();
    try {
      const { data } = await axios.post(`${API}/hr/attendance/${keluar ? "clock-out" : "clock-in"}`, pos || {});
      notifySuccess(keluar ? `Absen keluar pukul ${fmtTime(data.clock_out)}` : `Absen masuk pukul ${fmtTime(data.clock_in)}`);
      await m.muat({ quiet: true });
    } catch (e) { setGalat(apiErrorText(e, "Absen belum tercatat. Coba lagi.")); } finally { setSibuk(false); }
  };
  if (!terhubung) return (
    <div className="space-y-3">
      <p className="notice-bar" data-testid="hp-absen-belum-terhubung">Akun ini belum dihubungkan ke data karyawan. Minta HRD menghubungkannya, lalu absen bisa dari sini.</p>
      <KartuSandi user={user} />
    </div>);
  return (
    <div className="space-y-3" data-testid="hp-absen">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-absen-galat" />
      <Keadaan muat={m} apa="absen" testId="hp-absen-isi">
        <div className="m-card space-y-4 p-4 text-center">
          <div><p className="kn-hp-title">{m.data?.employee?.name}</p>
            {m.data?.shift?.name && <p className="kn-hp-support">{m.data.shift.name}, {m.data.shift.jam_in} sampai {m.data.shift.jam_out}</p>}</div>
          {lengkap ? <p className="flex items-center justify-center gap-2 kn-hp-info font-semibold text-kn-success-text" data-testid="hp-absen-lengkap"><CheckCircle2 size={22} aria-hidden="true" /> Absen hari ini sudah lengkap</p>
            : <Button jenis="utama" className="btn-touch btn-primary-cta w-full" icon={keluar ? LogOut : LogIn} sibuk={sibuk} onClick={catat} testId="hp-absen-tombol">{sibuk ? "Mencatat absen" : keluar ? "Absen keluar" : "Absen masuk"}</Button>}
          {keluar && <Rinci isi={[["Masuk", fmtTime(hari.clock_in)], ["Keluar", hari.clock_out ? fmtTime(hari.clock_out) : ""], ["Terlambat", hari.late_min > 0 ? fmtMin(hari.late_min) : ""]]} />}
          {hari?.outside_geofence && <p className="flex items-center justify-center gap-1 kn-hp-support text-kn-warning-text"><MapPin size={16} aria-hidden="true" /> Dicatat di luar tempat kerja</p>}
        </div>
        {(m.data?.recent || []).length > 0 && (
          <div className="m-card px-3"><Judul><span className="block pt-3">Beberapa hari terakhir</span></Judul>
            {m.data.recent.slice(0, 5).map((r) => <p key={r.id} className="m-list-row min-h-touch justify-between kn-hp-info"><span className="flex-1">{formatDate(r.date)}</span>
              <span className="tabular-nums">{r.clock_in ? `${fmtTime(r.clock_in)}${r.clock_out ? ` sampai ${fmtTime(r.clock_out)}` : ", belum keluar"}` : (STATUS_PILL[r.status] || STATUS_PILL.hadir).label}</span></p>)}
          </div>)}
      </Keadaan>
      <MyLeaveCard />
      <MyPayslipCard />
      <KartuSandi user={user} />
    </div>
  );
}
