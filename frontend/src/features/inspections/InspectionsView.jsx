/**
 * InspectionsView — FASE I · **INSPEKSI & QC SEBAGAI DOKUMEN** (`<ENT>/INS-#####`).
 *
 * Lembar kerja pemilik ("Inspect PO", "Inspect Retur", "Inspect retur & replacement")
 * akhirnya punya dokumennya: siapa memeriksa, kapan, atas dasar sample yang mana, dan
 * keputusannya. Tiga peran memakai layar yang sama:
 *  - **Kepala gudang / manajer**: menugaskan petugas (SPK penerimaan PO sudah LAHIR
 *    OTOMATIS saat barang masuk antrean QC — tidak dibuat dari nol), lalu memutuskan.
 *  - **Petugas Bagian Inspect**: mengisi cacat per roll + hasil warna & handfeel
 *    dibanding sample yang di-ACC; grade muncul sendiri dari poin.
 *  - **Manajer**: melepas tahanan barang yang warnanya beda (keputusan pemilik #5).
 *
 * Kartu ringkasan SELALU dari agregat server (`stats`) — pelajaran FASE P5: lencana
 * yang dihitung dari isi halaman diam-diam menyusut begitu daftarnya berhalaman.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import LineFilter from "../../components/LineFilter";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";   // pola UI 16 Nov
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import QtyDual from "../../components/QtyDual";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringHp from "../../components/SaringHp";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku
import { can } from "../../config/roles";
import { usePagedList } from "../../hooks/usePagedList";
import useViewPreset from "../../hooks/useViewPreset";
import { qtyDualCsvColumns } from "../../utils/qtyDualCsv";
import { Samping } from "../purchasing/daftarBagian";
import InspectionDetailPanel from "./InspectionDetailPanel";
import InspectionFormModal from "./InspectionFormModal";
import RandomCheckModal from "./RandomCheckModal";
import { kalimatPecahan } from "../../utils/pecahanPt";   // G3-A
import { notifySuccess } from "../../utils/feedback";
import {
  apiText, getInspection, INS_BOARD_ORDER, INS_KIND_LABEL, INS_KIND_SHORT,
  INS_STATUS_LABEL, inspectionsMeta, qcTasksWithoutDoc,
} from "./inspectionsApi";

// Kolom CSV: dua satuan memakai `qtyDualCsvColumns` (FASE U / INV-QTY-01) supaya
// kolom Roll di berkas unduhan TIDAK pernah dihitung ulang di layar — angka yang
// dihitung dua kali adalah angka yang akan menyimpang.
const CSV_COLUMNS = [
  { key: "number", header: "Nomor" },
  { header: "Jenis", get: (r) => INS_KIND_LABEL[r.kind] || r.kind || "" },
  { key: "ref_doc_number", header: "Dokumen sumber" },
  { header: "Pemasok / Pelanggan", get: (r) => r.supplier_name || r.customer_name || "" },
  { key: "assigned_name", header: "Petugas inspect" },
  { key: "spk_date", header: "Tanggal SPK" },
  { header: "Status", get: (r) => INS_STATUS_LABEL[r.status] || r.status || "" },
  { key: "baseline_sample_number", header: "Acuan sample" },
].concat(
  qtyDualCsvColumns({ itemsOf: (r) => r.lines || [], rollHeader: "Roll",
                      measureHeader: "Jumlah" }),
).concat([
  { header: "Poin cacat", type: "number", get: (r) => (r.summary || {}).points_total },
  { header: "Baris ditahan", type: "int", get: (r) => (r.summary || {}).hold },
  { key: "decision_label", header: "Keputusan" },
]);

/** "Belum selesai" = saringan bawaan: SPK yang sudah diputuskan tidak menutupi yang masih harus dikerjakan. */
const TERBUKA = "draft,assigned,in_progress";
const STATUS_PENDEK = { draft: "Belum ditugaskan", assigned: "Ditugaskan", in_progress: "Sedang diperiksa", done: "Selesai", closed: "Ditutup" };

/** Satu status per baris: barang yang masih ditahan (merah) lebih penting daripada status SPK-nya. */
function StatusSpk({ r }) {
  const ditahan = (r.summary || {}).hold || 0;
  if (ditahan && ["done", "closed"].includes(r.status)) return <StatusBadge status="hold" tone="danger" icon="lock" testId={`ins-hold-badge-${r.id}`} label={`${ditahan} roll ditahan`} />;
  return (
    <>
      <StatusBadge status={r.status} domain="inspection" label={STATUS_PENDEK[r.status]} testId={`ins-status-${r.id}`} />
      {ditahan ? <Samping perlu testId={`ins-hold-badge-${r.id}`}>{ditahan} ditahan</Samping> : r.status === "done" && r.decision_label ? <Samping>{r.decision_label}</Samping> : null}
    </>
  );
}

