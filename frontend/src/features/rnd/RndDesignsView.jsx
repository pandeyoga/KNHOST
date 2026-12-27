/**
 * RndDesignsView — **Desain & Pattern (Master)**: daftar berkartu + filter lengkap
 * (jenis · kategori · status · desainer · tag · produk · warna · nilai · artwork) dan
 * halaman detail per desain (siklus hidup, versi & nilai, timeline, umpan balik, colorway).
 *
 * Fase 3 · P6 (D-09, keputusan pemilik 26 Okt) — "Galeri Desain (Showcase)" (`cs-design-gallery`,
 * `DesignGalleryView`) bukan lagi layar kedua: kini mode tampilan **Galeri** di sini (kartu sampul besar +
 * saringan kepemilikan/diproduksi, hanya desain ACC). Klik kartu di mode mana pun membuka rincian desain yang
 * SAMA (`DesignDetailPage`; kepemilikan & klaim = tab di rincian). Alias `cs-design-gallery` → `rnd-designs`
 * preset `{ mode: "gallery", status: "acc" }` diaktifkan P8 dan dibaca lewat `useViewPreset`.
 * G7-L2 — lima baris saringan menjadi satu bilah: cari, status, lini, dan tombol Saring untuk 13 saringan lainnya.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, SlidersHorizontal } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import KNSelect from "../../components/KNSelect";
import LineFilter from "../../components/LineFilter";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import EmptyState from "../../components/EmptyState";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useIsMobile from "../../hooks/useIsMobile";
import usePagedRows from "../../hooks/usePagedRows";
import useViewPreset from "../../hooks/useViewPreset";
import { actorLabel } from "../../utils/actorLabel";
import { cakupan } from "../purchasing/daftarBagian";
import DesignFormModal from "./DesignFormModal";
import CategoryManagerModal from "./design/CategoryManagerModal";
import DateQuickNav from "./design/DateQuickNav";
import { DesignCard, FilterField, ShowcaseCard } from "./design/DesignCards";
import DesignDetailPage from "./design/DesignDetailPage";
import {
  activeFilterCount, ARTWORK_OPTS, DESIGN_MODES, designStats, EMPTY_DATE, EMPTY_FILTER, filterDesigns, HOLD_OPTS, ORIGIN_OPTS, OWN_OPTS,
  PERLU_DINILAI, PROD_OPTS, PROOFING_OPTS, REVISION_OPTS, rowsForMode, SCORE_OPTS, statusCounts, statusOptions, SUDAH_ACC,
} from "./design/designFilters";
import { listDesigns, studioCategories } from "./rndApi";
import { errMsg } from "./rndMeta";

const MODE_KEYS = DESIGN_MODES.map((m) => m.key);
const presetStatus = (s) => (s && s !== "acc" ? s : "");

export default function RndDesignsView({ currentUser, selectedEntity, focus, onFocusConsumed, initialMode = "master" }) {
  const preset = useViewPreset("rnd-designs", (p) => applyPreset(p));
  const [modeRaw, setMode] = useState(() => (MODE_KEYS.includes(preset?.mode) ? preset.mode : initialMode));
  // Fase 3 · P8 (D-09, §1.1 butir 6) — mode Galeri = layar lama `cs-design-gallery`: `hidden_views` peran kustom terhadap
  // id lama menyembunyikan mode ini. Di luar AppNavProvider (aplikasi HP/uji) peran kosong → tetap tampil.
  const nav = useAppNav();
  const galleryAllowed = !nav.role || nav.canOpen("cs-design-gallery");
  const mode = modeRaw === "gallery" && !galleryAllowed ? "master" : modeRaw;
  const modeTabs = useMemo(() => DESIGN_MODES.map((m) => (m.key === "gallery" ? { ...m, hidden: !galleryAllowed } : m)),
    [galleryAllowed]);
  const [rows, setRows] = useState([]);
  const [cats, setCats] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [okMsg, setOkMsg] = useState("");
  const [f, setF] = useState(() => ({ ...EMPTY_FILTER, status: presetStatus(preset?.status) }));
  const [date, setDate] = useState(EMPTY_DATE);
  const [showFilters, setShowFilters] = useState(false);
  const hp = useIsMobile();
  const [modal, setModal] = useState(null);
  const [openId, setOpenId] = useState(focus?.designId || null);
  const [catModal, setCatModal] = useState(false);

  function applyPreset(p) {
    if (MODE_KEYS.includes(p?.mode)) setMode(p.mode);
    if (p?.status !== undefined) setF((prev) => ({ ...prev, status: presetStatus(p.status) }));
    if (p?.designId) setOpenId(p.designId);
  }

  // Deep-link (Permintaan Desain → "Buka" / "Buat & buka desain") → langsung halaman detail.
  useEffect(() => {
    if (focus?.designId) { setOpenId(focus.designId); onFocusConsumed?.(); }
  }, [focus?.nonce]); // eslint-disable-line

  // PR-T7 (#5) — master kategori = `rnd.manage` (POST/PATCH /design-studio/categories); Desain Baru = izin tulis master
  // desain server (`_perm_manage`: rnd.manage | hr.manage_attendance | design_request.deliver). Dulu nama peran admin/manajer.
  const canAssess = can(currentUser?.permissions, "rnd", "manage");
  const canCreate = can(currentUser?.permissions, "rnd", "manage") || can(currentUser?.permissions, "hr", "manage_attendance")
    || can(currentUser?.permissions, "design_request", "deliver");
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const gallery = mode === "gallery";
  const switchMode = (m) => {
    setMode(m);
    // Status yang bukan ACC tidak ada di Galeri → kembali ke "Semua".
    if (m === "gallery" && f.status && !statusOptions("gallery").some((o) => o.key === f.status)) set("status", "");
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await listDesigns({ ...cakupan(selectedEntity), ...(f.line ? { line: f.line } : {}) });
      setRows(Array.isArray(res) ? res : res?.items || []);
      setError("");
    } catch (e) { setError(errMsg(e, "Daftar desain belum bisa dimuat.")); } finally { setLoading(false); }
  }, [selectedEntity, f.line]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { studioCategories({ status: "all" }).then(setCats).catch(() => setCats([])); }, [catModal]);

  const modeRows = useMemo(() => rowsForMode(rows, mode), [rows, mode]);
  const designers = useMemo(() => [...new Set(modeRows.map((r) => r.created_by).filter(Boolean))].sort(), [modeRows]);
  const tags = useMemo(() => [...new Set(modeRows.flatMap((r) => r.tags || []))].sort(), [modeRows]);
  const products = useMemo(() => {
    const m = new Map(); modeRows.forEach((r) => (r.recommended_products || []).forEach((p) => m.set(p.id, p))); return [...m.values()];
  }, [modeRows]);
  const catOpts = useMemo(() => [{ value: "", label: "Semua" },
    ...cats.filter((c) => c.design_type === "pattern").map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))], [cats]);
  const dcatOpts = useMemo(() => [{ value: "", label: "Semua" },
    ...cats.filter((c) => c.design_type === "design").map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))], [cats]);

  const filtered = useMemo(() => filterDesigns(modeRows, f, date), [modeRows, f, date]);
  const stats = useMemo(() => designStats(rows), [rows]);
  // Status punya pilihannya sendiri di bilah, jadi tidak dihitung lagi di tombol Saring (kecuali di HP, semuanya di satu tombol).
  const lain = activeFilterCount({ ...f, status: "" }, date, mode);
  const saringan = lain + (hp ? [f.status, f.line].filter(Boolean).length : 0);
  // UAT 24 Okt (audit UI tahap 2) — G5-41: hitungan per chip status = jumlah desain berstatus itu.
  const counts = useMemo(() => statusCounts(modeRows), [modeRows]);
  const resetFilters = () => { setF({ ...EMPTY_FILTER }); setDate(EMPTY_DATE); };
  const { pageRows, pager } = usePagedRows(filtered, { pageSize: 24, testId: "rnd-designs-pager" });

  if (openId) {
    return <DesignDetailPage designId={openId} currentUser={currentUser} onBack={() => setOpenId(null)} onChanged={load} />;
  }

  const statusSaring = (
    <FilterSelect testId="rnd-filter-status" ariaLabel="Status desain" value={f.status} onChange={(v) => set("status", v || "")}
      options={statusOptions(mode).map((o) => ({ ...o, count: counts[o.key] || 0, testId: `rnd-filter-status-${o.key || "all"}` }))} />
  );
  const liniSaring = <LineFilter value={f.line} onChange={(v) => set("line", v)} storageKey="rnd-designs" allowed={currentUser?.allowed_line_codes} testId="rnd-designs-line-filter" />;
  const kartuStatus = (label, value, key, tid) => ({ label, value, testId: tid, active: f.status === key, onClick: () => set("status", f.status === key ? "" : key) });
  const disaring = Boolean(f.q.trim() || f.status || f.line || lain);

  return (
    <div data-testid="rnd-designs-view" data-mode={mode} className="view-container">
      <PageHeader title={<span data-testid="rnd-designs-title">Desain & Pattern</span>}
        help="Kode desain terbentuk sendiri dari inisial desainer, jenis, dan kategorinya. Galeri hanya memuat desain yang sudah ACC; klik gambarnya untuk rincian, kepemilikan, dan klaim." />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="rnd-designs-error" />
      <OkNotice message={okMsg} onDismiss={() => setOkMsg("")} testId="rnd-designs-ok" />
      {!gallery && (
        <MetricRow testId="rnd-designs-stats" items={[
          kartuStatus("Menunggu penilaian", stats.review, PERLU_DINILAI, "rnd-designs-kpi-review"),
          kartuStatus("Perlu revisi", stats.revision, "revision", "rnd-designs-kpi-revision"),
          kartuStatus("Sudah ACC", stats.acc, SUDAH_ACC, "rnd-designs-kpi-acc"),
          { label: "Sedang ditahan", value: stats.hold, testId: "rnd-designs-kpi-hold", active: f.hold === "yes", onClick: () => set("hold", f.hold === "yes" ? "" : "yes") },
        ]} />
      )}
      <PageTabs testId="rnd-designs-tabs" value={mode} onChange={switchMode} tabs={modeTabs} ariaLabel="Tampilan desain" />
      <ListToolbar testId="rnd-designs-toolbar" count={<span data-testid="gallery-count">{filtered.length} desain</span>}
        actions={<>
          {canAssess && <Button testId="rnd-designs-categories" onClick={() => setCatModal(true)}>Kategori</Button>}
          {canCreate && <Button jenis="utama" icon={Plus} testId="design-create-button" onClick={() => setModal({ mode: "create" })}>Buat desain</Button>}
        </>}>
        <SearchInput testId="rnd-designs-search" className="sm:!w-60" placeholder="Cari kode, judul, tag, desainer" value={f.q} onChange={(v) => set("q", v)} />
        {!hp && statusSaring}
        {!hp && liniSaring}
        <Button icon={SlidersHorizontal} testId="rnd-designs-toggle-filters" aria-expanded={showFilters} onClick={() => setShowFilters(true)}>Saring{saringan ? ` (${saringan})` : ""}</Button>
      </ListToolbar>

      {loading ? (
        <EmptyState kind="loading" what="desain" testId="rnd-designs-loading" />
      ) : filtered.length === 0 ? (
        <EmptyState testId={gallery && !disaring ? "gallery-empty" : "rnd-designs-empty"} kind={disaring ? "filtered" : "empty"} what="desain" onReset={resetFilters}
          title={disaring ? undefined : gallery ? "Belum ada desain yang ACC." : "Belum ada desain."}
          text={disaring ? undefined : gallery ? "Desain tampil di sini sesudah disetujui." : "Kodenya terbentuk sendiri saat desain dibuat."}
          actionLabel={canCreate && !gallery ? "Buat desain" : undefined} onAction={canCreate && !gallery ? () => setModal({ mode: "create" }) : undefined} />
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" data-testid={gallery ? "gallery-grid" : "design-grid"}>
          {pageRows.map((d) => (gallery ? <ShowcaseCard key={d.id} g={d} onOpen={() => setOpenId(d.id)} /> : <DesignCard key={d.id} d={d} onOpen={() => setOpenId(d.id)} />))}
        </div>
      )}
      {filtered.length > 24 && <div className="mt-3">{pager}</div>}

      <DetailPopup open={showFilters} onClose={() => setShowFilters(false)} title="Saring desain" testId="rnd-designs-saring" maxWidth="max-w-3xl"
        footer={<>
          {saringan > 0 && <Button testId="rnd-designs-reset-filter" onClick={() => { resetFilters(); setShowFilters(false); }}>Hapus saringan</Button>}
          <Button jenis="utama" testId="rnd-designs-pakai-filter" onClick={() => setShowFilters(false)}>Tampilkan {filtered.length} desain</Button>
        </>}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="rnd-designs-filters">
          {hp && <FilterField label="Status">{statusSaring}</FilterField>}
          {hp && <FilterField label="Lini">{liniSaring}</FilterField>}
          {gallery && <FilterField label="Kepemilikan"><KNSelect data-testid="rnd-filter-ownership" className="field" value={f.own} options={OWN_OPTS} onValueChange={(v) => set("own", v)} /></FilterField>}
          {gallery && <FilterField label="Produksi"><KNSelect data-testid="rnd-filter-produced" className="field" value={f.produced} options={PROD_OPTS} onValueChange={(v) => set("produced", v)} /></FilterField>}
          <FilterField label="Ditahan"><KNSelect data-testid="rnd-filter-hold" className="field" value={f.hold} options={HOLD_OPTS} onValueChange={(v) => set("hold", v)} /></FilterField>
          <FilterField label="Proofing"><KNSelect data-testid="rnd-filter-proofing" className="field" value={f.proofing} options={PROOFING_OPTS} onValueChange={(v) => set("proofing", v)} /></FilterField>
          <FilterField label="Asal desain"><KNSelect data-testid="rnd-filter-origin" className="field" value={f.origin} options={ORIGIN_OPTS} onValueChange={(v) => set("origin", v)} /></FilterField>
          <FilterField label="Kategori motif"><KNSelect data-testid="rnd-filter-category" className="field" value={f.cat} options={catOpts} onValueChange={(v) => set("cat", v)} searchable /></FilterField>
          <FilterField label="Kategori desain"><KNSelect data-testid="rnd-filter-dcategory" className="field" value={f.dcat} options={dcatOpts} onValueChange={(v) => set("dcat", v)} /></FilterField>
          <FilterField label="Desainer"><KNSelect data-testid="rnd-filter-designer" className="field" value={f.designer} options={[{ value: "", label: "Semua" }, ...designers.map((n) => ({ value: n, label: actorLabel(n) }))]} onValueChange={(v) => set("designer", v)} searchable /></FilterField>
          <FilterField label="Tag"><KNSelect data-testid="rnd-filter-tag" className="field" value={f.tag} options={[{ value: "", label: "Semua" }, ...tags.map((t) => ({ value: t, label: t }))]} onValueChange={(v) => set("tag", v)} searchable /></FilterField>
          <FilterField label="Untuk barang"><KNSelect data-testid="rnd-filter-product" className="field" value={f.product} options={[{ value: "", label: "Semua" }, ...products.map((p) => ({ value: p.id, label: `${p.name} (${p.sku})` }))]} onValueChange={(v) => set("product", v)} searchable /></FilterField>
          <FilterField label="Ronde revisi"><KNSelect data-testid="rnd-filter-revision" className="field" value={f.revision} options={REVISION_OPTS} onValueChange={(v) => set("revision", v)} /></FilterField>
          <FilterField label="Nilai ACC"><KNSelect data-testid="rnd-filter-score" className="field" value={f.score} options={SCORE_OPTS} onValueChange={(v) => set("score", v)} /></FilterField>
          <FilterField label="Berkas desain"><KNSelect data-testid="rnd-filter-artwork" className="field" value={f.artwork} options={ARTWORK_OPTS} onValueChange={(v) => set("artwork", v)} /></FilterField>
        </div>
        <div className="mt-4"><p className="field-label">Tanggal</p><DateQuickNav value={date} onChange={setDate} testId="design-date-nav" /></div>
      </DetailPopup>

      {modal && (
        <DesignFormModal mode={modal.mode} design={modal.design} canManageMaster={canAssess} onClose={() => setModal(null)}
          onSaved={(res) => { setModal(null); setOkMsg(`Desain ${res?.code || ""} tersimpan.`); load(); if (res?.id) setOpenId(res.id); }} />
      )}
      {catModal && <CategoryManagerModal onClose={() => setCatModal(false)} />}
    </div>
  );
}
