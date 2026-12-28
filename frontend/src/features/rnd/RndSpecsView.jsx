/**
 * RndSpecsView (FASE F · PS-12) — **Spesifikasi Produk versi R&D**: target kain (jenis, gramasi, lebar, warna, desain) → diajukan →
 * ACC → produk lahir dengan status BELUM boleh dijual → sesudah sample & kontrak beres, dirilis ke produksi.
 * G7-L2 — daftar berhalaman di server; kotak gulir di dalam halaman dihapus.
 */
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import LineFilter from "../../components/LineFilter";   // FASE L
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringHp from "../../components/SaringHp";
import StatusBadge from "../../components/StatusBadge";
import { useEntityScope } from "../../context/EntityScopeContext";
import { cakupan, useDaftarBerstatus } from "../purchasing/daftarBagian";
import { openConfig } from "../settings/config/configDeepLink";
import SpecDetailPanel from "./SpecDetailPanel";
import SpecFormModal from "./SpecFormModal";
import { rndMeta } from "./rndApi";
import { fabricLabel, lifecycleMeta, nadaPil, SPEC_STATUS_META } from "./rndMeta";
import { typeLabel } from "./sampleTypeMeta";
import { formatQty } from "../../utils/formatters";

const STATUS = Object.entries(SPEC_STATUS_META).map(([key, m]) => ({ key, label: m.label }));
const KETEGASAN = { block: "Pesanan untuk barang yang belum dirilis ditolak.", warn: "Pesanan untuk barang yang belum dirilis diberi peringatan." };

