/**
 * DesignerReportPanel — FASE D · **Rapor Desainer** dari permintaan desain: berapa ditugaskan, selesai, direvisi, rata-rata
 * hari kerja dan bintang per desainer. Semua dihitung server (`GET /api/design/reports/by-designer`) supaya sama dengan papan.
 * `saring` = kotak cari & lini milik layar pemanggil (satu bilah).
 */
import { useCallback, useEffect, useState } from "react";
import KNMonthPicker from "@/components/KNMonthPicker";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import { ListToolbar, MetricRow } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import { actorLabel } from "../../utils/actorLabel";   // audit UI 24 Okt — akun teknis tidak tampil mentah
import { cakupan, DaftarNilai } from "../purchasing/daftarBagian";
import { apiText, designerReport } from "./designRequestsApi";

const koma = (v) => (v === null || v === undefined ? "—" : String(v).replace(".", ","));

export default function DesignerReportPanel({ selectedEntity = "all", line = "", search = "", saring = null }) {
  const [period, setPeriod] = useState("");
  const [data, setData] = useState({ items: [], totals: {} });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pilih, setPilih] = useState(null);
  const term = search.trim().toLowerCase();
  const items = (data.items || []).filter((r) => !term || String(r.designer || "").toLowerCase().includes(term));

  const load = useCallback(async () => {
    setLoading(true);
    try { setData(await designerReport({ ...(period ? { period } : {}), ...(line ? { line } : {}), ...cakupan(selectedEntity) })); setError(""); }
    catch (e) { setError(apiText(e, "Rapor desainer belum bisa dimuat.")); }
    finally { setLoading(false); }
  }, [period, line, selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const t = data.totals || {};
  const un = data.unassigned;   // G5-37 — permintaan tanpa desainer, dipisah dari baris desainer
  const kartu = (label, value, tid, x = {}) => ({ label, value: String(value ?? 0), testId: tid, ...x });
  return (
    <div data-testid="designer-report-panel">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="dsr-report-error" />
      <MetricRow testId="dsr-report-total" items={[kartu("Permintaan", t.requests, "dsr-report-requests"), kartu("Diserahkan", t.delivered, "dsr-report-delivered"),
        kartu("Disetujui", t.approved, "dsr-report-approved", { hint: `${t.revision ?? 0} kali direvisi` }), kartu("Lewat tenggat", t.overdue, "dsr-report-overdue", { tone: "var(--kn-danger-text)" })]} />
      <ListToolbar testId="designer-kpi-dsr-toolbar" count={`${items.length} desainer`}>
        {saring}
        <div className="w-[170px] max-sm:w-full"><KNMonthPicker data-testid="dsr-report-period" value={period} onChange={setPeriod} /></div>
      </ListToolbar>
      {un && un.requests > 0 && (
        <p className="mb-2 text-fs-13 text-kn-warning-text" data-testid="dsr-report-unassigned">{un.requests} permintaan belum ditugaskan ke desainer{un.overdue ? `, ${un.overdue} di antaranya lewat tenggat` : ""}. Tidak dihitung sebagai rapor siapa pun.</p>
      )}
      <ResponsiveTable testId="dsr-report" what="desainer" rows={items} rowKey={(r) => r.designer_id || "none"} loading={loading} onRowClick={setPilih} filtered={Boolean(term)}
        empty="Belum ada angka untuk waktu ini. Rapor terisi sesudah ada permintaan desain yang ditugaskan."
        columns={[
          { key: "designer", header: "Desainer", mobile: "title", render: (r) => <span className="font-semibold">{actorLabel(r.designer)}</span> },
          { key: "assigned", header: "Ditugaskan", align: "right", priority: 1 },
          { key: "approved", header: "Disetujui", align: "right", priority: 2 },
          { key: "revision", header: "Direvisi", align: "right", priority: 4 },
          { key: "overdue", header: "Lewat tenggat", align: "right", priority: 3, render: (r) => (r.overdue > 0 ? <span className="font-semibold text-kn-danger-text">{r.overdue}</span> : 0) },
          { key: "acc_rate_pct", header: "Persen disetujui", align: "right", mobile: "amount", render: (r) => <b>{koma(r.acc_rate_pct ?? 0)}%</b> },
        ]} />
      <DetailPopup open={!!pilih} onClose={() => setPilih(null)} title={pilih ? actorLabel(pilih.designer) : ""} subtitle="Permintaan desain" maxWidth="max-w-xl" testId="dsr-report-detail">
        {pilih && <DaftarNilai isi={[["Ditugaskan", pilih.assigned || 0], ["Dikerjakan", pilih.in_progress || 0], ["Diserahkan", pilih.delivered || 0], ["Disetujui", pilih.approved || 0], ["Direvisi", pilih.revision || 0],
          ["Lewat tenggat", pilih.overdue || 0], ["Rata-rata hari", koma(pilih.avg_days)], ["Rata-rata bintang", koma(pilih.avg_stars)], ["Persen disetujui", `${koma(pilih.acc_rate_pct ?? 0)}%`]]} />}
      </DetailPopup>
    </div>
  );
}
