import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { FileText, ChevronDown, ChevronUp } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import { rp, openPayslipPdf, runTypeLabel, slipGroups } from "./payrollUtils";
import { formatDate, formatPeriod } from "../../utils/formatters";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import Button from "../../components/Button";

// PY-T5 — kartu "Slip Gaji Saya" di Profil Saya (menggantikan "Slip Gaji Terakhir"). Server hanya mengirim slip yang
// sudah TERBIT bagi pemiliknya (`hr.slip_swalayan_sejak` PT: bawaan setelah gaji dibayar) — layar tidak menyaring lagi.
// Isi: ringkasan slip terakhir + riwayat per tahun (pemilih tahun dari `years`), tiap baris bisa dibuka menjadi rincian
// komponen pendapatan, potongan, gaji bersih, dan PDF per baris; ringkasan di atas riwayat, dan di
// samping kirinya mulai 1280 px.
export const TEKS_GALAT = "Slip belum bisa dimuat.";
export const TEKS_KOSONG = "Belum ada slip gaji yang terbit.";
export const ketKosong = (since) => (since === "disahkan"
  ? "Slip muncul setelah penggajian disahkan." : "Slip muncul setelah gaji dibayar.");

const GRUP_SLIP = ["pendapatan", "potongan"];

function StatusBayar({ slip, testId }) {
  return slip.paid_date || slip.status === "paid"
    ? <StatusBadge tone="success" icon="check" label={["Dibayar", slip.paid_date && formatDate(slip.paid_date)].filter(Boolean).join(" ")} testId={testId} />
    : <StatusBadge tone="warning" icon="clock" label="Belum dibayar" testId={testId} />;
}

