// ─── Shared helpers untuk modul Digitalisasi Formulir Sukacita ───────────────
// Petty Cash: Pengajuan Dana (PD) · Pertanggungjawaban (Settlement) · Kendaraan.
// SSOT status label/tone + StatusPill + konstanta. Fungsi CETAK (print) dokumen
// dipindah ke utils/docPrint.js (self-contained, di luar scan UX baseline).
import { Ban, Banknote, CheckCheck, CheckCircle2, Clock, FilePen, Send, XCircle } from "lucide-react";
import { formatDate, todayWib } from "../../utils/formatters";
import StatusBadge from "../../components/StatusBadge";   // Kas & Bank 4 — lencana tenggat LPJ (ikon + teks + token)
import { docStatusLabel } from "../../utils/docStatus";
export {
  printCashAdvance, printTandaTerima, printSettlement, terbilang, printHTML,
} from "../../utils/docPrint";

// ─── Status Cash Advance (Form PD) ───────────────────────────────────────────
// PK-24 — status = ikon + teks + warna (KN_37 §1.3); `icon` dipakai `StatusPill`.
export const CA_STATUS = {
  draft:            { label: "Draf",                 cls: "pill-muted", icon: FilePen },
  pending_atasan:   { label: "Menunggu Atasan",       cls: "pill-warning", icon: Clock },
  pending_pimpinan: { label: "Menunggu Pimpinan",     cls: "pill-warning", icon: Clock },
  pending_finance:  { label: "Menunggu Keuangan",     cls: "pill-warning", icon: Clock },
  approved:         { label: "Disetujui",             cls: "pill-info", icon: CheckCircle2 },
  disbursed:        { label: "Dicairkan",             cls: "pill-info", icon: Banknote },
  settled:          { label: "Selesai (LPJ)",         cls: "pill-success", icon: CheckCheck },
  rejected:         { label: "Ditolak",               cls: "pill-danger", icon: XCircle },
  cancelled:        { label: "Dibatalkan",            cls: "pill-muted", icon: Ban },   // Kas & Bank 4 — Batalkan PD
};

// PK-24 — `approved` = disetujui, jurnalnya belum terbit (gagal → Keuangan › Posting Gagal).
export const STL_STATUS = {
  draft:        { label: "Draf",                cls: "pill-muted", icon: FilePen },
  submitted:    { label: "Diajukan",            cls: "pill-warning", icon: Send },
  approved:     { label: "Menunggu jurnal",     cls: "pill-info", icon: Clock },
  posted_to_gl: { label: "Terposting GL",       cls: "pill-success", icon: CheckCheck },
  rejected:     { label: "Ditolak",             cls: "pill-danger", icon: XCircle },
  cancelled:    { label: "Dibatalkan",          cls: "pill-muted", icon: XCircle },   // PP-41
};

// Urutan tahap approval PD (untuk timeline & progress).
export const CA_STAGE_ORDER = ["pending_atasan", "pending_pimpinan", "pending_finance", "approved"];
export const CA_STAGE_LABEL = {
  atasan: "Atasan Langsung",
  pimpinan: "Pimpinan",
  finance: "Bagian Keuangan",
};

export const SATUAN_OPTIONS = [
  { value: "unit", label: "Unit" },
  { value: "roll", label: "Roll" },
  { value: "yard", label: "Yard" },
  { value: "kg", label: "Kg" },
  { value: "meter", label: "Meter" },
  { value: "paket", label: "Paket" },
  { value: "lembar", label: "Lembar" },
  { value: "hari", label: "Hari" },
];

export function StatusPill({ status, map = CA_STATUS, testId }) {
  const s = map[status] || { label: docStatusLabel(status) || "—", cls: "pill-muted" };
  const Icon = s.icon;
  return (
    <span data-testid={testId} className={`status-pill ${s.cls} inline-flex items-center gap-1 whitespace-nowrap`}>
      {Icon && <Icon size={12} aria-hidden="true" />}{s.label}
    </span>
  );
}