export default function RndSpecsView({ currentUser, selectedEntity, focus, onFocusConsumed }) {
  const [types, setTypes] = useState([]);   // FASE S — jenis sampling dari MASTER
  const [policy, setPolicy] = useState({});
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [lineFilter, setLineFilter] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [openId, setOpenId] = useState("");
  const [initialCatalog, setInitialCatalog] = useState(null);
  const h = useDaftarBerstatus("/rnd/specs", { params: { ...cakupan(selectedEntity), ...(lineFilter ? { line: lineFilter } : {}) }, status, search: q });

  const { canWrite, writeBlockHint } = useEntityScope();
  const canCreate = (currentUser?.permissions?.rnd || []).includes("create");
  const canManage = (currentUser?.permissions?.rnd || []).includes("manage");

  useEffect(() => {
    rndMeta(cakupan(selectedEntity)).then((m) => { setPolicy(m?.policy || {}); setTypes(Array.isArray(m?.sample_types) ? m.sample_types : []); }).catch(() => {});
  }, [selectedEntity]);

  // Deep-link (event `kn-open-rnd`) — buka spesifikasi tertentu langsung.
  useEffect(() => {
    if (!focus?.nonce) return;
    if (focus.specId) setOpenId(focus.specId);
    if (focus.create) {
      if (canCreate && canWrite) { setInitialCatalog(focus); setShowForm(true); }
      else setError(canWrite ? "Anda belum punya akses membuat spesifikasi." : writeBlockHint);
    }
    onFocusConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.nonce]);

  const semuaPT = !selectedEntity || selectedEntity === "all";
  const target = (s) => [fabricLabel(s.target?.fabric_type).split(" (")[0], s.target?.gramasi && `${formatQty(s.target.gramasi)} gsm`, s.target?.lebar && `${formatQty(s.target.lebar)} cm`].filter(Boolean).join(", ") || "—";
  const kolom = [
    { key: "number", header: "Nomor", mobile: "title", render: (s) => <><span className="font-semibold text-kn-action">{s.number}</span>{semuaPT && <span className="ml-1.5"><EntityBadge entityId={s.entity_id} /></span>}</> },
    { key: "title", header: "Judul", mobile: "subtitle", lebar: 250 },
    { key: "target", header: "Kain yang dituju", priority: 1, render: target },
    { key: "warna", header: "Warna", priority: 2, lebar: 150, render: (s) => (s.color_target?.name ? (
      <span className="inline-flex min-w-0 items-center gap-1.5">{s.color_target.hex && <span className="h-3 w-3 shrink-0 rounded-full border border-kn-divider" style={{ background: s.color_target.hex }} />}{s.color_target.name}</span>) : "—") },
    { key: "sample", header: "Sample", priority: 3, render: (s) => <span data-testid={`rnd-spec-type-${s.id}`}>{typeLabel(s.sample_type_hint, types).split(" (")[0]}</span> },
    { key: "produk", header: "Barang", priority: 4, lebar: 150, render: (s) => s.product_sku || "Belum ada" },
    { key: "tahap", header: "Tahap", priority: 5, render: (s) => <span data-testid={`rnd-spec-lifecycle-${s.id}`}>{lifecycleMeta(s.lifecycle).label.split(" (")[0]}</span> },
    { key: "status", header: "Status", mobile: "badge", render: (s) => { const m = SPEC_STATUS_META[s.status] || SPEC_STATUS_META.draft;
      return <StatusBadge status={s.status} tone={nadaPil(m.cls)} label={m.label} testId={`rnd-spec-status-${s.id}`} />; } },
  ];
  const CSV = [
    { key: "number", header: "Nomor" }, { key: "title", header: "Judul" }, { header: "Kain yang Dituju", get: target }, { header: "Warna", get: (s) => s.color_target?.name || "" }, { header: "Kode Warna", get: (s) => s.color_target?.code || "" },
    { header: "Sample", get: (s) => typeLabel(s.sample_type_hint, types) }, { key: "product_sku", header: "SKU" }, { header: "Tahap", get: (s) => lifecycleMeta(s.lifecycle).label }, { header: "Status", get: (s) => (SPEC_STATUS_META[s.status] || {}).label || s.status },
  ];
  const semua = h.jumlah(STATUS.map((s) => s.key).join(","));
  const kosongkan = () => { setQ(""); setStatus(""); setLineFilter(""); };
  const bantuan = `Barang hasil R&D baru boleh dipesan dan dijual sesudah dirilis ke produksi. ${KETEGASAN[policy.lifecycle_enforcement] || ""} ${policy.max_rounds ? `Sample paling banyak ${policy.max_rounds} ronde,` : ""} ${policy.round_sla_days ? `tiap ronde ditargetkan ${policy.round_sla_days} hari.` : ""}`;

  return (
    <div data-testid="rnd-specs-view" className="view-container">
      <PageHeader title={<span data-testid="rnd-specs-title">Spesifikasi Barang</span>} help={bantuan} />
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="rnd-specs-error" />
      <MetricRow testId="rnd-specs-stats" items={STATUS.map((s) => ({ label: s.label, value: h.jumlah(s.key), testId: `rnd-specs-kpi-${s.key}`, active: status === s.key, onClick: () => setStatus(status === s.key ? "" : s.key) }))} />
      <ListToolbar testId="rnd-specs-toolbar" count={`${h.total} spesifikasi`}
        actions={<>
          {/* G5-61: buka KELOMPOK R&D saja di Pusat Pengaturan. */}
          {canManage && <Button testId="rnd-specs-policy-button" onClick={() => openConfig({ group: "rnd" })}>Aturan R&D</Button>}
          {canCreate && <Button jenis="utama" icon={Plus} testId="rnd-spec-create-button" disabled={!canWrite} title={writeBlockHint || undefined}
            onClick={() => { setInitialCatalog(null); setShowForm(true); }}>Buat spesifikasi</Button>}
        </>}>
        <SearchInput testId="rnd-specs-search" placeholder="Cari nomor, judul, SKU, atau warna" value={q} onChange={setQ} />
        <SaringHp testId="rnd-specs-saring" aktif={[status, lineFilter].filter(Boolean).length} onReset={kosongkan}>
          <FilterSelect testId="rnd-specs-filters" ariaLabel="Status spesifikasi" value={status} onChange={(v) => setStatus(v || "")}
            options={[{ key: "", label: "Semua status", count: semua, testId: "rnd-specs-filter-all" }, ...STATUS.map((f) => ({ ...f, testId: `rnd-specs-filter-${f.key}`, count: h.jumlah(f.key) }))]} />
          <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="rnd-specs" allowed={currentUser?.allowed_line_codes} testId="rnd-specs-line-filter" />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="rnd-specs-table" what="spesifikasi" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(s) => setOpenId(s.id)} activeKey={openId} rowTestId={(s) => `rnd-spec-row-${s.id}`} filtered={Boolean(q || status || lineFilter)} onReset={kosongkan}
        empty="Belum ada spesifikasi. Buat spesifikasi bila pemasok diminta membuat barang sesuai standar kita, bukan membeli yang sudah ada."
        footer={<PaginationBar testId="rnd-specs-pager" label="spesifikasi" {...propHalaman(h)} exportConfig={{ filename: "spesifikasi-rnd", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      {showForm && canCreate && canWrite && (
        <SpecFormModal selectedEntity={selectedEntity} types={types} initial={initialCatalog} onClose={() => setShowForm(false)}
          onSaved={(created) => { setShowForm(false); h.refresh(); setOpenId(created?.id || ""); }} />
      )}
      {openId && (
        <DetailModal onClose={() => setOpenId("")} label="Rincian spesifikasi" size="lg" testId="spec-detail-modal" framed>
          <SpecDetailPanel specId={openId} currentUser={currentUser} types={types} onClose={() => setOpenId("")} onChanged={h.refresh} />
        </DetailModal>
      )}
    </div>
  );
}
