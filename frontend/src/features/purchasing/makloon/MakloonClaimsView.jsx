/**
 * MakloonClaimsView (FASE D · PS-11 · D-09) — KOTAK MASUK KLAIM SELISIH MAKLOON.
 * Manajer/admin memutuskan tindakan (potong bon / ganti rugi / terima) di satu layar,
 * plus skor mitra (rata-rata selisih & nilai klaim) untuk evaluasi kemitraan.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Award, CheckCircle2, Clock, RefreshCw, Scale } from "lucide-react";
import { IconButton } from "../../../components/Button";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import FilterSelect from "../../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu StatusTabs)
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import LinkCard from "../../../components/LinkCard";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "../../../hooks/usePagedRows";
import useProcessTypes from "../../../hooks/useProcessTypes";
import { formatCurrency } from "../../../utils/formatters";
import PilihJenisKlaim from "../../sales/returns/PilihJenisKlaim";
import MakloonClaimPanel, { nadaKlaim } from "./MakloonClaimPanel";
import { claimStats, CLAIM_STATUS_META, listClaims, partnerScorecard } from "./makloonApi";

const FILTERS = [
  { key: "", label: "Semua" },
  { key: "open", label: "Selisih terbuka" },
  { key: "pending_approval", label: "Menunggu persetujuan" },
  { key: "approved", label: "Disetujui" },
  { key: "rejected", label: "Ditolak" },
];

export default function MakloonClaimsView({ currentUser, selectedEntity }) {
  const { labelOf: namaProses } = useProcessTypes();
  const [rows, setRows] = useState([]);
  const [stats, setStats] = useState({});
  const [score, setScore] = useState([]);
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const [c, s, sc] = await Promise.all([
        listClaims({ ...params, ...(status ? { status } : {}) }),
        claimStats(params).catch(() => ({})),
        partnerScorecard(params).catch(() => []),
      ]);
      setRows(Array.isArray(c) ? c : []);
      setStats(s || {});
      setScore(Array.isArray(sc) ? sc : []);
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat daftar klaim makloon.");
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, status]);
  useEffect(() => { load(); }, [load]);

  const filtered = rows.filter((r) => {
    const term = q.trim().toLowerCase();
    if (!term) return true;
    return [r.mko_number, r.makloon_name, r.output_name].some((v) => (v || "").toLowerCase().includes(term));
  });

  const { pageRows, pager } = usePagedRows(filtered, { testId: "claims-pager" });

  return (
    <div data-testid="makloon-claims-view" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="claims-error" />
      <PageHeader icon={Scale} title={<span data-testid="makloon-claims-title">Klaim Selisih Makloon</span>}
        help="Hasil makloon di luar batas selisih kontrak: potong tagihan, minta ganti rugi, atau terima." />
      <MetricRow testId="claims-stats" items={[
        { label: "Selisih terbuka", value: String(stats.open ?? 0), icon: AlertTriangle, tone: "var(--kn-warning-text)",
          onClick: () => setStatus(status === "open" ? "" : "open"), active: status === "open" },
        { label: "Menunggu persetujuan", value: String(stats.pending_approval ?? 0), icon: Clock,
          onClick: () => setStatus(status === "pending_approval" ? "" : "pending_approval"), active: status === "pending_approval" },
        { label: "Disetujui", value: String(stats.approved ?? 0), icon: CheckCircle2, hint: formatCurrency(stats.approved_amount || 0),
          onClick: () => setStatus(status === "approved" ? "" : "approved"), active: status === "approved" },
        { label: "Semua klaim", value: String(stats.total ?? 0), icon: Scale, onClick: () => setStatus(""), active: !status },
      ]} />
      <ListToolbar testId="claims-bilah" count={`${filtered.length} klaim`} actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="claims-refresh" onClick={load} />}>
        <SearchInput value={q} onChange={setQ} testId="claims-search" placeholder="Cari nomor pesanan, mitra, atau barang" className="min-w-[220px] flex-1 sm:max-w-[340px]" />
        <PilihJenisKlaim jenis="makloon-claims" />
        <FilterSelect testId="claims-filters" ariaLabel="Status klaim" value={status} onChange={(v) => setStatus(v || "")}
          options={FILTERS.map((f) => ({ key: f.key, label: f.label, count: f.key ? stats[f.key] : undefined }))} />
      </ListToolbar>
      <ResponsiveTable testId="claims-table" rows={pageRows} rowKey={(r) => `${r.mko_id}-${r.step_seq}`} what="klaim" loading={loading}
        rowTestId={(r) => `claim-row-${r.mko_id}-${r.step_seq}`} footer={pager}
        empty={<span data-testid="claims-empty">Tidak ada klaim pada saringan ini. Selisih hasil makloon masih dalam batas kontrak.</span>}
        columns={[
          { key: "mko_number", header: "Order makloon", mobile: "title", render: (r) => <b>{r.mko_number}</b> },
          { key: "step_seq", header: "Langkah", render: (r) => `${r.step_seq}, ${namaProses(r.process_type)}` },
          { key: "entity_id", header: "PT", render: (r) => <EntityBadge entityId={r.entity_id} /> },
          { key: "makloon_name", header: "Mitra", mobile: "subtitle", lebar: 180 },
          { key: "output_name", header: "Hasil", lebar: 220 },
          { key: "contract_number", header: "Kontrak" },
          { key: "status", header: "Status", mobile: "badge", render: (r) => {
            const meta = CLAIM_STATUS_META[r.claim?.status] || CLAIM_STATUS_META.none;
            return <StatusBadge tone={nadaKlaim(meta)} label={meta.label} />;
          } },
        ]}
        below={(r) => (
          <MakloonClaimPanel tanpaJudul mkoId={r.mko_id} currentUser={currentUser} onDone={load} onError={setError}
            step={{ seq: r.step_seq, claim: r.claim, variance: { ...r.claim, expected_qty: r.expected_output_qty, actual_qty: r.actual_output_qty, unit: r.output_unit } }} />)} />

      {/* Fase 3 · P5 — D-22: tabel "Skor Mitra Makloon" dulu tampil juga di sini; kini satu layar Kinerja Mitra
          Makloon (skor + rekap susut & klaim). Peran yang belum boleh membuka layar itu melihat ringkasan satu baris. */}
      <LinkCard testId="makloon-claims-score-link" icon={Award} what="Skor mitra makloon"
        where="Master Pembelian › Kinerja Mitra Makloon" view="makloon-claim-recap" label="Lihat skor mitra"
        summary={score.length ? `${score.length} mitra dinilai` : "belum ada penerimaan makloon untuk dinilai"} />
    </div>
  );
}