// PK-42 (UX-18) — satu pemformat tanggal WIB bersama (`utils/formatters`); dulu zona perangkat / bentuk sendiri.
export const fmtDate = (s) => formatDate(s);

// ─── Kas & Bank 4 (C7) — pemegang uang & tenggat LPJ (bidang turunan server, Tugas 2) ────────────────────────────────
/** Nama pemegang uang PD (`pemegang.nama`; PD lama tanpa bidang = pembuatnya). */
export const namaPemegang = (ca) => ca?.pemegang?.nama || ca?.created_by || "";

/** "Andi Sopir (karyawan)" bila pemegangnya karyawan HR yang dipilih pembuat PD; selain itu nama pengguna saja. */
export const pemegangTeks = (ca) => {
  const nama = namaPemegang(ca) || "—";
  return ca?.pemegang?.jenis === "karyawan" ? `${nama} (karyawan)` : nama;
};

/** Tanggal ringkas WIB untuk lencana: "5 Des" (tahun berjalan) / "3 Jan 2027" (tahun lain). Tak sah → teks asal. */
export function tanggalRingkas(iso, hariIni = todayWib()) {
  const d = new Date(String(iso || "").slice(0, 10));
  if (Number.isNaN(d.getTime())) return String(iso || "");
  const tahunLain = String(iso).slice(0, 4) !== String(hariIni).slice(0, 4);
  const tahun = tahunLain ? { year: "numeric" } : {};
  return d.toLocaleDateString("id-ID", { timeZone: "Asia/Jakarta", day: "numeric", month: "short", ...tahun });
}

/**
 * Lencana tenggat LPJ dari bidang server (`lpj_jatuh_tempo`, `tenggat_status` aman|jatuh_tempo_besok|lewat|terpenuhi,
 * `tenggat_hari_lewat`) → `{teks, nada: aman|segera|lewat, judul}`; null bila PD belum cair atau LPJ sudah memenuhi
 * tenggat (diajukan/disetujui/terjurnal). Status = keputusan server; layar hanya menambah "hari ini" (hari-H = aman).
 */
export function tenggatLencana(r, hariIni = todayWib()) {
  const jt = r?.lpj_jatuh_tempo;
  const st = r?.tenggat_status;
  if (!jt || !st || st === "terpenuhi") return null;
  const tgl = tanggalRingkas(jt, hariIni);
  const lengkap = formatDate(jt);
  if (st === "lewat") {
    const n = Math.max(Number(r.tenggat_hari_lewat) || 0, 1);
    return { teks: `Lewat ${n} hari`, nada: "lewat", judul: `LPJ lewat tenggat ${n} hari (jatuh tempo ${lengkap})` };
  }
  if (st === "jatuh_tempo_besok") {
    return { teks: `LPJ jatuh tempo besok, ${tgl}`, nada: "segera", judul: `LPJ jatuh tempo ${lengkap}` };
  }
  if (String(jt).slice(0, 10) === hariIni) {
    return { teks: "LPJ jatuh tempo hari ini", nada: "segera", judul: `LPJ jatuh tempo ${lengkap}` };
  }
  return { teks: `LPJ jatuh tempo ${tgl}`, nada: "aman", judul: `LPJ jatuh tempo ${lengkap}` };
}

const NADA_TENGGAT = {
  lewat: { tone: "danger", icon: "alert" },
  segera: { tone: "warning", icon: "clock" },
  aman: { tone: "info", icon: "clock" },
};

/** Lencana tenggat LPJ = `StatusBadge` (ikon + teks + warna token); tidak menggambar apa pun bila `tenggatLencana` null. */
export function TenggatBadge({ row, testId }) {
  const l = tenggatLencana(row);
  if (!l) return null;
  const { tone, icon } = NADA_TENGGAT[l.nada];
  return <StatusBadge tone={tone} icon={icon} label={l.teks} title={l.judul} testId={testId} className="whitespace-nowrap" />;
}
