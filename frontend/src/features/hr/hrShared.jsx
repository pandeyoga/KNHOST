// Bagian bersama layar SDM: lencana status (cuti, lembur, kehadiran) dan daftar fakta di jendela rincian.
import HelpTip from "../../components/HelpTip";
import StatusBadge from "../../components/StatusBadge";
import { RUN_STATUS } from "./payrollUtils";

const PENGAJUAN = {
  pending: { tone: "warning", icon: "clock", label: "Menunggu" },
  approved: { tone: "success", icon: "check", label: "Disetujui" },
  rejected: { tone: "danger", icon: "x", label: "Ditolak" },
  cancelled: { tone: "neutral", icon: "ban", label: "Dibatalkan" },
};
const KEHADIRAN = {
  hadir: { tone: "success", icon: "check", label: "Hadir" },
  telat: { tone: "warning", icon: "clock", label: "Telat" },
  flagged: { tone: "danger", icon: "alert", label: "Perlu ditinjau" },
  izin: { tone: "info", icon: "dot", label: "Izin" },
  cuti: { tone: "info", icon: "dot", label: "Cuti" },
  alpha: { tone: "danger", icon: "x", label: "Alpa" },
  libur: { tone: "neutral", icon: "pause", label: "Libur" },
};

const KARYAWAN = {
  active: { tone: "success", icon: "check", label: "Aktif" },
  inactive: { tone: "neutral", icon: "pause", label: "Nonaktif" },
  resigned: { tone: "danger", icon: "x", label: "Keluar" },
};

/** Label status sebagai teks (Unduh CSV). */
export const labelKaryawan = (s) => (KARYAWAN[s || "active"] || KARYAWAN.inactive).label;
export const labelPengajuan = (s) => (PENGAJUAN[s] || PENGAJUAN.pending).label;
export const labelKehadiran = (s) => (KEHADIRAN[s] || KEHADIRAN.hadir).label;

/** Lencana status karyawan. */
export const StatusKaryawan = ({ status, testId }) => <StatusBadge {...(KARYAWAN[status || "active"] || KARYAWAN.inactive)} testId={testId} />;
/** Lencana pengajuan cuti atau lembur. */
export const StatusPengajuan = ({ status, testId }) => <StatusBadge {...(PENGAJUAN[status] || PENGAJUAN.pending)} testId={testId} />;
/** Lencana kehadiran harian. */
export const StatusKehadiran = ({ status, testId }) => <StatusBadge {...(KEHADIRAN[status] || KEHADIRAN.hadir)} testId={testId} />;

const GAJI = {
  draft: { tone: "neutral", icon: "draft" }, pending_approval: { tone: "warning", icon: "clock" }, approved: { tone: "info", icon: "check" },
  posting: { tone: "info", icon: "clock" }, posted: { tone: "warning", icon: "lock" }, paying: { tone: "warning", icon: "clock" },
  paid: { tone: "success", icon: "check" }, cancelled: { tone: "neutral", icon: "ban" }, voiding: { tone: "warning", icon: "clock" }, void: { tone: "danger", icon: "x" },
};
/** Lencana status proses gaji dan slipnya: ikon + teks + warna (label = `RUN_STATUS`, sama dengan server). */
export function StatusGaji({ status, testId }) {
  const kunci = RUN_STATUS[status] ? status : "draft";
  return <StatusBadge {...GAJI[kunci]} label={RUN_STATUS[kunci].label} testId={testId} />;
}

/** Judul satu bagian layar + penjelasan yang dibuka lewat ikon "?"; `children` = tombol di kanan. */
export function JudulBagian({ judul, bantuan, children, testId }) {
  return (
    <div className="mb-2 flex flex-wrap items-center gap-1.5">
      <h3 className="text-fs-16 font-bold text-kn-text" data-testid={testId}>{judul}</h3>
      {bantuan && <HelpTip text={bantuan} label={`Penjelasan ${judul}`} />}
      {children && <span className="ml-auto flex flex-wrap items-center gap-2">{children}</span>}
    </div>
  );
}

/** Daftar nama-isi di jendela rincian; isi kosong ditulis "—". */
export function DaftarFakta({ rows, testId }) {
  return (
    <dl className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)] gap-x-3 gap-y-1.5 text-fs-14" data-testid={testId}>
      {rows.filter(Boolean).map((r) => (
        <div key={r.label} className="contents">
          <dt className="text-kn-text-2">{r.label}</dt>
          <dd className="min-w-0 break-words text-kn-text" data-testid={r.testId}>{r.value === "" || r.value == null ? "—" : r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Pilihan status untuk `FilterSelect`; angkanya dari `counts` jawaban daftar (saringan yang sama). */
export function pilihanStatus(meta, raw, semua = "Semua status") {
  const c = raw?.counts;
  const jumlah = c ? Object.values(c).reduce((n, x) => n + Number(x || 0), 0) : undefined;
  return [{ key: "", label: semua, count: jumlah },
    ...Object.entries(meta).map(([key, label]) => ({ key, label, count: c ? c[key] || 0 : undefined }))];
}
