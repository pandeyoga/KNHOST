/**
 * DesignerKpiView (PS-18) — layar utama menu **Desainer › KPI Desainer**.
 *
 * Menjawab tiga pertanyaan pemilik tanpa satu pun angka diisi tangan:
 *   1. Desainer mana yang paling bisa diandalkan? (nilai komposit + peringkat)
 *   2. Siapa yang sering terlambat atau sering diulang kerjanya? (tepat waktu / diulang)
 *   3. Pekerjaan mana yang SEKARANG menggantung lewat tenggat, dan sudah dinaikkan
 *      ke siapa? (papan eskalasi aktif — bukan sekadar tanda merah)
 *
 * Menu ini SENGAJA dipisah dari menu R&D (keputusan pemilik): R&D mengurus
 * spesifikasi & permintaan sample, Desainer mengurus orang & karyanya.
 *
 * Fase 3 · P6 (D-08, keputusan pemilik 26 Okt) — SATU tempat menilai tim: PageTabs **Skor & SLA** (isi lama)
 * | **Pekerjaan DSR** (`DesignerReportPanel`, dulu tab "Rapor Desainer" di Permintaan Desain). Tautan
 * "Rapor desainer" di Permintaan Desain membuka layar ini dengan preset `{ tab: "dsr" }`. Angka milik
 * sendiri (desainer) ada di Profil Saya › KPI Saya.
 *
 * G7-L2 — peringkat di paling atas (satu baris per orang, satu angka); ronde terlambat, grafik per bulan, dan pekerjaan
 * permintaan desain masing-masing punya tab sendiri. Delapan kartu angka menjadi empat; sisanya ada di jendela tiap orang.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Download } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import LineFilter from "../../components/LineFilter";
import { MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import { can } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import { askChoice, askConfirm } from "../../services/confirmService";
import { actorLabel, isTechActor } from "../../utils/actorLabel";
import { notifySuccess } from "../../utils/feedback";
import { formatCurrency, formatDate } from "../../utils/formatters";
import DesignerReportPanel from "../design/DesignerReportPanel";
import { cakupan } from "../purchasing/daftarBagian";
import { errMsg } from "../rnd/rndMeta";
import { openConfig } from "../settings/config/configDeepLink";
import { designerKpi, downloadDesignerKpi, downloadDesignerReport, runSlaEscalation, saveBlob, slaBoard } from "./designerApi";
import DesignerKpiTable from "./DesignerKpiTable";
import DesignerKpiTrendChart from "./DesignerKpiTrendChart";
import DesignerSlaPanel from "./DesignerSlaPanel";
import DesignScoreTrendChart from "./DesignScoreTrendChart";
import { gradeFormula, num, PERIOD_OPTIONS } from "./designerMeta";

const TABS = [
  { key: "score", label: "Nilai desainer", testId: "designer-kpi-tab-score" },
  { key: "telat", label: "Ronde terlambat", testId: "designer-kpi-tab-telat" },
  { key: "tren", label: "Per bulan", testId: "designer-kpi-tab-tren" },
  { key: "dsr", label: "Permintaan desain", testId: "designer-kpi-tab-dsr" },
];
const tabOf = (p) => (TABS.some((t) => t.key === p?.tab) ? p.tab : null);
/** Nama berkas dari server; cadangannya bila kepala jawabannya tidak terbaca. */
const namaBerkas = (res, cadangan) => ((String(res.headers?.["content-disposition"] || "").match(/filename=([^;]+)/i) || [])[1] || cadangan).trim();

