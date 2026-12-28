/**
 * RndSamplesView — layar **Sample R&D** (labdip · handfeel · proofing), dibuat SEMIRIP mungkin dengan
 * papan Permintaan Desain: kartu ringkasan, PageTabs **Papan** (kolom per status) · **Daftar** (tabel/kartu)
 * · **Galeri** (kartu bersampul foto bukti), chip jenis dari MASTER `/api/rnd/sample-types`, lalu pop-up
 * rincian bergaya studio dengan tab per jenis.
 *
 * Fase 3 · P6 (D-24b, keputusan pemilik 26 Okt): Labdip/Handfeel/Proofing (`SampleTypeGalleryView`) bukan
 * lagi layar sendiri — galeri per jenis = mode Galeri + chip jenis di layar ini. Id lama `rnd-labdip` dkk.
 * menjadi alias `rnd-samples` dengan preset `{ mode: "gallery", type, purpose: "all" }` (diaktifkan P8),
 * dibaca lewat `useViewPreset`. Aturan L-01: satu bilah tab (PageTabs) + saringan berupa chip/KNSelect.
 *
 * Mekanisme di server TIDAK berubah (kirim ke supplier → round → nilai → pemenang).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import LineFilter from "../../components/LineFilter";
import DetailModal from "../../components/DetailModal";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import HelpTip from "../../components/HelpTip";
import PageTabs from "../../components/PageTabs";
import SaringHp from "../../components/SaringHp";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown
import { REVISION_FILTER_OPTIONS } from "../../components/RevisionProgress";
import { useAppNav } from "../../context/AppNavContext";
import useViewPreset from "../../hooks/useViewPreset";
import { WRITE_BLOCK_HINT } from "../../utils/writeScope";
import { usePtBelumDipilih } from "../../components/EntityGatedButton";
import EmptyState from "../../components/EmptyState";
import SampleFormModal from "./SampleFormModal";
import PicQueuePanel from "./PicQueuePanel";
import SampleDetailPanel from "./SampleDetailPanel";
import SampleBoard from "./SampleBoard";
import SampleListTable from "./SampleListTable";
import SampleGalleryPanel from "./SampleGalleryPanel";
import { listSamples, sampleTypes } from "./rndApi";
import { cleanRndNote, errMsg, SAMPLE_BOARD_ORDER, SAMPLE_STATUS_META } from "./rndMeta";
import { typeLabel, typeMeta } from "./sampleTypeMeta";
import {
  filterSamples, LEGACY_TYPE_VIEW, PURPOSE_OPTIONS, purposeParam, SAMPLE_MODES, statusCounts, TERLAMBAT,
} from "./sampleViewUtils";
import { can } from "../../config/roles";

const TITLE = { revalidation: "Uji Ulang SKU" };
const STATUS_KEYS = [...SAMPLE_BOARD_ORDER, "cancelled"];
const MODE_KEYS = SAMPLE_MODES.map((m) => m.key);
const PURPOSE_KEYS = PURPOSE_OPTIONS.map((p) => p.key);

export default function RndSamplesView({ currentUser, selectedEntity, focus, onFocusConsumed, purpose = "",
  view = "", initialMode = "board", initialType = "" }) {
  // Preset navigasi (alias `rnd-labdip` → `rnd-samples` {mode:"gallery", type:"labdip", purpose:"all"}).
  const presetView = view || (purpose === "revalidation" ? "rnd-revalidation" : "rnd-samples");
  const preset = useViewPreset(presetView, (p) => applyPreset(p));
  const ulang = purpose === "revalidation";   // U10 (28 Des) — uji ulang cukup Daftar; fotonya dilihat di rincian
  const [pilihan, setMode] = useState(() => (MODE_KEYS.includes(preset?.mode) ? preset.mode : initialMode));
  const mode = ulang ? "list" : pilihan;
  const [type, setType] = useState(() => (preset?.type !== undefined ? preset.type || "" : initialType));
  const [galleryPurpose, setGalleryPurpose] = useState(() => (PURPOSE_KEYS.includes(preset?.purpose) ? preset.purpose : "all"));
  const [rows, setRows] = useState([]);
  const [types, setTypes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [okMsg, setOkMsg] = useState("");
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [minRevision, setMinRevision] = useState("");
  const [lineFilter, setLineFilter] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [openId, setOpenId] = useState("");
  const [openType, setOpenType] = useState("");
  const [focusRoundId, setFocusRoundId] = useState("");
  const [prefill, setPrefill] = useState(null);
  const [pendingNumber, setPendingNumber] = useState("");
  const [queueKey, setQueueKey] = useState(0);

  function applyPreset(p) {
    if (MODE_KEYS.includes(p?.mode)) setMode(p.mode);
    if (p?.type !== undefined) setType(p.type || "");
    if (PURPOSE_KEYS.includes(p?.purpose)) setGalleryPurpose(p.purpose);
  }

  // PR-T7 — Buat = `rnd.create` (POST /rnd/samples); antrean PIC uji ulang = `rnd.assess` (GET /rnd/revalidation/pic-queue).
  const canCreate = can(currentUser?.permissions, "rnd", "create");
  const canPic = can(currentUser?.permissions, "rnd", "assess");
  // UAT 24 Okt (audit UI tahap 2) — G5-63: mode "Semua badan usaha" hanya-lihat → tombol buat nonaktif.
  const scopeWritable = !usePtBelumDipilih(selectedEntity || "all");
  const gallery = mode === "gallery";
  const serverPurpose = purposeParam(mode, purpose, galleryPurpose);

  // `hidden_views` peran kustom terhadap id lama (`rnd-labdip` dkk.) menyembunyikan chip jenisnya (§1.1.6).
  // Di luar AppNavProvider (`role` kosong) tidak ada gerbang — server tetap penjaga data.
  const nav = useAppNav();
  const typeAllowed = useCallback((code) => !nav.role || !LEGACY_TYPE_VIEW[code] || nav.canOpen(LEGACY_TYPE_VIEW[code]),
    [nav]);
  useEffect(() => { if (type && !typeAllowed(type)) setType(""); }, [type, typeAllowed]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { limit: 300 };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      if (type) params.sample_type = type;
      if (lineFilter) params.line = lineFilter;
      if (serverPurpose) params.purpose = serverPurpose;   // UAT 24 Okt (P4.1) — dua pintu: produk baru / uji ulang
      const res = await listSamples(params);
      setRows(res?.items || []);
      setError("");
      setQueueKey((k) => k + 1);
    } catch (e) {
      setError(errMsg(e, "Gagal memuat permintaan sample."));
    } finally { setLoading(false); }
  }, [selectedEntity, type, lineFilter, serverPurpose]);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    if (lineFilter) p.line = lineFilter;
    sampleTypes(p).then((r) => setTypes(Array.isArray(r) ? r : [])).catch(() => {});
  }, [selectedEntity, lineFilter]);

  // Deep-link masuk (Pustaka Warna / kartu desain / tautan "asal harga").
  useEffect(() => {
    if (!focus?.nonce) return;
    if (focus.sampleId) { setOpenId(focus.sampleId); setFocusRoundId(focus.roundId || ""); }
    else if (focus.sampleNumber) setPendingNumber(focus.sampleNumber);
    if (focus.productId) {   // UAT 24 Okt (P5.2) — "Uji ulang SKU ini" dari spesifikasi yang kombinasinya sudah ada
      setPrefill({ product: focus.product || { id: focus.productId }, source_label: focus.productLabel || "" });
      setShowForm(true);
    }
    if (focus.colorId || focus.designId) {
      setPrefill({
        color_id: focus.colorId || "", design_id: focus.designId || "",
        need_design: Boolean(focus.designId),
        source_label: focus.colorLabel || focus.designLabel || "",
      });
      setShowForm(true);
    }
    onFocusConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.nonce]);

  useEffect(() => {
    if (!pendingNumber || rows.length === 0) return;
    const hit = rows.find((r) => r.number === pendingNumber);
    if (hit) { setOpenId(hit.id); setPendingNumber(""); }
  }, [pendingNumber, rows]);

  const filtered = useMemo(() => filterSamples(rows, { status: statusFilter, minRevision, q, gallery }),
    [rows, statusFilter, minRevision, q, gallery]);
  const counts = useMemo(() => statusCounts(rows, { gallery }), [rows, gallery]);

  const typeLbl = type ? typeLabel(type, types).split(" (")[0] : "";
  const meta = type ? typeMeta(type, types) : {};
  const typeOptions = [{ key: "", label: "Semua jenis", testId: "rnd-samples-filter-all" },
    ...types.filter((t) => typeAllowed(t.value)).map((t) => ({ key: t.value, label: t.label.split(" (")[0], testId: `rnd-samples-filter-${t.value}` }))];
  const statusOptions = [{ key: "", label: "Semua status", count: counts[""] || 0, testId: "rnd-samples-chip-all" },
    ...STATUS_KEYS.filter((s) => !gallery || s !== "cancelled" || counts.cancelled)
      .map((s) => ({ key: s, label: SAMPLE_STATUS_META[s].label, count: counts[s] || 0, testId: `rnd-samples-chip-${s}` })),
    { key: TERLAMBAT, label: "Ronde terlambat", count: counts[TERLAMBAT] || 0, testId: "rnd-samples-chip-overdue" }];
  const closeDetail = () => { setOpenId(""); setOpenType(""); setFocusRoundId(""); };
  const openSample = (id, code = "") => { setOpenId(id); setOpenType(code); };
  const resetFilters = () => { setStatusFilter(""); setMinRevision(""); setQ(""); };
  const createLabel = purpose === "revalidation" ? "Buat uji ulang" : "Buat permintaan";
  const hasFilter = Boolean(statusFilter || minRevision || q.trim());

  // Kosong = sebabnya + satu tindakan (ResponsiveTable memakai teks yang sama).
  const kosong = !canCreate ? "Permintaan sample badan usaha ini akan muncul di sini."
    : purpose === "revalidation" && !gallery ? "Belum ada uji ulang. Uji ulang memeriksa lagi SKU yang sudah dijual ke pemasok yang berkontrak."
      : typeLbl ? `Belum ada sample ${typeLbl.toLowerCase()}. Buat permintaan, lalu kirim ke pemasok.`
        : "Belum ada permintaan sample. Buat permintaan, lalu kirim ke satu atau beberapa pemasok untuk dibandingkan.";
  const emptyNode = (
    <EmptyState testId="rnd-samples-empty" kind={hasFilter ? "filtered" : "empty"} what="permintaan" title={hasFilter ? undefined : kosong} onReset={resetFilters}
      actionLabel={canCreate && scopeWritable ? createLabel : undefined} onAction={canCreate && scopeWritable ? () => setShowForm(true) : undefined} />
  );
  const kartu = (key, label, tid) => ({ label, value: counts[key] || 0, testId: `rnd-samples-kpi-${tid}`, active: statusFilter === key,
    tone: key === TERLAMBAT ? "var(--kn-danger-text)" : undefined, onClick: () => setStatusFilter(statusFilter === key ? "" : key) });

  // Satu bilah untuk papan, daftar, dan galeri; galeri menambahkan saringan hasil dan buktinya di bilah yang sama.
  const bilah = (tambahan, jumlah, kata = "permintaan") => (
    <ListToolbar testId="rnd-samples-toolbar" count={<><span data-testid="rnd-samples-kpi-total">{jumlah ?? filtered.length}</span> {kata}</>}
      actions={canCreate && <Button jenis="utama" icon={Plus} testId="rnd-sample-create-button" onClick={() => setShowForm(true)} disabled={!scopeWritable}
        title={scopeWritable ? undefined : WRITE_BLOCK_HINT}>{createLabel}</Button>}>
      <SearchInput testId="rnd-samples-search" className="sm:!w-44" placeholder="Cari nomor atau judul" value={q} onChange={setQ} />
      <SaringHp testId="rnd-samples-saring" aktif={[statusFilter, type, lineFilter, minRevision].filter(Boolean).length} onReset={() => { resetFilters(); setType(""); setLineFilter(""); }}>
        <FilterSelect testId="rnd-samples-status" ariaLabel="Status sample" value={statusFilter} onChange={(v) => setStatusFilter(v || "")} options={statusOptions} />
        <FilterSelect testId="rnd-samples-filters" ariaLabel="Jenis sampling" value={type} onChange={(v) => setType(v || "")} options={typeOptions} />
        {gallery && <FilterSelect testId="rnd-samples-purpose" ariaLabel="Tujuan sample" value={galleryPurpose} onChange={setGalleryPurpose} options={PURPOSE_OPTIONS} />}
        <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="rnd-samples" allowed={currentUser?.allowed_line_codes} testId="rnd-samples-line-filter" />
        <FilterSelect testId="rnd-samples-revision-filter" ariaLabel="Revisi" value={minRevision} onChange={(v) => setMinRevision(v || "")}
          options={REVISION_FILTER_OPTIONS.map((o) => ({ key: o.value, label: o.label }))} />
      </SaringHp>
      {tambahan}
      {gallery && meta.notes && <HelpTip testId="rnd-samples-type-notes" text={cleanRndNote(meta.notes)} label={`Tentang ${typeLbl.toLowerCase() || "jenis ini"}`} />}
    </ListToolbar>
  );

  return (
    <div data-testid="rnd-samples-view" data-mode={mode} className="view-container">
      <PageHeader title={<span data-testid="rnd-samples-title">{TITLE[purpose] || "Sample R&D"}</span>}
        help={purpose === "revalidation" ? "Memeriksa lagi SKU yang sudah dijual ke pemasok yang berkontrak atau pernah menerima PO. Tidak membuat SKU baru."
          : "Urutannya: handfeel, lalu labdip dari handfeel yang sudah ACC (boleh banyak warna), lalu spesifikasi dan SKU. Proofing dikerjakan di atas kain dasar yang sudah lolos."} />
      <OkNotice message={okMsg} onDismiss={() => setOkMsg("")} testId="rnd-samples-ok" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="rnd-samples-error" />
      {pendingNumber && (
        <div className="notice-bar warning" data-testid="rnd-samples-pending-number"><span>Mencari permintaan <b>{pendingNumber}</b>. Bila tidak muncul, permintaan itu mungkin milik PT lain.</span></div>
      )}
      <MetricRow testId="rnd-samples-stats" items={[kartu("sent", "Terkirim ke pemasok", "sent"), kartu("in_progress", "Dikerjakan", "in-progress"), kartu("assessed", "Ada yang ACC", "assessed"), kartu(TERLAMBAT, "Ronde terlambat", "overdue")]} />
      {canPic && !gallery && <PicQueuePanel refreshKey={queueKey} onOpen={setOpenId} />}

      {/* L-01: satu bilah tab (cara menampilkan); semua yang lain adalah saringan dalam satu bilah. */}
      {!ulang && <PageTabs testId="rnd-samples-tabs" value={mode} onChange={setMode} tabs={SAMPLE_MODES} ariaLabel="Tampilan sample" />}
      {!gallery && bilah()}
      {gallery ? (
        <SampleGalleryPanel rows={filtered} code={type} label={typeLbl} loading={loading} emptyNode={emptyNode} onOpen={openSample} bilah={bilah} />
      ) : mode === "list" ? (
        <SampleListTable rows={filtered} types={types} onOpen={(id) => openSample(id)} ujiUlang={purpose === "revalidation"} semuaPT={!selectedEntity || selectedEntity === "all"}
          loading={loading} filtered={hasFilter} onReset={resetFilters} empty={kosong} />
      ) : loading ? (
        <EmptyState kind="loading" what="permintaan sample" testId="rnd-samples-loading" />
      ) : (
        <SampleBoard rows={filtered} kosong={emptyNode} types={types} statusFilter={statusFilter} onOpen={(id) => openSample(id)} onShowList={() => setMode("list")} />
      )}

      {showForm && (
        <SampleFormModal selectedEntity={selectedEntity} prefill={prefill} purpose={purpose} lockType={prefill ? "" : type}
          onClose={() => { setShowForm(false); setPrefill(null); }}
          onSaved={(created) => {
            setShowForm(false); setPrefill(null); load(); setOpenId(created?.id || "");
            if (created?.number) setOkMsg(`Permintaan ${created.number} tersimpan.`);
          }} />
      )}
      {openId && (
        <DetailModal framed onClose={closeDetail} label="Rincian sample" testId="sample-detail-modal">
          <SampleDetailPanel key={openId} sampleId={openId} currentUser={currentUser} types={types} initialType={openType || type}
            focusRoundId={focusRoundId} onClose={closeDetail} onChanged={load} onOpenSample={(id) => openSample(id)} />
        </DetailModal>
      )}
    </div>
  );
}