// Kolom daftar SPK (satu definisi → tabel di desktop, kartu di HP; fase 3 · P5 L-04).
const KOLOM = [
  { key: "number", header: "Nomor", mobile: "title", render: (r) => <span className="font-semibold text-kn-action" data-testid={`ins-open-${r.id}`}>{r.number}</span> },
  { key: "kind", header: "Jenis", priority: 1, lebar: 170, render: (r) => (INS_KIND_SHORT[r.kind] || r.kind || "").split(" (")[0] },
  { key: "ref", header: "Dokumen", priority: 3, render: (r) => r.ref_doc_number || "—" },
  { key: "pihak", header: "Pemasok atau pelanggan", mobile: "subtitle", lebar: 210, render: (r) => r.supplier_name || r.customer_name || "—" },
  { key: "assigned", header: "Petugas", priority: 2, lebar: 140, render: (r) => r.assigned_name || "Belum ada" },
  { key: "qty", header: "Barang", align: "right", mobile: "amount",
    render: (r) => { const s = r.summary || {}; return <QtyDual rolls={s.rolls} measure={s.measure} unit={s.unit} testId={`ins-qty-${r.id}`} compact />; } },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusSpk r={r} /> },
];

export default function InspectionsView({ currentUser, selectedEntity = "all", focusDoc, onClearFocus }) {
  const [meta, setMeta] = useState({
    kinds: [], statuses: [], decisions: [], color_results: [], handfeel_results: [],
    officers: [], policy: {}, role: "", can_release_hold: false,
  });
  const [kindFilter, setKindFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState(TERBUKA);
  const [holdOnly, setHoldOnly] = useState(false);
  const [line, setLine] = useState("");
  const [search, setSearch] = useState("");
  const [detail, setDetail] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [showRandom, setShowRandom] = useState(false);
  const [orphanTasks, setOrphanTasks] = useState([]);
  const [error, setError] = useState("");

  // Fase 3 · P5 — D-28: papan "Barang ditahan QC" (Beranda manajer, Operasi Gudang) kini TAUTAN ke sini dengan
  // preset `{ hold: true }` → saringan "Hanya yang DITAHAN"; keputusan lepas/tolak hanya di rincian SPK.
  useViewPreset("inspections", (p) => { if (p.hold !== undefined) { setHoldOnly(!!p.hold); if (p.hold) setStatusFilter(""); } });

  const canCreate = can(currentUser?.permissions, "inspection", "create");   // FE-04 — izin efektif

  const params = useMemo(() => {
    const p = {};
    if (kindFilter) p.kind = kindFilter;
    if (statusFilter) p.status = statusFilter;
    if (holdOnly) p.hold_only = true;
    if (line) p.line = line;
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    return p;
  }, [kindFilter, statusFilter, holdOnly, line, selectedEntity]);

  const paged = usePagedList("/inspections", { pageSize: 25, params, search });
  const stats = paged.raw?.stats || {};   // hitungan server untuk jenis, lini, dan pencarian yang sama dengan daftarnya

  useEffect(() => {
    inspectionsMeta(selectedEntity)
      .then(setMeta)
      .catch((e) => setError(apiText(e, "Gagal memuat pilihan layar inspeksi.")));
  }, [selectedEntity]);

  const loadOrphans = useCallback(() => {
    qcTasksWithoutDoc().then(setOrphanTasks).catch(() => setOrphanTasks([]));
  }, []);
  useEffect(() => { loadOrphans(); }, [loadOrphans]);

  // Deep-link dari Meja MD / Meja Admin Gudang: saring ke nomor SPK + buka detailnya.
  useEffect(() => {
    if (focusDoc?.focus_type !== "inspection" || !focusDoc.focus_id) return;
    // Fase 3 · P5 — dulu nomor dikutip (`"KSC/INS-…"`) lalu dikirim apa adanya sebagai regex server → daftar di
    // belakang rincian selalu "Tidak ada SPK yang cocok". Nomor polos = cocok dengan dokumen itu.
    if (focusDoc.number) { setSearch(focusDoc.number); setStatusFilter(""); }
    getInspection(focusDoc.focus_id).then(setDetail).catch(() => {});
    onClearFocus?.();
  }, [focusDoc?.focus_id]); // eslint-disable-line

  const openDetail = useCallback(async (id) => {
    try { setDetail(await getInspection(id)); }
    catch (e) { setError(apiText(e, "Gagal memuat rincian inspeksi.")); }
  }, []);

  const refreshAll = useCallback(() => {
    paged.refresh(); loadOrphans();
  }, [paged, loadOrphans]);

  const terbuka = (stats.draft ?? 0) + (stats.assigned ?? 0) + (stats.in_progress ?? 0);
  const kindOptions = [{ key: "", label: "Semua jenis" }, ...(meta.all_kinds || meta.kinds || []).map((k) => ({ key: k.value, label: INS_KIND_SHORT[k.value] || k.label }))];
  const statusOptions = [{ key: "", label: "Semua status", count: stats.total ?? 0 }, { key: TERBUKA, label: "Belum selesai", count: terbuka },
    ...INS_BOARD_ORDER.map((s) => ({ key: s, label: STATUS_PENDEK[s] || INS_STATUS_LABEL[s], count: stats[s] ?? 0 }))];
  const policy = meta.policy || {};
  const kosongkan = () => { setKindFilter(""); setStatusFilter(TERBUKA); setHoldOnly(false); setLine(""); setSearch(""); };
  // Kartu angka = saringan cepat: menghitung daftar yang sama (jenis & pencarian ikut dihitung server).
  const kartu = (label, value, key, tid) => ({ label, value: value ?? 0, testId: tid, active: !holdOnly && statusFilter === key, onClick: () => { setHoldOnly(false); setStatusFilter(statusFilter === key && !holdOnly ? "" : key); } });
  const kpis = [
    kartu("Belum selesai", terbuka, TERBUKA, "ins-kpi-terbuka"),
    kartu("Belum ditugaskan", stats.draft, "draft", "ins-kpi-draft"),
    kartu("Sedang diperiksa", stats.in_progress, "in_progress", "ins-kpi-progress"),
    // Barang ditahan bisa ada di SPK yang sudah ditutup → status dibuka ke semua.
    { label: "Ada barang ditahan", value: stats.hold ?? 0, testId: "ins-kpi-hold", active: holdOnly, tone: "var(--kn-danger-text)", onClick: () => { setStatusFilter(holdOnly ? TERBUKA : ""); setHoldOnly(!holdOnly); } },
  ];

  return (
    <div data-testid="inspections-view" className="view-container">
      {/* Kebijakan berlaku dibuka di ?, bukan paragraf permanen (pola UI, M24). */}
      <PageHeader title="SPK Inspeksi & QC" testId="ins-header"
        help={(
          <span data-testid="ins-policy-note">
            Warna beda dari sample: <strong>{policy.color_mismatch_label || "—"}</strong>. Handfeel beda: <strong>{policy.handfeel_mismatch_label || "—"}</strong>.
            {" "}Warna dan handfeel diperiksa MD Quality, yang juga melepas atau menolak barang ditahan. Cacat 4 titik dan grade diisi QC. Manajer bisa melepas barang ditahan dengan alasan tertulis.
            {" "}SPK penerimaan PO lahir sendiri saat barang masuk antrean QC.
          </span>
        )} />
      <ErrorNotice message={error} onRetry={refreshAll} onDismiss={() => setError("")} testId="ins-error" />
      <MetricRow testId="ins-kpis" items={kpis} />

      {/* Jaring pengaman: tugas QC tanpa SPK (biasanya kosong) */}
      {orphanTasks.length > 0 && (
        <div data-testid="ins-orphan-tasks" className="notice-bar warning">
          <span>{orphanTasks.length} barang masuk antrean QC tanpa SPK: {orphanTasks.slice(0, 3).map((t) => (
            <span key={t.id} data-testid={`ins-orphan-${t.id}`}>{t.po_number || "tanpa PO"} {t.product_name || ""} (<QtyDual rolls={t.qty_rolls} measure={t.quantity} unit={t.unit} testId={`ins-orphan-qty-${t.id}`} compact />){" "}</span>))}
            {orphanTasks.length > 3 ? "dan lainnya" : ""}</span>
          {canCreate && <button type="button" data-testid="ins-orphan-buat" onClick={() => setShowCreate(true)}>Buat SPK</button>}
        </div>
      )}

      <ListToolbar testId="ins-filters" count={`${paged.total ?? 0} SPK`}
        actions={(
          <>
            {meta.can_random_check && <Button testId="ins-random-check-button" onClick={() => setShowRandom(true)}>Cek acak stok</Button>}
            {canCreate && <Button jenis="utama" icon={Plus} testId="ins-create-button" onClick={() => setShowCreate(true)}>Buat SPK</Button>}
          </>
        )}>
        <SearchInput testId="ins-search" className="sm:!w-56" placeholder="Cari nomor, pemasok, petugas" value={search} onChange={setSearch} />
        <SaringHp testId="ins-saring" aktif={[kindFilter, statusFilter !== TERBUKA, line].filter(Boolean).length} onReset={kosongkan}>
          <FilterSelect testId="ins-status-filter" ariaLabel="Status SPK" value={statusFilter} onChange={(v) => setStatusFilter(v || "")} options={statusOptions} />
          <FilterSelect testId="ins-kind-filter" ariaLabel="Jenis inspeksi" value={kindFilter} onChange={(v) => setKindFilter(v || "")} options={kindOptions} />
          <LineFilter value={line} onChange={setLine} storageKey="inspections" allowed={currentUser?.allowed_line_codes} testId="ins-line-filter" />
        </SaringHp>
      </ListToolbar>

      <ResponsiveTable testId="ins-list" what="SPK" rows={paged.items || []} rowKey="id" rowTestId={(r) => `ins-row-${r.id}`} columns={KOLOM} loading={paged.loading} error={paged.error} onRetry={paged.refresh}
        onRowClick={(r) => openDetail(r.id)} activeKey={detail?.id} filtered={Boolean(kindFilter || holdOnly || line || search || (statusFilter && statusFilter !== TERBUKA))} onReset={kosongkan}
        empty={statusFilter === TERBUKA && (stats.total ?? 0) > 0 ? "Semua SPK sudah selesai diperiksa. Pilih Semua status untuk melihat yang lama." : "Belum ada SPK. SPK penerimaan PO lahir sendiri saat barang masuk antrean QC; untuk retur atau barang pengganti, buat di sini."}
        footer={(
          <PaginationBar testId="ins-pager" label="SPK" {...propHalaman(paged)}
            exportConfig={{ columns: CSV_COLUMNS, rows: paged.items, fetchAll: paged.fetchAll, filename: "inspeksi-qc" }}
            exportSpec={{ dataset: "inspections", label: "spk-inspeksi", search,
              filters: [kindFilter && ["kind", "eq", kindFilter], statusFilter && (statusFilter.includes(",") ? ["status", "in", statusFilter.split(",")] : ["status", "eq", statusFilter]),
                line && ["line_code", "eq", line]], sort: [{ key: "created_at", dir: "desc" }],
              unsupported: holdOnly ? "Saringan barang ditahan belum bisa diikuti berkas Excel. Matikan saringan itu atau pakai CSV." : "" }} />
        )} />

      <InspectionFormModal
        open={showCreate} onClose={() => setShowCreate(false)} meta={meta}
        orphanTasks={orphanTasks}
        onCreated={() => { setShowCreate(false); refreshAll(); }}
      />

      <RandomCheckModal
        open={showRandom} onClose={() => setShowRandom(false)} meta={meta}
        onCreated={(doc) => {
          const pecah = kalimatPecahan(doc, "SPK");
          if (pecah) notifySuccess("Cek acak dibuat", pecah);
          setShowRandom(false); refreshAll(); if (doc) setDetail(doc);
        }}
      />

      {detail && (
        <DetailModal onClose={() => setDetail(null)} label="Rincian SPK inspeksi"
          size="xl" testId="ins-detail-modal" framed>
          <InspectionDetailPanel
            doc={detail} meta={meta} currentUser={currentUser}
            onChanged={(fresh) => {
              if (fresh) setDetail(fresh);
              // B1 (26 Okt) — respons aksi tidak memuat kolom hitungan server (`held_rolls`, `sampling`); muat ulang
              // rincian supaya peringatan "roll masih ditahan" tetap lengkap sesudah baris diperiksa/dilepas.
              if (fresh?.id) getInspection(fresh.id).then((d) => { if (d) setDetail(d); }).catch(() => {});
              refreshAll();
            }}
          />
        </DetailModal>
      )}
    </div>
  );
}