/** Rincian komponen satu slip: Pendapatan · Potongan, lalu Gaji bersih. */
export function SlipRincian({ slip, testId }) {
  const groups = slipGroups(slip).filter((g) => GRUP_SLIP.includes(g.key));
  return (
    <div data-testid={testId}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {groups.map((g) => (
          <div key={g.key} data-testid={`${testId}-${g.key}`}>
            <p className="text-fs-12 font-semibold text-kn-text-2 mb-1">{g.label}</p>
            {g.rows.length === 0 ? (
              <p className="text-fs-13 text-kn-text-2">—</p>
            ) : g.rows.map((c, i) => (
              <div key={`${c.code}-${i}`} className="flex items-start justify-between gap-3 text-fs-13 py-0.5">
                <span className="min-w-0 break-words">{c.label || c.name || c.code}</span>
                <span className="tabular-nums whitespace-nowrap">{rp(c.amount)}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
      <div className="mt-2 pt-2 border-t border-kn-divider flex items-center justify-between gap-3 text-fs-14 font-bold">
        <span>Gaji bersih</span>
        <span className="tabular-nums" data-testid={`${testId}-net`}>{rp(slip.net)}</span>
      </div>
    </div>
  );
}

export function MyPayslipCard() {
  const [data, setData] = useState(null);
  const [latest, setLatest] = useState(null);
  const [year, setYear] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState({});
  const [busy, setBusy] = useState("");
  const [pdfErr, setPdfErr] = useState("");
  const first = useRef(true);

  useEffect(() => { load(null); }, []); // eslint-disable-line
  async function load(y) {
    setLoading(true); setError(false);
    try {
      const r = await axios.get(`${API}/hr/payslips/me`, { params: y ? { year: y } : {} });
      const d = r.data || {};
      const years = d.years || [];
      // Tahun berjalan belum punya slip (mis. awal Januari) → buka tahun terbaru yang punya slip.
      if (first.current && !y && (d.payslips || []).length === 0 && years.length > 0 && !years.includes(d.year)) {
        first.current = false;
        await load(years[0]);
        return;
      }
      if (first.current || (years.length > 0 && Number(d.year) === years[0])) setLatest((d.payslips || [])[0] || null);
      first.current = false;
      setData(d); setYear(d.year ?? y); setOpen({});
    } catch (_) {
      setError(true);
    } finally {
      setLoading(false);
    }
  }
  async function openPdf(id) {
    setBusy(id); setPdfErr("");
    try { await openPayslipPdf(id); } catch (_) { setPdfErr("Slip PDF belum bisa dibuka. Coba lagi."); } finally { setBusy(""); }
  }

  const slips = data?.payslips || [];
  const years = data?.years || [];
  const kosong = !error && data && years.length === 0 && slips.length === 0;
  return (
    <Kotak judul="Slip Gaji Saya" testId="ess-payslip-card">
        {loading && !data ? (
          <p className="text-fs-13 text-kn-text-2 py-3" data-testid="ess-payslip-loading">Memuat slip…</p>
        ) : error ? (
          <ErrorNotice message={TEKS_GALAT} onRetry={() => load(year)} testId="ess-payslip-error" />
        ) : kosong ? (
          <div className="py-3" data-testid="ess-payslip-empty">
            <p className="text-fs-14 font-semibold">{TEKS_KOSONG}</p>
            <p className="text-fs-13 text-kn-text-2 mt-0.5" data-testid="ess-payslip-empty-hint">{ketKosong(data?.visible_since)}</p>
          </div>
        ) : (
          <>
          <ErrorNotice message={pdfErr} onDismiss={() => setPdfErr("")} testId="ess-payslip-pdf-error" />
          <div className={`grid grid-cols-1 gap-4 ${latest ? "xl:grid-cols-[minmax(0,260px)_minmax(0,1fr)]" : ""}`}>
            {latest && (
              <div className="self-start sm:flex sm:items-end sm:justify-between sm:gap-4 xl:block xl:border-r xl:border-kn-divider xl:pr-4"
                data-testid="ess-payslip-latest">
                <div className="min-w-0">
                <p className="text-fs-13 text-kn-text-2">
                  Periode {formatPeriod(latest.period)}{latest.run_type && latest.run_type !== "regular" ? `, ${runTypeLabel(latest.run_type)}` : ""}
                </p>
                <p className="text-fs-12 text-kn-text-2 mt-1">Gaji bersih diterima</p>
                <p className="text-fs-20 font-semibold tabular-nums text-kn-text" data-testid="ess-payslip-latest-net">{rp(latest.net)}</p>
                <p className="text-fs-13 text-kn-text-2 mt-0.5" data-testid="ess-payslip-latest-paid">
                  {latest.paid_date ? `Dibayar ${formatDate(latest.paid_date)}` : "Belum dibayar"}
                </p>
                </div>
                <Button jenis="utama" icon={FileText} className="w-full sm:w-auto xl:w-full mt-2 sm:mt-0 xl:mt-2" testId="ess-payslip-pdf" disabled={!!busy} onClick={() => openPdf(latest.id)}>{busy === latest.id ? "Membuka…" : "Lihat slip (PDF)"}
                </Button>
              </div>
            )}
            <div className="min-w-0" data-testid="ess-payslip-history">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <h3 className="text-fs-14 font-bold">Riwayat slip</h3>
                <FilterChips testId="ess-payslip-years" ariaLabel="Pilih tahun slip" value={year}
                  onChange={(y) => y && y !== year && load(y)}
                  options={years.map((y) => ({ key: y, label: String(y) }))} />
              </div>
              <ResponsiveTable testId="ess-payslip-table" rows={slips} rowTestId={(s) => `ess-payslip-row-${s.id}`} loading={loading} what="slip"
                empty={<span data-testid="ess-payslip-year-empty">Tidak ada slip yang terbit di tahun {year}.</span>} columns={[
                  { key: "period", header: "Periode", mobile: "title", render: (s) => <b>{formatPeriod(s.period)}</b> },
                  { key: "run_type", header: "Jenis", mobile: "subtitle", render: (s) => <span data-testid={`ess-payslip-type-${s.id}`}>{runTypeLabel(s.run_type)}</span> },
                  { key: "bayar", header: "Dibayar", mobile: "badge", render: (s) => <StatusBayar slip={s} testId={`ess-payslip-paid-${s.id}`} /> },
                  { key: "net", header: "Gaji bersih", align: "right", mobile: "amount", render: (s) => <b data-testid={`ess-payslip-net-${s.id}`}>{rp(s.net)}</b> },
                ]} actions={(s) => (
                  <>
                    <Button kecil jenis="teks" icon={open[s.id] ? ChevronUp : ChevronDown} aria-expanded={!!open[s.id]} testId={`ess-payslip-toggle-${s.id}`}
                      onClick={() => setOpen((o) => ({ ...o, [s.id]: !o[s.id] }))}>Rincian</Button>
                    <Button kecil icon={FileText} disabled={!!busy} testId={`ess-payslip-rowpdf-${s.id}`} onClick={() => openPdf(s.id)}>{busy === s.id ? "Membuka…" : "PDF"}</Button>
                  </>)}
                below={(s) => open[s.id] && <SlipRincian slip={s} testId={`ess-payslip-detail-${s.id}`} />} />
            </div>
          </div>
          </>
        )}
    </Kotak>
  );
}
