/**
 * ManagerHome — beranda manajer. Satu baris empat kartu angka, lalu pekerjaan: apa yang menunggu keputusan saya dan apa yang
 * sudah terlambat hari ini; lalu papan dokumen, keuangan, target tim, dan kinerja desainer (divisi MD dipimpin manajer).
 *  - Antrean, papan, dan "paling lama menunggu" berasal dari satu hitungan server (sama dengan Pusat Persetujuan & pengingat).
 *  - B5: gagal memuat ≠ meja bersih; keadaan "tidak bisa dibaca" diperiksa SEBELUM panjang daftar, karena saat muat ulang
 *    gagal `data` masih memegang isi lama.
 */
import { useCallback, useEffect, useState } from "react";
import { BellRing, ShieldAlert, Target, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import MetricRow from "../../components/MetricRow";
import OpeningCostBanner from "../../components/OpeningCostBanner";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { LINK_BOARD_PRESET, selectWaitingBoards } from "../../config/waitingBoards";
import { useAppNav } from "../../context/AppNavContext";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatPct, formatPeriod, formatQty } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { queueLink } from "../approvals/inboxTabs";
import { lamaTunggu, nadaTunggu, namaAntrean } from "../approvals/queueActions";
import { gradeMeta, num } from "../designer/designerMeta";
import FinanceHomeCard from "./FinanceHomeCard";   // MN-T2 — satu kartu Keuangan (angka = Beranda Keuangan › Posisi)
import HomeWaitingBoards from "./HomeWaitingBoards";
import JenisMenunggu from "./JenisMenunggu";
import { AngkaPendukung, BarisKerja, BilahMaju, Kotak, Pesan, angka } from "../../components/Kotak";

const persen = (v) => formatPct(v, 2, { trim: true });
const TIM_PER_HALAMAN = 8;

const CSV_TIM = [{ key: "rank", header: "No", type: "num" }, { key: "sales_name", header: "Sales" }, { key: "orders_count", header: "Pesanan", type: "num" },
  { key: "total_sales", header: "Nilai pesanan", type: "num" }, { key: "achievement_pct", header: "Capaian target (%)", type: "num" }];

