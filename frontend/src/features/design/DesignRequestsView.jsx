/**
 * DesignRequestsView — FASE D · **PERMINTAAN DESAIN** (`<ENT>/DSR-#####`).
 *
 * Satu layar untuk tiga peran yang membicarakan dokumen yang sama:
 *  - **MD / Admin Sales**: membuat permintaan dari pesanan pelanggan, menugaskan,
 *    dan memantau tenggat.
 *  - **Desainer**: melihat TUGASNYA (pagar kepemilikan ditegakkan server), menandai
 *    mulai mengerjakan, lalu menyerahkan artwork dari Galeri Desain.
 *  - **Manajer**: memutuskan ACC / minta revisi **ber-alasan**.
 *
 * Dua tampilan yang sengaja dipisah:
 *  · **Papan** — kolom per status (kanban), untuk melihat "macet di mana".
 *  · **Daftar** — tabel berhalaman + **Unduh CSV** (INV-UI-07), untuk rekap.
 * Kartu ringkasan SELALU dari agregat server (`summary`) — pelajaran FASE P5:
 * lencana yang dihitung dari halaman aktif diam-diam menyusut.
 *
 * Fase 3 · P6:
 *  · D-08 (keputusan pemilik 26 Okt) — tab "Rapor Desainer" & "Rapor Saya" dicabut dari sini. Penilaian tim =
 *    Desainer › KPI Desainer tab "Pekerjaan DSR"; angka milik sendiri = Profil Saya › KPI Saya. Di sini tinggal
 *    KARTU TAUTAN (`LinkCard`) ke keduanya — hanya tampil bila peran boleh membuka layar tujuannya.
 *  · L-01 — Papan/Daftar = PageTabs; status & revisi = FilterSelect di satu bilah.
 * G7-L2 — lebar kolom papan dibagi rata (kartu tidak menutupi kolom sebelah), tenggat di baris pertama kartu, kartu
 * angka menyaring daftar yang sama, rapor desainer menjadi tombol di kepala.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { formatDateId } from "../../components/KNDatePicker";
import LineFilter from "../../components/LineFilter";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { REVISION_FILTER_OPTIONS, RevisionBadge } from "../../components/RevisionProgress";
import SaringHp from "../../components/SaringHp";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useIsMobile from "../../hooks/useIsMobile";
import { usePagedList } from "../../hooks/usePagedList";
import { actorLabel } from "../../utils/actorLabel";
import { cakupan, Samping } from "../purchasing/daftarBagian";
import DesignImage from "../rnd/design/DesignImage";
import { DESIGN_STATUS_META, nadaPil } from "../rnd/rndMeta";
import DesignRequestCreateModal from "./DesignRequestCreateModal";
import DesignRequestDetailPanel from "./DesignRequestDetailPanel";
import { apiText, DSR_BOARD_ACTIVE, DSR_BOARD_ORDER, DSR_STATUS_CLASS, DSR_STATUS_LABEL, dsrMeta, getDesignRequest, referenceUrl } from "./designRequestsApi";

/** Saringan yang bukan status dokumen → parameter server yang artinya sama dengan kartu angkanya. */
const SEMU = {
  berjalan: { label: "Berjalan", params: { status: DSR_BOARD_ACTIVE.join(",") } },
  terlambat: { label: "Lewat tenggat", params: { overdue: 1 } },
};

