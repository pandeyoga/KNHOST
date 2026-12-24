/**
 * HrAnalyticsView — Analitik SDM: empat angka utama, lalu komposisi karyawan, kehadiran, biaya gaji, lembur, dan kewajiban.
 * Setiap batang bernama dan berangka; bulan yang penggajiannya belum disahkan ke pembukuan menulis "belum ada", bukan Rp 0.
 * Hanya penggajian yang sudah diposting/dibayar yang dihitung (aturan server).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { AngkaPendukung, Kotak, Pesan, angka } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import { WARNA_SERI } from "../../utils/warnaGrafik";
import apiErrorText from "../../utils/apiError";
import { formatCurrency, formatDecimal, formatPct } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";

const rupiah = (v) => formatCurrency(Math.round(v || 0));
const BELUM = "Belum ada";
// Kode jenis pekerja dan kehadiran → kata yang dipakai sehari-hari.
const EMP_TYPE_LABEL = { tetap: "Tetap", kontrak: "Kontrak", harian: "Harian", borongan: "Borongan" };
const ATT_LABEL = { hadir: "Hadir", telat: "Telat", flagged: "Perlu ditinjau", izin: "Izin", cuti: "Cuti", "cuti/izin": "Cuti atau izin", alpha: "Tanpa kabar", libur: "Libur" };
const cap = (s) => { const t = String(s || "").replace(/_/g, " "); return t ? t.charAt(0).toUpperCase() + t.slice(1) : "—"; };
const namaBulan = (p, opsi = { month: "long", year: "numeric" }) => {
  const [t, b] = String(p || "").split("-").map(Number);
  return t && b ? new Date(t, b - 1, 1).toLocaleDateString("id-ID", opsi) : p || "—";
};

/** Batang mendatar: nama utuh di kiri, angkanya di kanan. `ket` menggantikan batang bila datanya belum ada. */
function BatangNama({ rows, satuan = "", testId }) {
  const puncak = Math.max(...rows.map((r) => Number(r.nilai) || 0), 0);
  return (
    <ul data-testid={testId} className="grid gap-2">
      {rows.map((r) => (
        <li key={r.nama} className="grid grid-cols-[minmax(0,45%)_minmax(0,1fr)_auto] items-center gap-3 text-fs-13">
          <span className="min-w-0 text-kn-text">{r.nama}</span>
          {r.ket ? <span className="col-span-2 text-kn-text-2">{r.ket}</span> : <>
            <span className="h-3 overflow-hidden rounded-sm bg-kn-neutral-soft" aria-hidden="true">
              <span className="block h-full rounded-sm" style={{ width: `${puncak ? Math.max((Number(r.nilai) / puncak) * 100, r.nilai ? 1 : 0) : 0}%`, background: r.warna || WARNA_SERI[0] }} />
            </span>
            <span className="min-w-[64px] text-right font-semibold tabular-nums">{r.teks ?? r.nilai.toLocaleString("id-ID")}{satuan ? ` ${satuan}` : ""}</span>
          </>}
        </li>
      ))}
    </ul>
  );
}