export default function ManagerHome({ selectedEntity = "all", onNavigate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      const res = await axios.get(`${API}/home/manager`, { params });
      setData(res.data || null);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Beranda gagal dimuat. Coba lagi."));
    } finally { setLoading(false); }
  }, [selectedEntity]);
  useEffect(() => {
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  const go = (view) => { if (view && onNavigate) onNavigate(view); };
  const nav = useAppNav();
  // D-06 — jenis membuka Pusat Persetujuan di jenis itu (bila daftarnya ada di sana), selain itu layar kerjanya.
  const openQueue = (q) => {
    const link = queueLink(q, nav.canOpen);
    if (link.preset) nav.go(link.view, { preset: link.preset }); else go(link.view);
  };

  const memuat = loading && !data;
  const totals = data?.totals || {};
  const target = data?.target || {};
  const approvals = data?.approvals || {};
  const late = data?.late_today || {};
  const team = data?.team || [];
  const designers = data?.designers || {};
  const boardsUnreadable = !loading && (!data || !!error);
  const boards = selectWaitingBoards(data, boardsUnreadable);
  const qcHoldCount = (data?.waiting_boards || []).find((b) => b.key === "inspection_hold")?.count ?? 0;
  const showEntity = !selectedEntity || selectedEntity === "all";
  const capaian = Number(target.achievement_pct || 0);
  const berjalan = Number(target.month_progress_pct || 0);
  const sesuai = capaian >= berjalan;
  const tim = useDaftarLokal(team, ["sales_name"], { pageSize: TIM_PER_HALAMAN });

  const KOLOM_TIM = [
    { key: "rank", header: "No", align: "right", mobile: "hidden", lebar: 48 },
    { key: "sales_name", header: "Sales", mobile: "title", lebar: 200 },
    { key: "orders_count", header: "Pesanan", align: "right", render: (t) => formatQty(t.orders_count || 0) },
    { key: "total_sales", header: "Nilai pesanan", align: "right", mobile: "amount", render: (t) => <span className="font-semibold">{formatCurrency(t.total_sales || 0)}</span> },
    { key: "achievement_pct", header: "Capaian target", align: "right", mobile: "badge",
      render: (t) => (t.achievement_pct === null || t.achievement_pct === undefined
        ? <StatusBadge tone="neutral" label="Tanpa target" />
        : <StatusBadge tone={Number(t.achievement_pct) >= berjalan ? "success" : "warning"} label={persen(t.achievement_pct)} />) },
  ];

  return (
    <div className="view-container" data-testid="manager-home">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="manager-home-error" />
      <OpeningCostBanner onNavigate={onNavigate} selectedEntity={selectedEntity} />

      <MetricRow testId="manager-home-kpi" items={[
        { label: "Pesanan tim bulan ini", value: angka(memuat, formatCurrency(totals.total_sales || 0)), icon: TrendingUp,
          hint: data?.period ? `${formatPeriod(data.period)}, termasuk PPN` : "Termasuk PPN" },
        { label: "Capaian target penagihan", value: angka(memuat, persen(target.achievement_pct)), icon: Target,
          hint: memuat ? "" : `dari ${formatCurrency(target.amount || 0)}`, testId: "manager-home-target-kpi" },
        { label: "Menunggu keputusan saya", value: angka(memuat, boardsUnreadable ? "—" : String(approvals.total ?? 0)), icon: BellRing,
          hint: boardsUnreadable && !memuat ? "Tidak bisa dibaca" : "Buka Pusat Persetujuan", onClick: () => go("approval-inbox"), testId: "manager-home-approvals-kpi" },
        { label: "Barang ditahan QC", value: angka(memuat, boardsUnreadable ? "—" : String(qcHoldCount)), icon: ShieldAlert,
          hint: qcHoldCount > 0 ? "Hanya Anda yang boleh melepas" : "",
          onClick: () => (nav.canOpen("inspections") ? nav.go("inspections", { preset: LINK_BOARD_PRESET.inspection_hold }) : go("inspections")),
          testId: "manager-home-qc-hold-kpi" },
      ]} />

      <div className="grid items-start gap-3 xl:grid-cols-2">
        <JenisMenunggu judul="Menunggu keputusan saya" items={approvals.items || []} total={approvals.total ?? 0} memuat={memuat}
          gagal={boardsUnreadable} onCoba={load} onBuka={openQueue} onSemua={() => go("approval-inbox")} kolom="sm:grid-cols-2"
          kosong="Tidak ada dokumen yang menunggu keputusan Anda." testId="manager-home-approvals-card" rowTestId="manager-home-approval"
          gotoTestId="manager-home-goto-approvals" listTestId="manager-home-approvals">
          {/* Isi yang sama dengan pengingat harian di notifikasi, supaya keduanya tidak pernah berbeda. */}
          {(approvals.oldest || []).length > 0 && (
            <div className="mt-3" data-testid="manager-home-approvals-oldest">
              <h3 className="text-fs-13 font-semibold text-kn-text">Paling lama menunggu</h3>
              {(approvals.oldest || []).map((o) => (
                /* G6-B R3 (b) — baris bertautan sendiri dari server (`o.link`) membuka dokumennya. */
                <BarisKerja key={`${o.key}-${o.id}`} testId={`manager-home-oldest-${o.id || o.number}`} nama={`${o.number} · ${o.title}`}
                  ket={namaAntrean(o.queue_label)} nilai={lamaTunggu(o.days_waiting)} nada={nadaTunggu(o.days_waiting)}
                  onClick={() => (o.link?.view && nav.openDocument ? nav.openDocument(o.link) : go(o.view))} />
              ))}
            </div>
          )}
        </JenisMenunggu>

        <Kotak judul="Terlambat hari ini" jumlah={memuat || boardsUnreadable ? undefined : late.total_items ?? 0} testId="manager-home-late-card">
          {memuat ? <Pesan testId="manager-home-late-loading">Memuat yang terlambat…</Pesan>
            : boardsUnreadable ? <Pesan gagal testId="manager-home-late-unreadable">Yang terlambat tidak bisa dibaca karena data gagal dimuat.</Pesan>
              : (late.rows || []).length === 0 ? (
                <Pesan testId="manager-home-late-empty">Tidak ada yang terlambat: piutang, sample, gudang, dan produksi masih dalam tenggat.</Pesan>
              ) : (
                <div data-testid="manager-home-late">
                  {(late.rows || []).map((r) => (
                    <BarisKerja key={r.key} testId={`manager-home-late-${r.key}`} nama={r.label} ket={r.hint} nada="text-kn-danger-text"
                      nilai={r.amount !== null && r.amount !== undefined ? formatCurrency(r.amount) : r.count} onClick={() => go(r.view)} />
                  ))}
                </div>
              )}
        </Kotak>
      </div>

      {/* Papan & angkanya sama dengan beranda pemilik (`approval_backlog_service`); PO khusus dan barang ditahan QC dibuka di
          layarnya (D-07/D-28), papan lain bisa langsung diputus. */}
      <HomeWaitingBoards boards={boards} loading={memuat} unreadable={boardsUnreadable}
        onRetry={load} onActed={load} onNavigate={onNavigate}
        entityId={selectedEntity} showEntity={showEntity} testId="manager-home-boards"
        ids={(b) => ({ testIdBase: `manager-home-board-${b.key}`, rowTestIdBase: `manager-home-board-${b.key}-row` })} />

      <FinanceHomeCard selectedEntity={selectedEntity} onNavigate={onNavigate} testId="manager-home-finance" />

      <div className="grid items-start gap-3 xl:grid-cols-2">
        <Kotak judul="Target penagihan tim" testId="manager-home-team-card"
          buka={{ label: "Buka tim sales", onClick: () => go("customers-crm"), testId: "manager-home-goto-crm" }}>
          {!memuat && (
            <div className="mb-3 grid gap-1.5" data-testid="manager-home-target">
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-13 text-kn-text-2">
                <StatusBadge tone={sesuai ? "success" : "warning"} label={sesuai ? "Sesuai jalur" : "Di bawah kemajuan bulan"} testId="manager-home-target-status" />
                <span>Capaian <b className="tabular-nums text-kn-text">{persen(target.achievement_pct)}</b>, bulan sudah berjalan <b className="tabular-nums text-kn-text">{persen(target.month_progress_pct)}</b>{target.day ? ` (hari ${target.day} dari ${target.days_in_month})` : ""}</span>
              </p>
              <BilahMaju persen={capaian} baik={sesuai} />
            </div>
          )}
          {team.length > TIM_PER_HALAMAN && <div className="mb-2 max-w-sm"><SearchInput value={tim.q} onChange={tim.setQ} placeholder="Cari nama sales" testId="manager-home-team-search" /></div>}
          <ResponsiveTable testId="manager-home-team" columns={KOLOM_TIM} rows={tim.pageRows} what="sales" rowKey="sales_id"
            rowTestId={(t) => `manager-home-team-${t.sales_id}`} loading={memuat} empty={tim.q ? "Tidak ada sales yang cocok." : "Belum ada pesanan pada periode ini."}
            footer={team.length > TIM_PER_HALAMAN && <PaginationBar {...tim.pager} label="sales" testId="manager-home-team-pager"
            exportConfig={{ columns: CSV_TIM, rows: tim.pageRows, fetchAll: async () => tim.shown, filename: "target-penagihan-tim" }} />} />
        </Kotak>

        <Kotak judul={`Kinerja desainer (${designers.period_label || "30 hari"})`} testId="manager-home-designer-card"
          buka={{ label: "Buka kinerja desainer", onClick: () => go("designer-kpi"), testId: "manager-home-goto-designer" }}>
          {!memuat && (designers.top || []).length > 0 && (
            <div className="mb-3">
              <AngkaPendukung testId="manager-home-designer-kpi" items={[
                { nama: "Tepat waktu", nilai: persen(designers.summary?.on_time_pct) },
                { nama: "Kerja diulang", nilai: persen(designers.summary?.rework_pct) },
                { nama: "Lewat tenggat sekarang", nilai: String(designers.summary?.overdue_now ?? 0) },
                designers.summary?.best_designer && { nama: "Terbaik", nilai: designers.summary.best_designer, ket: `Nilai ${designers.summary.best_grade}`, testId: "manager-home-designer-best" },
              ]} />
            </div>
          )}
          <ResponsiveTable testId="manager-home-designer" rows={designers.top || []} what="desainer" rowKey="designer" loading={memuat}
            rowTestId={(d) => `manager-home-designer-${d.designer}`} empty="Belum ada putaran sample yang disetor 30 hari terakhir."
            columns={[
              { key: "rank", header: "No", align: "right", mobile: "hidden", lebar: 48 },
              { key: "designer", header: "Desainer", mobile: "title", lebar: 200 },
              { key: "on_time_pct", header: "Tepat waktu", align: "right", render: (d) => persen(d.on_time_pct) },
              { key: "late_total", header: "Telat", align: "right", render: (d) => (d.late_total > 0 ? <span className="font-semibold text-kn-danger-text">{d.late_total}</span> : null) },
              { key: "grade", header: "Nilai", mobile: "badge", render: (d) => { const g = gradeMeta(d.grade_letter); return <span className={`status-pill ${g.cls}`}>{g.label} · {num(d.grade_score)}</span>; } },
            ]} />
        </Kotak>
      </div>
    </div>
  );
}