/** Kartu papan: nomor + tenggat, brief, kategori, pelanggan, gambar acuan, desain Studio tertaut, desainer. */
function BoardCard({ r, onOpen }) {
  const d = (r.designs || [])[(r.designs || []).length - 1];
  const kategori = [r.category_name || r.category_code, r.design_category_name || r.design_category_code].filter(Boolean).join(", ");
  const acuan = r.references || [];
  return (
    <button type="button" data-testid={`dsr-card-${r.id}`} onClick={onOpen}
      className="w-full min-w-0 rounded-lg border border-kn-row bg-white p-2.5 text-left hover:border-kn-action">
      <span className="flex items-baseline justify-between gap-2 text-fs-12">
        <span className="min-w-0 truncate font-semibold text-kn-action">{r.number}</span>
        {r.due_date && !r.is_overdue && <span className="shrink-0 tabular-nums text-kn-text-2" data-testid={`dsr-card-tenggat-${r.id}`}>{formatDateId(r.due_date, "dd MMM")}</span>}
      </span>
      {r.is_overdue && <span className="mt-0.5 block text-fs-12 font-semibold text-kn-danger-text" data-testid={`dsr-card-tenggat-${r.id}`}>Terlambat sejak {formatDateId(r.due_date, "dd MMM")}</span>}
      <span className="mt-1 line-clamp-3 break-words text-fs-13 font-semibold">{r.brief}</span>
      {kategori && <span className="mt-1 block truncate text-fs-12 text-kn-text-2" data-testid={`dsr-card-cats-${r.id}`}>{kategori}</span>}
      {r.customer_name && <span className="mt-0.5 block truncate text-fs-12 text-kn-text-2" title={r.so_number || undefined}>{r.customer_name}</span>}
      {acuan.length > 0 && (
        <span className="mt-1.5 flex gap-1" data-testid={`dsr-card-refs-${r.id}`}>
          {/* G5-05: dimuat lewat axios (header badan usaha) + pengganti bila gambarnya tidak ada. */}
          {acuan.slice(0, 3).map((f) => (
            <DesignImage key={f.id} src={referenceUrl(r.id, f.id)} alt="" compact loading="lazy" className="h-7 w-7 rounded border border-kn-divider object-cover" data-testid={`dsr-card-ref-${r.id}-${f.id}`} />
          ))}
          {acuan.length > 3 && <span className="flex h-7 items-center text-fs-12 text-kn-text-2">+{acuan.length - 3}</span>}
        </span>
      )}
      {d && <span className="mt-1 block truncate text-fs-12 text-kn-text-2" data-testid={`dsr-card-design-${r.id}`}>Desain {d.code || "tanpa kode"}, {(DESIGN_STATUS_META[d.status] || DESIGN_STATUS_META.draft).label}</span>}
      <span className="mt-1 flex min-w-0 items-center justify-between gap-2 text-fs-12 text-kn-text-2">
        <span className="truncate">{actorLabel(r.assigned_name, "Belum ditugaskan")}</span>
        {r.revision_count > 0 && <RevisionBadge count={r.revision_count} testId={`dsr-card-revision-${r.id}`} />}
      </span>
    </button>
  );
}

function Papan({ rows, status, total, onOpen, onDaftar }) {
  const isi = (s) => rows.filter((r) => r.status === s);
  // 23 Okt — saringan "Disetujui (ACC)" dulu menampilkan papan kosong: kolom status yang disaring ikut tampil.
  const kolom = DSR_STATUS_LABEL[status] && !DSR_BOARD_ACTIVE.includes(status) ? [...DSR_BOARD_ACTIVE, status] : DSR_BOARD_ACTIVE;
  const luar = rows.filter((r) => !kolom.includes(r.status));
  return (
    <>
      <div data-testid="dsr-board" style={{ "--kolom": kolom.length }} className="grid grid-cols-[minmax(0,1fr)] gap-2 lg:[grid-template-columns:repeat(var(--kolom),minmax(0,1fr))]">
        {kolom.map((s) => (
          <section key={s} data-testid={`dsr-col-${s}`} className={`min-w-0 rounded-lg bg-kn-neutral-soft p-2 ${isi(s).length ? "" : "hidden lg:block"}`}>
            <h3 className="mb-2 flex items-center justify-between gap-2 text-fs-13 font-semibold">
              <span className="min-w-0 truncate" title={DSR_STATUS_LABEL[s]}>{DSR_STATUS_LABEL[s]}</span>
              <span data-testid={`dsr-col-count-${s}`} className="shrink-0 tabular-nums text-kn-text-2">{isi(s).length}</span>
            </h3>
            <div className="grid grid-cols-[minmax(0,1fr)] gap-2">
              {isi(s).map((r) => <BoardCard key={r.id} r={r} onOpen={() => onOpen(r.id)} />)}
              {isi(s).length === 0 && <p className="text-fs-13 text-kn-text-2">Kosong</p>}
            </div>
          </section>
        ))}
      </div>
      {luar.length > 0 && (
        <p data-testid="dsr-board-offboard-note" className="text-fs-13 text-kn-text-2">
          {luar.length} permintaan sudah selesai dan tidak tampil di papan.{" "}
          <button type="button" className="link-button" data-testid="dsr-board-offboard-open" onClick={onDaftar}>Lihat di Daftar</button>
        </p>
      )}
      {total > rows.length && (
        <p data-testid="dsr-board-note" className="text-fs-13 text-kn-text-2">
          Papan menampilkan {rows.length} permintaan terbaru dari {total}.{" "}
          <button type="button" className="link-button" onClick={onDaftar}>Lihat semuanya di Daftar</button>
        </p>
      )}
    </>
  );
}