export default function DesignerKpiView({ currentUser, selectedEntity }) {
  const preset = useViewPreset("designer-kpi", (p) => { const t = tabOf(p); if (t) setTab(t); });
  const [tab, setTab] = useState(() => tabOf(preset) || "score");
  const [dsrLine, setDsrLine] = useState("");
  const [dsrSearch, setDsrSearch] = useState("");
  const [period, setPeriod] = useState("30d");
  const [report, setReport] = useState(null);
  const [board, setBoard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [runInfo, setRunInfo] = useState(null);
  const [division, setDivision] = useState(""); // "" = semua divisi (PS-17)
  const [exporting, setExporting] = useState(false);
  const [reportBusy, setReportBusy] = useState("");
  const [reportModal, setReportModal] = useState(null); // {designer, note, galat} | null

  // PR-T7 — bobot nilai (kunci rnd.kpi_weight*) & eskalasi SLA (POST /rnd/sla/escalate) = `rnd.manage`.
  const canManage = can(currentUser?.permissions, "rnd", "manage");

  const params = useMemo(() => cakupan(selectedEntity), [selectedEntity]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [rep, brd] = await Promise.all([
        designerKpi({ ...params, period, division }),
        slaBoard(params).catch(() => null),
      ]);
      setReport(rep || null);
      setBoard(brd || null);
      setError("");
    } catch (e) {
      setError(errMsg(e, "Nilai desainer belum bisa dimuat."));
    } finally {
      setLoading(false);
    }
  }, [params, period, division]);

  useEffect(() => { load(); }, [load]);

  /** Unduh laporan untuk rapat bulanan — angka sama dengan layar. */
  async function download() {
    const format = await askChoice({ title: "Unduh nilai desainer", message: `Waktu: ${report?.period_label || ""}`,
      choices: [{ key: "xlsx", label: "Excel" }, { key: "pdf", label: "PDF siap cetak" }, { key: "csv", label: "CSV" }] });
    if (!format) return;
    setExporting(true);
    try {
      const res = await downloadDesignerKpi({ ...params, period, format });
      const name = namaBerkas(res, `kpi-desainer-${period}.${format}`);
      saveBlob(res.data, name);
      notifySuccess(`Berkas ${name} diunduh`);
    } catch (e) { setError(errMsg(e, "Laporan nilai desainer belum bisa diunduh.")); }
    finally { setExporting(false); }
  }

  /** Unduh RAPOR 1 halaman (PDF) untuk SATU desainer — dengan catatan evaluasi opsional. */
  async function downloadReport(designer, note = "") {
    setReportBusy(designer);
    try {
      const res = await downloadDesignerReport({ ...params, period, designer, note });
      const name = namaBerkas(res, `rapor-${designer}.pdf`);
      saveBlob(res.data, name);
      notifySuccess(`Rapor ${designer} diunduh`);
      setReportModal(null);
    } catch (e) { setReportModal((m) => (m ? { ...m, galat: errMsg(e, `Rapor ${designer} belum bisa diunduh.`) } : m)); }
    finally { setReportBusy(""); }
  }

  async function escalateNow() {
    // UAT 24 Okt (audit UI tahap 2) — G5-38: "Kirim peringatan sekarang" mengirim notifikasi/WA ke manajer →
    // minta konfirmasi dulu (dulu langsung jalan).
    const ok = await askConfirm({
      title: "Kirim peringatan sekarang?",
      message: "Peringatan untuk ronde sample yang lewat tenggat dikirim ke manajer (dan admin bila sudah lama). Satu ronde hanya diperingatkan sekali per hari.",
      confirmLabel: "Kirim peringatan",
    });
    if (!ok) return;
    setBusy(true);
    setRunInfo(null);
    try {
      const run = await runSlaEscalation();
      const created = Number(run?.created || 0);
      setRunInfo({
        ok: run?.status === "success",
        message: run?.status === "success"
          ? (created > 0
            ? `${created} peringatan terkirim. ${run?.detail || ""}`
            : `Tidak ada peringatan baru: ${run?.detail || "semua sudah dikirim hari ini"}. `
              + "Satu ronde hanya diperingatkan sekali per hari.")
          : `Peringatan belum terkirim: ${run?.error || "sebabnya tidak diketahui"}`,
      });
      await load();
    } catch (e) {
      setRunInfo({ ok: false, message: errMsg(e, "Peringatan belum terkirim.") });
    } finally {
      setBusy(false);
    }
  }

  // Audit UI 24 Okt (048) — akun teknis (system-seed) bukan desainer: tidak diperingkat & tidak dihitung
  // "Desainer aktif". Peringkat dinomori ulang mengikuti urutan nilai komposit dari server.
  const items = (report?.items || []).filter((r) => !isTechActor(r.designer)).map((r, i) => ({ ...r, rank: i + 1 }));
  const techCount = (report?.items || []).length - items.length;
  const sum = report?.summary || {};
  const w = report?.weights || null;
  const periodOpts = (report?.period_options?.length ? report.period_options : PERIOD_OPTIONS).map((o) => ({ key: o.value, label: o.label }));
  const divisi = (report?.divisions_present || []).map((d) => ({ key: d.id, label: d.name }));
  const telat = (board?.items || []).length;
  const rentang = report?.from_date ? ` (${formatDate(report.from_date)} s.d. ${formatDate(report.to_date)})` : "";

  return (
    <div className="view-container" data-testid="designer-kpi-view">
      <PageHeader title={<span data-testid="designer-kpi-title">KPI Desainer</span>}
        help={`Angka dihitung dari ronde sample dan versi desain yang disetor, tidak ada yang diketik. ${w ? gradeFormula(w) : ""} Bagian yang belum ada datanya tidak dihitung nol. Akun sistem tidak ikut diperingkat.`} />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="designer-kpi-error" />
      <PageTabs testId="designer-kpi-tabs" value={tab} onChange={setTab} tabs={TABS.map((t) => (t.key === "telat" && telat ? { ...t, count: telat } : t))} ariaLabel="KPI Desainer" />

      {tab === "score" && (
        <>
          <MetricRow testId="designer-kpi-summary" items={[
            { label: "Ronde dikerjakan", value: String(sum.rounds ?? 0), hint: `${Math.max(0, (sum.designers ?? 0) - techCount)} desainer`, testId: "designer-kpi-summary-rounds" },
            { label: "Tepat waktu", value: num(sum.on_time_pct, "%"), hint: `${num(sum.rework_pct, "%")} diulang` },
            { label: "Lewat tenggat sekarang", value: String(sum.overdue_now ?? 0), tone: "var(--kn-danger-text)", onClick: () => setTab("telat"), testId: "designer-kpi-summary-overdue" },
            { label: "Nilai desain (0–2)", value: sum.design_avg_score == null ? "—" : String(sum.design_avg_score).replace(".", ","), testId: "designer-kpi-summary-design-score",
              hint: `${sum.design_versions ?? 0} versi, ${sum.design_acc ?? 0} disetujui, ${sum.design_revisions ?? 0} direvisi` },
          ]} />
          <DesignerKpiTable items={items} telat={board?.items || []} loading={loading && !report} downloadingReport={reportBusy}
            onDownloadReport={(designer) => setReportModal({ designer, note: "", galat: "" })}
            alat={<>
              {canManage && <Button testId="designer-kpi-policy-button" onClick={() => openConfig({ group: "rnd", key: "rnd.kpi_weight" })}>Ubah bobot nilai</Button>}
              <Button icon={Download} testId="designer-kpi-export" onClick={download} disabled={exporting}>{exporting ? "Menyiapkan…" : "Unduh"}</Button>
            </>}
            saring={<>
              <FilterSelect testId="designer-kpi-period" ariaLabel="Waktu" value={period} onChange={(v) => setPeriod(v || "30d")} options={periodOpts} />
              {/* G5-38: saringan divisi hanya tampil bila ada divisi. */}
              {divisi.length > 0 && <FilterSelect testId="designer-kpi-division" ariaLabel="Divisi" value={division} onChange={(v) => setDivision(v || "")} options={[{ key: "", label: "Semua divisi" }, ...divisi]} />}
            </>} />
          <p className="text-fs-13 text-kn-text-2" data-testid="designer-kpi-period-note">{report?.period_label || "Memuat"}{rentang}. Biaya sample {formatCurrency(sum.cost_total || 0)}.</p>
        </>
      )}
      {tab === "telat" && <DesignerSlaPanel board={board} loading={loading && !board} busy={busy} canManage={canManage} onEscalate={escalateNow} runInfo={runInfo} />}
      {tab === "tren" && (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2 [&>section]:min-w-0" data-testid="designer-kpi-trend-row">
          <DesignerKpiTrendChart params={params} testId="designer-kpi-trend" />
          <DesignScoreTrendChart params={params} testId="design-score-trend" />
        </div>
      )}
      {tab === "dsr" && (
        <DesignerReportPanel selectedEntity={selectedEntity} line={dsrLine} search={dsrSearch}
          saring={<>
            <SearchInput testId="designer-kpi-dsr-search" placeholder="Cari nama desainer" value={dsrSearch} onChange={setDsrSearch} />
            <LineFilter value={dsrLine} onChange={setDsrLine} storageKey="designer-kpi-dsr" allowed={currentUser?.allowed_line_codes} testId="designer-kpi-dsr-line" />
          </>} />
      )}

      <FormModal open={!!reportModal} onClose={() => !reportBusy && setReportModal(null)} title={`Rapor PDF ${reportModal ? actorLabel(reportModal.designer) : ""}`} size="md" testId="designer-report-modal"
        subtitle="Catatan muncul di rapor, siap ditandatangani." busy={Boolean(reportBusy)} error={reportModal?.galat}
        onSubmit={() => downloadReport(reportModal.designer, reportModal.note)} submitLabel={reportBusy ? "Menyiapkan…" : "Unduh PDF"} submitTestId="designer-report-download" cancelTestId="designer-report-cancel">
        {reportModal && (
          <label className="block">
            <span className="field-label">Catatan (boleh kosong)</span>
            <textarea data-testid="designer-report-note" value={reportModal.note} maxLength={1200} rows={5} onChange={(e) => setReportModal((m) => ({ ...m, note: e.target.value }))}
              placeholder="Contoh: warna makin konsisten, hasil perlu disetor lebih cepat." className="field !h-auto w-full resize-y" />
            <span className="mt-1 block text-fs-12 text-kn-text-2">{reportModal.note.length} dari 1200 huruf</span>
          </label>
        )}
      </FormModal>
    </div>
  );
}