export default function HrAnalyticsView({ selectedEntity }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [period, setPeriod] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    const ent = selectedEntity && selectedEntity !== "all" ? selectedEntity : "all";
    try {
      const r = await axios.get(`${API}/hr/analytics/summary`, { params: { entity_id: ent, ...(period ? { period } : {}) } });
      setData(r.data || null);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat analitik SDM."));
    } finally { setLoading(false); }
  }, [period, selectedEntity]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  const memuat = loading && !data;
  const hc = data?.headcount || {};
  const att = data?.attendance || {};
  const tn = data?.turnover || {};
  const pay = data?.payroll || {};
  const stat = data?.statutory || {};
  // G5-36 — tanpa hari kerja tercatat, rasio "0%" terbaca semua absen; tulis "Belum ada".
  const hadir = Number(att.present || 0) + Number(att.late || 0);
  const hariKerja = hadir + Number(att.alpha || 0);
  const hasPayroll = pay.has_run;
  // Penggajian yang masih menunggu pengesahan/posting belum dihitung: sebutkan, jangan ditulis tidak ada.
  const unposted = Number(pay.unposted_runs || 0);
  const alasanGaji = unposted > 0 ? `${unposted} penggajian belum diposting` : "Belum ada penggajian terposting";
  const gaji = (v) => angka(memuat, hasPayroll ? rupiah(v) : BELUM);
  const bulan = data?.period || period;
  const orang = (rows, nama) => (rows || []).map((r) => ({ nama: nama(r), nilai: r.count }));
  const jenis = orang(hc.by_type, (t) => EMP_TYPE_LABEL[t.type] || cap(t.type));
  const departemen = orang(hc.by_department, (d) => d.name || "Tanpa departemen");
  const kehadiran = (att.by_status || []).filter((s) => s.count > 0).map((s) => ({ nama: ATT_LABEL[String(s.status || "").toLowerCase()] || cap(s.status), nilai: s.count }));
  const lembur = (data?.overtime_trend || []).map((o) => ({ nama: namaBulan(o.period), nilai: o.hours || 0, teks: formatDecimal(o.hours || 0, 1), ket: o.minutes > 0 ? "" : BELUM }));
  const trenGaji = (data?.payroll_trend || []).map((p) => ({ ...p, ada: p.gross > 0 || p.employees > 0 }));
  const isi = (rows, kosong, tampil) => { if (memuat) return <div className="h-40 animate-pulse rounded-lg bg-kn-neutral-soft" />; return rows.length ? tampil : <Pesan>{kosong}</Pesan>; };

  return (
    <div data-testid="hr-analytics-view" className="view-container">
      <ListToolbar testId="hr-analytics-toolbar">
        <FilterSelect testId="hr-analytics-period" ariaLabel="Bulan" value={bulan || ""} onChange={setPeriod}
          options={(data?.periods || []).map((p) => ({ key: p, label: namaBulan(p) }))} />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="hr-analytics-error" />
      <MetricRow testId="hr-analytics-kpis" items={[
        { testId: "kpi-headcount", label: "Jumlah karyawan", value: angka(memuat, hc.total ?? "—"), hint: memuat ? "" : `${tn.new_hires ?? 0} masuk, ${tn.separations ?? 0} keluar bulan ini` },
        { testId: "kpi-attendance-rate", label: "Kehadiran", value: angka(memuat, hariKerja > 0 ? formatPct(att.attendance_rate, 1, { trim: true }) : BELUM),
          hint: memuat ? "" : hariKerja > 0 ? `${(att.present ?? 0).toLocaleString("id-ID")} hari hadir, ${att.late ?? 0} telat` : "Belum ada absensi bulan ini" },
        { testId: "kpi-punctuality", label: "Tepat waktu", value: angka(memuat, hadir > 0 ? formatPct(att.punctuality_rate, 1, { trim: true }) : BELUM),
          hint: memuat ? "" : hadir > 0 ? `Rata-rata telat ${formatDecimal(att.avg_late_min ?? 0, 1)} menit` : "Belum ada absensi bulan ini" },
        { testId: "kpi-payroll-net", label: "Gaji bersih", value: gaji(pay.net), hint: memuat ? "" : hasPayroll ? `Bruto ${rupiah(pay.gross)}` : alasanGaji },
      ]} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Kotak judul="Karyawan per departemen" jumlah={hc.total}>{isi(departemen, "Belum ada data karyawan.", <BatangNama testId="hr-analytics-departemen" rows={departemen} satuan="orang" />)}</Kotak>
        <Kotak judul="Karyawan menurut status kerja">{isi(jenis, "Belum ada data karyawan.", <BatangNama testId="hr-analytics-jenis" rows={jenis} satuan="orang" />)}</Kotak>
        <Kotak judul={`Kehadiran ${namaBulan(bulan)}`} bantuan={`${att.total ?? 0} catatan absensi. Telat ikut dihitung hadir.`}>
          {isi(kehadiran, "Belum ada absensi bulan ini.", <BatangNama testId="hr-analytics-kehadiran" rows={kehadiran} satuan="hari" />)}
        </Kotak>
        <Kotak judul="Lembur enam bulan">{isi(lembur, "Belum ada lembur disetujui.", <BatangNama testId="hr-analytics-lembur" rows={lembur} satuan="jam" />)}</Kotak>
        <Kotak judul="Biaya gaji enam bulan" testId="hr-analytics-gaji" bantuan="Hanya penggajian yang sudah diposting ke pembukuan yang dihitung.">
          <ResponsiveTable testId="hr-analytics-gaji-tabel" rows={trenGaji} rowKey="period" what="bulan" loading={memuat} empty="Belum ada penggajian terposting."
            columns={[
              { key: "period", header: "Bulan", mobile: "title", render: (p) => namaBulan(p.period) },
              { key: "employees", header: "Karyawan", align: "right", render: (p) => (p.ada ? p.employees : BELUM) },
              { key: "gross", header: "Bruto", align: "right", render: (p) => (p.ada ? rupiah(p.gross) : BELUM) },
              { key: "net", header: "Bersih", align: "right", mobile: "amount", render: (p) => (p.ada ? <span className="font-semibold">{rupiah(p.net)}</span> : BELUM) },
            ]} />
        </Kotak>
        <Kotak judul={`Kewajiban dan perputaran ${namaBulan(bulan)}`} testId="hr-analytics-statutory">
          <AngkaPendukung items={[
            { nama: "BPJS bagian karyawan", nilai: gaji(stat.bpjs_emp) },
            { nama: "BPJS bagian perusahaan", nilai: gaji(stat.bpjs_er) },
            { nama: "Utang BPJS", nilai: gaji(stat.bpjs_total), testId: "kpi-bpjs" },
            { nama: "Utang PPh 21", nilai: gaji(stat.pph21), testId: "kpi-pph21" },
            { nama: "Karyawan aktif", nilai: angka(memuat, `${tn.headcount ?? 0} orang`) },
            { nama: "Karyawan baru", nilai: angka(memuat, `${tn.new_hires ?? 0} orang`) },
            { nama: "Karyawan keluar", nilai: angka(memuat, `${tn.separations ?? 0} orang`) },
            { nama: "Tingkat perputaran", nilai: angka(memuat, formatPct(tn.turnover_rate ?? 0, 1, { trim: true })) },
          ]} />
          {tn.missing_separation_date > 0 && <p className="mt-3 text-fs-13 text-kn-warning-text" data-testid="hr-turnover-missing-sep">{tn.missing_separation_date} karyawan nonaktif belum diisi tanggal keluar, jadi tidak dihitung dalam perputaran.</p>}
          {!memuat && !hasPayroll && <p className="mt-3 text-fs-13 text-kn-text-2">BPJS dan PPh 21 belum ada karena {alasanGaji.charAt(0).toLowerCase() + alasanGaji.slice(1)} untuk {namaBulan(bulan)}.</p>}
        </Kotak>
      </div>
    </div>
  );
}
