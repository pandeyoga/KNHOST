/**
 * DesignerKpiTable (PS-18) — peringkat desainer: SATU BARIS PER ORANG, SATU ANGKA.
 *
 * G7-L2 — angka yang ditampilkan dipilih di "Angka" (bawaan Nilai); daftar diurutkan menurut angka itu, jadi "siapa paling
 * sering terlambat" dijawab dengan memilih Terlambat. Klik orangnya = jendela berisi SEMUA angkanya, ronde yang lewat
 * tenggat, dan rapor PDF. Tidak ada angka yang diisi tangan: semua dari ronde sample & versi desain yang disetor.
 */
import { useMemo, useState } from "react";
import { FileText } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatDate } from "../../utils/formatters";
import { actorLabel } from "../../utils/actorLabel";
import { Bagian, DaftarNilai, Samping } from "../purchasing/daftarBagian";
import { nadaPil } from "../rnd/rndMeta";
import { gradeMeta, num } from "./designerMeta";

const koma = (v) => (v === null || v === undefined ? "—" : String(v).replace(".", ","));
/** `rendahBaik` = makin kecil makin baik; urutannya tetap dari yang paling besar supaya yang bermasalah di atas. */
export const KPI_COLS = [
  { key: "grade_score", label: "Nilai", hint: "Gabungan tepat waktu, skor, sekali jadi, dan nilai desain", teks: (r) => koma(r.grade_score) },
  { key: "division_name", label: "Divisi", tanpaUrut: true, teks: (r) => r.division_name || "—" },
  { key: "rounds", label: "Ronde dikerjakan", teks: (r) => r.rounds || 0 },
  { key: "acc", label: "Langsung diterima", teks: (r) => r.acc || 0 },
  { key: "revisi", label: "Diminta perbaikan", teks: (r) => r.revisi || 0 },
  { key: "tolak", label: "Ditolak", teks: (r) => r.tolak || 0 },
  { key: "late_total", label: "Terlambat", teks: (r) => `${r.late_total || 0}${r.overdue_now > 0 ? ` (${r.overdue_now} belum disetor)` : ""}` },
  { key: "on_time_pct", label: "Tepat waktu", teks: (r) => num(koma(r.on_time_pct), r.on_time_pct == null ? "" : "%") },
  { key: "rework_pct", label: "Diulang", teks: (r) => num(koma(r.rework_pct), r.rework_pct == null ? "" : "%") },
  { key: "avg_score", label: "Rata-rata skor", teks: (r) => koma(r.avg_score) },
  { key: "avg_days", label: "Rata-rata hari per ronde", teks: (r) => koma(r.avg_days) },
  { key: "design_versions", label: "Versi desain", teks: (r) => `${r.design_versions || 0}${r.designs > 0 ? ` dari ${r.designs} desain` : ""}` },
  { key: "design_avg_score", label: "Nilai desain (0–2)", teks: (r) => koma(r.design_avg_score) },
  { key: "design_acc", label: "Desain disetujui", teks: (r) => r.design_acc || 0 },
  { key: "design_revisions", label: "Desain direvisi", teks: (r) => r.design_revisions || 0 },
];
const caraNilai = (r) => (r.grade_score === null || r.grade_score === undefined ? "Data belum cukup untuk dinilai."
  : `Nilai dasar ${koma(r.grade_base)} dikurangi penalti ${koma(r.grade_penalty)} = ${koma(r.grade_score)}${r.grade_meaning ? ` (${r.grade_meaning})` : ""}.`);

export function LencanaNilai({ r, testId }) {
  const g = gradeMeta(r.grade_letter);
  return <StatusBadge status={g.label} tone={nadaPil(g.cls)} label={g.label === "—" ? "Belum dinilai" : g.label} testId={testId} />;
}