const CSV_COLUMNS = [
  { key: "number", header: "Nomor" },
  { key: "status_label", header: "Status" },
  { key: "target_label", header: "Jenis" },
  { key: "assigned_name", header: "Desainer" },
  { key: "requested_by", header: "Diminta oleh" },
  { key: "so_number", header: "No. Pesanan" },
  { key: "customer_name", header: "Pelanggan" },
  { key: "due_date", header: "Tenggat" },
  { key: "versions", header: "Versi diserahkan", type: "number" },
  { key: "revision_count", header: "Putaran revisi", type: "number" },
  { key: "brief", header: "Brief" },
];

export default function DesignRequestsView({ currentUser, selectedEntity = "all", focusDoc, onClearFocus }) {
  const [meta, setMeta] = useState({ designers: [], target_types: [], sources: [], role: "" });
  const hp = useIsMobile();
  const [tab, setTab] = useState(hp ? "list" : "board");   // di HP daftar kartu yang langsung terbaca; papan tetap ada
  const [statusFilter, setStatusFilter] = useState("");
  const [minRevision, setMinRevision] = useState("");
  const [line, setLine] = useState("");
  const [search, setSearch] = useState("");
  const [detail, setDetail] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [orders, setOrders] = useState([]);
  const [error, setError] = useState("");
  const { go, canOpen } = useAppNav();

  // PR-T7 (#4) — Buat = `design_request.create`; rapor desainer = `design_request.report`. Dulu daftar nama peran.
  const canCreate = can(currentUser?.permissions, "design_request", "create");
  const canReport = can(currentUser?.permissions, "design_request", "report") && canOpen("designer-kpi");
  // FASE D — desainer TIDAK melihat rapor rekan, tetapi berhak melihat angkanya SENDIRI (D-08: di Profil Saya).
  const canReportMine = !can(currentUser?.permissions, "design_request", "report") && !!meta.own_only && canOpen("hr-my-profile");

  const params = useMemo(() => ({
    ...(SEMU[statusFilter]?.params || (statusFilter ? { status: statusFilter } : {})),
    ...(line ? { line } : {}), ...(minRevision ? { min_revision: Number(minRevision) } : {}), ...cakupan(selectedEntity),
  }), [statusFilter, line, minRevision, selectedEntity]);
  const paged = usePagedList("/design-requests", { pageSize: 100, params, search });   // papan = 100 terbaru
  const { setPageSize } = paged;
  useEffect(() => { setPageSize(tab === "board" ? 100 : 20); }, [tab, setPageSize]);

  // G5-37: hitungan kartu & pilihan status diambil TANPA saringan status/revisi supaya angkanya tidak ikut menyusut.
  const [summary, setSummary] = useState({});
  const loadSummary = useCallback(() => axios.get(`${API}/design-requests`, { params: { ...cakupan(selectedEntity), ...(line ? { line } : {}), ...(search ? { q: search } : {}), page: 1, page_size: 1 } })
    .then((r) => setSummary(r.data?.summary || {})).catch(() => { /* bilah galat daftar sudah bicara */ }), [selectedEntity, line, search]);
  useEffect(() => { loadSummary(); }, [loadSummary]);
  const muat = () => { paged.refresh(); loadSummary(); };

  useEffect(() => { dsrMeta().then(setMeta).catch((e) => setError(apiText(e, "Pilihan layar belum bisa dimuat."))); }, []);
  useEffect(() => {
    if (!canCreate) return;
    axios.get(`${API}/sales-orders`, { params: { page: 1, page_size: 50 } })
      .then((r) => setOrders(Array.isArray(r.data) ? r.data : (r.data?.items || []))).catch(() => setOrders([]));
  }, [canCreate]);

  const openDetail = useCallback(async (id) => {
    try { setDetail(await getDesignRequest(id)); }
    catch (e) { setError(apiText(e, "Rincian permintaan belum bisa dimuat.")); }
  }, []);
  // Deep-link (Meja MD / dokumen terkait) → langsung buka rinciannya.
  useEffect(() => {
    if (focusDoc?.focus_type === "design_request" && focusDoc.focus_id) { openDetail(focusDoc.focus_id); onClearFocus?.(); }
  }, [focusDoc?.focus_id]); // eslint-disable-line

  const jumlah = { "": summary.total, berjalan: summary.open, terlambat: summary.overdue, ...summary };
  const kartu = (key, label, tid) => ({ label, value: jumlah[key] ?? 0, testId: tid, active: statusFilter === key, tone: key === "terlambat" ? "var(--kn-danger-text)" : undefined,
    onClick: () => setStatusFilter(statusFilter === key ? "" : key) });
  const kosongkan = () => { setStatusFilter(""); setLine(""); setMinRevision(""); setSearch(""); };
  const disaring = Boolean(statusFilter || line || minRevision || search);
  const rows = paged.items || [];
  const kosong = canCreate ? "Belum ada permintaan desain. Buat dari pesanan pelanggan atau untuk koleksi sendiri, lalu tugaskan ke desainer." : "Permintaan yang ditugaskan kepada Anda akan muncul di sini.";

  return (
    <div data-testid="design-requests-view" className="view-container">
      <PageHeader title={<span data-testid="panel-title">Permintaan Desain</span>} help="Permintaan dari pesanan pelanggan atau untuk koleksi sendiri. Desainer mengerjakannya, lalu hasilnya disetujui atau diminta revisi." />
      <ErrorNotice message={error} onRetry={paged.refresh} onDismiss={() => setError("")} testId="dsr-error" />
      <MetricRow testId="dsr-kpi" items={[kartu("berjalan", "Berjalan", "dsr-kpi-open"), kartu("delivered", "Menunggu keputusan", "dsr-kpi-delivered"), kartu("revision", "Minta revisi", "dsr-kpi-revision"), kartu("terlambat", "Lewat tenggat", "dsr-kpi-overdue")]} />
      <PageTabs testId="dsr-tabs" value={tab} onChange={setTab} ariaLabel="Tampilan permintaan desain"
        tabs={[{ key: "board", label: "Papan", testId: "dsr-tab-board" }, { key: "list", label: "Daftar", testId: "dsr-tab-list" }]} />
      <ListToolbar testId="dsr-toolbar" count={<><span data-testid="dsr-kpi-total">{paged.total}</span> permintaan</>}
        actions={<>
          {canReport ? <Button testId="dsr-report-link-open" onClick={() => go("designer-kpi", { preset: { tab: "dsr" } })}>Rapor desainer</Button>
            : canReportMine ? <Button testId="dsr-myreport-link-open" onClick={() => go("hr-my-profile", { preset: { section: "kpi", tab: "dsr" } })}>Rapor saya</Button> : null}
          {canCreate && <Button jenis="utama" icon={Plus} testId="dsr-create-button" onClick={() => setShowCreate(true)}>Buat permintaan</Button>}
        </>}>
        <SearchInput testId="dsr-search" className="sm:!w-44" placeholder="Cari permintaan" value={search} onChange={setSearch} />
        <SaringHp testId="dsr-saring" aktif={[statusFilter, line, minRevision].filter(Boolean).length} onReset={kosongkan}>
          <FilterSelect testId="dsr-chips" ariaLabel="Status permintaan" value={statusFilter} onChange={(v) => setStatusFilter(v || "")}
            options={[{ key: "", label: "Semua status", count: jumlah[""] }, ...Object.entries(SEMU).map(([key, x]) => ({ key, label: x.label, count: jumlah[key] })),
              ...DSR_BOARD_ORDER.map((s) => ({ key: s, label: DSR_STATUS_LABEL[s], count: jumlah[s] }))]} />
          <LineFilter value={line} onChange={setLine} storageKey="design-requests" allowed={currentUser?.allowed_line_codes} testId="dsr-line-filter" />
          <FilterSelect testId="dsr-revision-filter" ariaLabel="Revisi" value={minRevision} onChange={(v) => setMinRevision(v || "")} options={REVISION_FILTER_OPTIONS.map((o) => ({ key: o.value, label: o.label }))} />
        </SaringHp>
      </ListToolbar>

      {tab === "board" && rows.length > 0 ? (
        <Papan rows={rows} status={statusFilter} total={paged.total} onOpen={openDetail} onDaftar={() => setTab("list")} />
      ) : (
        <ResponsiveTable testId="dsr" what="permintaan desain" rows={rows} loading={paged.loading} error={paged.error} onRetry={paged.refresh} filtered={disaring} onReset={kosongkan} empty={kosong}
          onRowClick={(r) => openDetail(r.id)} activeKey={detail?.id}
          columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (r) => <span className="font-semibold text-kn-action">{r.number}</span> },
            { key: "brief", header: "Permintaan", mobile: "subtitle", lebar: 330 },
            { key: "designer", header: "Desainer", priority: 2, value: (r) => actorLabel(r.assigned_name, "Belum ditugaskan") },
            { key: "due", header: "Tenggat", priority: 1, render: (r) => (r.due_date ? <span className={r.is_overdue ? "font-semibold text-kn-danger-text" : ""}>{formatDateId(r.due_date, "dd MMM yyyy")}{r.is_overdue ? " terlambat" : ""}</span> : "—") },
            { key: "status", header: "Status", mobile: "badge", render: (r) => <><StatusBadge status={r.status} tone={nadaPil(DSR_STATUS_CLASS[r.status])} label={DSR_STATUS_LABEL[r.status] || r.status_label} />
              {r.revision_count > 0 && <Samping testId={`dsr-row-revision-${r.id}`}>revisi ke-{r.revision_count}</Samping>}</> },
          ]}
          footer={<PaginationBar testId="dsr-pager" label="permintaan" {...propHalaman(paged)} exportConfig={{ columns: CSV_COLUMNS, rows, fetchAll: paged.fetchAll, filename: "permintaan-desain" }} />} />
      )}

      <DesignRequestCreateModal open={showCreate} onClose={() => setShowCreate(false)} meta={meta} orders={orders} onCreated={() => { setShowCreate(false); muat(); }} />
      {detail && (
        <DetailModal framed onClose={() => setDetail(null)} label="Rincian permintaan desain" testId="dsr-detail-modal">
          <DesignRequestDetailPanel doc={detail} meta={meta} onChanged={(fresh) => { if (fresh) setDetail(fresh); muat(); }} onClose={() => { setDetail(null); muat(); }} />
        </DetailModal>
      )}
    </div>
  );
}
