/**
 * PayslipsView — daftar & rincian slip gaji. PY-T1: dipakai panel "Cari slip" di Proses Gaji (`embedded`), menggantikan
 * tab Slip Gaji (id lama `hr-payslips` = alias ke Proses Gaji; rute cadangan merender Proses Gaji dengan panel terbuka).
 *
 * Rincian slip = DAFTAR KOMPONEN (Pendapatan · Potongan · Tanggungan perusahaan), bukan empat baris tetap; slip lama tanpa
 * komponen disusun dari kolomnya. Cari per nama karyawan atau periode; saringan periode di server. Sumber:
 * GET /api/hr/payslips?entity_id&period · GET /api/hr/payslips/{id}/pdf.
 */
import { useMemo, useState } from "react";
import { FileText, RefreshCw } from "lucide-react";
import apiErrorText from "../../utils/apiError";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { usePagedList } from "../../hooks/usePagedList";
import { rp, pct, recentMonths, openPayslipPdf, runTypeLabel, slipDeductions, slipGroups } from "./payrollUtils";
import { formatPeriod } from "../../utils/formatters";
import { CSV_SLIP, unduhExcel } from "./hrCsv";

const ketPph = (slip, c) => {
  if (c.code !== "PPH21") return "";
  if (slip.pph21_method === "annual_pasal17") return " (hitung ulang tahunan)";
  return c.rate != null ? ` (${pct(Number(c.rate) / 100)})` : "";
};

/** Rincian satu slip: komponen dikelompokkan, total, gaji bersih. Diekspor untuk uji. */
export function SlipDetail({ slip }) {
  const groups = slipGroups(slip);
  return (
    <div data-testid="payslip-detail" className="grid grid-cols-1 gap-4 md:grid-cols-3">
      {groups.map((g) => (
        <section key={g.key} data-testid={`payslip-detail-group-${g.key}`}>
          <h4 className="mb-1 text-fs-14 font-bold">{g.label}</h4>
          {g.rows.length === 0 ? <p className="text-fs-14 text-kn-text-2">—</p> : g.rows.map((c, i) => (
            <div key={`${c.code}-${i}`} className="flex items-start justify-between gap-3 py-0.5 text-fs-14">
              <span className="min-w-0 break-words text-kn-text">{c.label}{ketPph(slip, c)}</span>
              <span className="whitespace-nowrap tabular-nums">{rp(c.amount)}</span>
            </div>
          ))}
        </section>
      ))}
      <div className="border-t border-kn-divider pt-2 text-fs-14 md:col-span-3">
        <div className="flex justify-between"><span>Penghasilan bruto</span><span className="tabular-nums">{rp(slip.gross)}</span></div>
        <div className="mt-1 flex justify-between text-fs-16 font-bold"><span>Gaji bersih diterima</span><span className="tabular-nums" data-testid="payslip-detail-net">{rp(slip.net)}</span></div>
        {slip.pph21_month_detail?.prior_pph21 > 0 && (
          <p className="mt-2 text-fs-13 text-kn-text-2" data-testid={`payslip-pph-month-${slip.id}`}>
            PPh 21 bulan ini {rp(slip.pph21_month)} atas bruto sebulan {rp(slip.pph21_month_detail.tax_gross_month)}, dikurangi {rp(slip.pph21_month_detail.prior_pph21)} yang sudah dipotong di proses sebelumnya.</p>
        )}
      </div>
    </div>
  );
}

/** Jendela rincian slip: dipakai Proses Gaji dan Cari slip (satu jendela yang sama). */
export function SlipPopup({ slip, onClose }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const pdf = async () => {
    setBusy(true); setErr("");
    try { await openPayslipPdf(slip.id); } catch (e) { setErr(apiErrorText(e, "PDF slip gagal dibuka.")); } finally { setBusy(false); }
  };
  return (
    <DetailPopup open={Boolean(slip)} onClose={onClose} testId="payslip-window" maxWidth="max-w-4xl" title={slip?.employee_name || "Slip gaji"}
      subtitle={slip ? [slip.number, formatPeriod(slip.period), runTypeLabel(slip.run_type), slip.ptkp_status && `PTKP ${slip.ptkp_status}`, slip.ter_category && `tarif efektif kategori ${slip.ter_category}`].filter(Boolean).join(", ") : ""}
      actions={slip && <Button kecil icon={FileText} sibuk={busy} testId="payslip-detail-pdf" onClick={pdf}>Buka PDF</Button>}>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="payslip-pdf-error" />
      {slip && <SlipDetail slip={slip} />}
    </DetailPopup>
  );
}

export default function PayslipsView({ selectedEntity }) {
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const [cari, setCari] = useState("");
  const [period, setPeriod] = useState("");
  const [sel, setSel] = useState(null);
  const saring = useMemo(() => ({ ...(semuaPt ? {} : { entity_id: selectedEntity }), ...(period ? { period } : {}) }), [semuaPt, selectedEntity, period]);
  const daftar = usePagedList("/hr/payslips", { params: saring, search: cari, pageSize: 20 });
  const tersaring = Boolean(cari || period);

  return (
    <div data-testid="payslips-view">
      <ListToolbar testId="payslips-bilah" count={daftar.raw ? `${daftar.total} slip` : null}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="payslips-refresh" onClick={daftar.refresh} />}>
        <SearchInput testId="payslips-search" value={cari} onChange={setCari} placeholder="Cari nama karyawan atau nomor slip" />
        <FilterSelect testId="payslips-period" ariaLabel="Periode" value={period} onChange={(v) => setPeriod(v || "")}
          options={[{ key: "", label: "Semua periode" }, ...recentMonths().map((m) => ({ key: m, label: formatPeriod(m) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="payslips-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={daftar.refresh} what="slip gaji"
        rowTestId={(s) => `payslip-row-${s.id}`} onRowClick={setSel} filtered={tersaring} onReset={() => { setCari(""); setPeriod(""); }}
        empty={tersaring ? "Tidak ada slip yang cocok." : <EmptyState compact testId="payslips-empty" title="Belum ada slip gaji." text="Slip terbentuk saat gaji satu periode dihitung." />}
        columns={[
          { key: "employee_name", header: "Karyawan", mobile: "title", render: (s) => <><b className="text-kn-action">{s.employee_name}</b> {semuaPt && <EntityBadge entityId={s.entity_id} />}</> },
          { key: "period", header: "Periode", mobile: "subtitle", render: (s) => formatPeriod(s.period) },
          { key: "run_type", header: "Jenis", mobile: "subtitle", render: (s) => runTypeLabel(s.run_type) },
          { key: "gross", header: "Pendapatan", align: "right", mobile: "field", render: (s) => rp(s.gross) },
          { key: "potongan", header: "Potongan + PPh 21", align: "right", mobile: "field", render: (s) => rp(slipDeductions(s) + Number(s.pph21 || 0)) },
          { key: "net", header: "Gaji bersih", align: "right", mobile: "amount", render: (s) => <b>{rp(s.net)}</b> },
        ]}
        footer={<PaginationBar {...propHalaman(daftar)}
          exportConfig={{ columns: CSV_SLIP, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "slip-gaji" }}
          exportSpec={unduhExcel("hr_payslips", "slip-gaji", [period && ["period", "eq", period]], Boolean(cari))} testId="payslips-pager" label="slip" />} />
      <SlipPopup slip={sel} onClose={() => setSel(null)} />
    </div>
  );
}