export default function DesignerKpiTable({ items, loading = false, telat = [], alat = null, saring = null, onDownloadReport, downloadingReport = "" }) {
  const [ukur, setUkur] = useState("grade_score");
  const [cari, setCari] = useState("");
  const [detail, setDetail] = useState(null);
  const kol = KPI_COLS.find((c) => c.key === ukur) || KPI_COLS[0];
  const rows = useMemo(() => {
    const n = (r) => (r[ukur] === null || r[ukur] === undefined ? -1 : Number(r[ukur]));
    const t = cari.trim().toLowerCase();
    return [...(items || [])].filter((r) => !t || actorLabel(r.designer).toLowerCase().includes(t)).sort((a, b) => n(b) - n(a));
  }, [items, ukur, cari]);
  const punyaDivisi = (items || []).some((r) => r.division_name);
  const telatnya = detail ? telat.filter((t) => t.designer === detail.designer) : [];
  const sibuk = Boolean(detail) && downloadingReport === detail.designer;

  return (
    <div data-testid="designer-kpi-table">
      <ListToolbar testId="designer-kpi-toolbar" count={`${rows.length} desainer`} actions={alat}>
        <SearchInput testId="designer-kpi-search" className="sm:!w-52" placeholder="Cari nama desainer" value={cari} onChange={setCari} />
        <FilterSelect testId="designer-kpi-angka" ariaLabel="Angka yang ditampilkan" value={ukur} onChange={(v) => setUkur(v || "grade_score")}
          options={KPI_COLS.filter((c) => !c.tanpaUrut).map((c) => ({ key: c.key, label: c.label }))} />
        {saring}
      </ListToolbar>
      <ResponsiveTable testId="designer-kpi" what="desainer" rows={rows} rowKey={(r) => r.designer} loading={loading} onRowClick={setDetail} activeKey={detail?.designer}
        filtered={Boolean(cari)} onReset={() => setCari("")}
        empty="Belum ada ronde sample atau desain yang disetor pada waktu ini. Pilih waktu yang lebih panjang."
        columns={[
          { key: "no", header: "No.", mobile: "hidden", render: (_, i) => i + 1 },
          { key: "designer", header: "Desainer", mobile: "title", render: (r) => <span className="font-semibold" data-testid={`designer-kpi-name-${r.designer}`}>{actorLabel(r.designer)}</span> },
          punyaDivisi && { key: "division_name", header: "Divisi", mobile: "subtitle", render: (r) => <span data-testid={`designer-kpi-division-${r.designer}`}>{r.division_name || "—"}</span> },
          { key: "angka", header: kol.label, align: "right", mobile: "amount", render: (r) => <span data-testid={`designer-kpi-angka-${r.designer}`}><b>{kol.teks(r)}</b></span> },
          { key: "nilai", header: "Peringkat", mobile: "badge", render: (r) => <LencanaNilai r={r} testId={`designer-kpi-grade-${r.designer}`} /> },
        ].filter(Boolean)} />

      <DetailPopup open={!!detail} onClose={() => setDetail(null)} title={detail ? actorLabel(detail.designer) : ""} subtitle={detail ? caraNilai(detail) : ""}
        badges={detail && <LencanaNilai r={detail} />} maxWidth="max-w-2xl" testId="designer-kpi-detail"
        footer={detail && onDownloadReport && <Button icon={FileText} testId={`designer-kpi-report-${detail.designer}`} disabled={sibuk} onClick={() => onDownloadReport(detail.designer)}>{sibuk ? "Menyiapkan…" : "Rapor PDF"}</Button>}>
        {detail && (
          <div className="grid gap-5">
            <DaftarNilai testId="designer-kpi-detail-list" isi={KPI_COLS.filter((c) => c.key !== "division_name" || punyaDivisi).map((c) => [c.label, c.teks(detail), `designer-kpi-detail-val-${c.key}`])} />
            {telatnya.length > 0 && (
              <Bagian judul={`${telatnya.length} ronde lewat tenggat`} testId="designer-kpi-detail-telat">
                <ul className="divide-y divide-kn-row text-fs-14">
                  {telatnya.map((t) => (
                    <li key={t.round_id} className="flex min-w-0 items-baseline justify-between gap-3 py-2">
                      <span className="min-w-0 truncate"><b>{t.number}</b> {t.title}<Samping>ronde {t.round_no}</Samping></span>
                      <span className="shrink-0 text-kn-danger-text">{t.days_late} hari, tenggat {formatDate(t.due_date)}</span>
                    </li>
                  ))}
                </ul>
              </Bagian>
            )}
          </div>
        )}
      </DetailPopup>
    </div>
  );
}
