/**
 * DesignDetailPage — halaman satu desain: kepala (kode, status, tahap, tindakan), lalu tab Ringkasan (ronde + keterangan) ·
 * Berkas final · Proofing · Kepemilikan · Riwayat · Percakapan · Referensi.
 *
 * Fase 3 · P6 (D-09) — kepemilikan white/customer label, klaim pelanggan, pemakaian & tautan desain → induk ada di tab
 * Kepemilikan (desain ACC), sehingga mode Galeri dan daftar membuka rincian yang sama.
 */
import DesignImage from "./DesignImage";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import Button from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import PageTabs from "../../../components/PageTabs";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import { getDesign, patchDesign, studioMeta } from "../rndApi";
import { formatDateTime } from "../../../utils/formatters";
import { Bagian, DaftarNilai, Tahapan } from "../../purchasing/daftarBagian";
import { DESIGN_LIFECYCLE_STEPS, DESIGN_STATUS_META, errMsg, fmtScore, nadaPil, PROOFING_STATE_META } from "../rndMeta";
import DesignFormModal from "../DesignFormModal";
import LifecycleActions from "./LifecycleActions";
import RoundsTimeline from "./RoundsTimeline";
import HistoryPanel from "./HistoryPanel";
import ProofingPanel from "./ProofingPanel";
import FeedbackThread from "./FeedbackThread";
import FilesPanel from "./FilesPanel";
import FinalPanel from "./FinalPanel";
import ProductPicker from "./ProductPicker";
import { can } from "../../../config/roles";
import DesignOwnershipPanel from "../../hr/DesignOwnershipPanel";
import { ACC_STATUSES } from "./designFilters";

const TABS = [
  ["summary", "Ringkasan"], ["final", "Berkas final"], ["proofing", "Proofing"], ["ownership", "Kepemilikan dan pemakaian"],
  ["refs", "Referensi"], ["feedback", "Percakapan"], ["history", "Riwayat"],
];
const API = process.env.REACT_APP_BACKEND_URL;

export default function DesignDetailPage({ designId, currentUser, onBack, onChanged }) {
  const [d, setD] = useState(null);
  const [meta, setMeta] = useState(null);
  const [tab, setTab] = useState("summary");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [edit, setEdit] = useState(false);

  // PR-T7 (#5) — penilai = `rnd.assess` (gerbang `_perm_assess` di design_studio.py); ubah = `_perm_manage` server
  // (rnd.manage | hr.manage_attendance | design_request.deliver); master kategori = `rnd.manage`.
  const canAssess = can(currentUser?.permissions, "rnd", "assess");
  const canManageMaster = can(currentUser?.permissions, "rnd", "manage");
  const canEdit = canManageMaster || can(currentUser?.permissions, "hr", "manage_attendance") || can(currentUser?.permissions, "design_request", "deliver");
  const canHold = can(currentUser?.permissions, "rnd", "hold") || meta?.hold?.can_hold === true;
  const canRelease = can(currentUser?.permissions, "design_request", "release_hold") || meta?.hold?.can_release === true;
  const canPaper = canEdit && (can(currentUser?.permissions, "design_request", "paper_check") || meta?.can_paper_check === true);

  const load = useCallback(async () => {
    try { setD(await getDesign(designId)); setError(""); }
    catch (e) { setError(errMsg(e, "Gagal memuat desain.")); }
  }, [designId]);
  useEffect(() => { load(); studioMeta().then(setMeta).catch(() => {}); }, [load]);

  const done = (msg) => { setOk(msg || ""); setError(""); load(); onChanged?.(); };
  const fail = (msg) => { setError(msg); setOk(""); };

  if (!d) {
    return (
      <div data-testid="design-detail-loading">
        <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="design-detail-error" />
        <div className="h-40 animate-pulse rounded-lg bg-kn-neutral-soft" />
      </div>
    );
  }
  const st = DESIGN_STATUS_META[d.status] || DESIGN_STATUS_META.draft;
  const stepIdx = d.status === "revision" ? 1 : ["archived", "retired"].includes(d.status) ? DESIGN_LIFECYCLE_STEPS.length : DESIGN_LIFECYCLE_STEPS.findIndex((x) => x.key === d.status);
  const minAcc = meta?.code?.acc_min_score ?? 1.5;
  const cover = (d.files || []).find((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === d.version)
    || (d.files || []).find((f) => (f.kind || "artwork") === "artwork");
  const uploadOpen = canEdit && ["draft", "revision"].includes(d.status);
  const canEditHead = canEdit && !["archived", "retired", "active"].includes(d.status);
  const arsip = ["archived", "retired"].includes(d.status);
  const langkah = [...DESIGN_LIFECYCLE_STEPS.map((x, i) => (d.status === "revision" && i === 1 ? { ...x, label: "Perlu revisi" } : x)), ...(arsip ? [{ key: "archived", label: "Diarsipkan" }] : [])];
  const kapan = (iso) => (iso ? formatDateTime(iso) : "—");
  return (
    <div data-testid="design-detail-page" className="grid gap-4">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="design-detail-error" />
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="design-detail-ok" />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button icon={ArrowLeft} jenis="teks" testId="design-detail-back" onClick={onBack}>Semua desain</Button>
        <span className="flex flex-wrap items-center gap-2">
          {canEditHead && <Button testId="design-detail-edit" onClick={() => setEdit(true)}>Ubah</Button>}
          <LifecycleActions design={d} canAssess={canAssess} canEdit={canEdit} canHold={canHold} canRelease={canRelease} minAcc={minAcc} onDone={done} onError={fail} />
        </span>
      </div>

      <div className="flex items-start gap-4">
        <div className="h-20 w-20 shrink-0 overflow-hidden rounded-md border border-kn-divider bg-kn-neutral-soft">
          {cover ? <DesignImage src={`${API}/api/design-gallery/${d.id}/files/${cover.id}`} alt={d.title} className="h-full w-full object-cover" />
            : <span className="flex h-full items-center justify-center px-1 text-center text-fs-12 text-kn-text-2">Belum ada berkas</span>}
        </div>
        <div className="grid min-w-0 flex-1 gap-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 className="text-fs-16 font-semibold" data-testid="design-detail-code">{d.code}</h2>
            <StatusBadge tone={nadaPil(st.cls)} label={st.label} testId="design-detail-status" />
            {d.on_hold && <StatusBadge tone="warning" label="Ditahan" testId="design-detail-hold" />}
          </div>
          <p className="text-fs-14" data-testid="design-detail-title">{d.title}</p>
          <p className="text-fs-14 text-kn-text-2" data-testid="design-detail-origin-ref">
            {[d.origin_label || "Desain internal", d.special_order_number && `pesanan khusus ${d.special_order_number}`, d.request_number && `permintaan ${d.request_number}`,
              d.parent_design_id && `turunan ${d.parent_design_code || d.parent_design_id}`].filter(Boolean).join(", ")}
          </p>
          <Tahapan testId="design-lifecycle-stepper" awalan="design-step" langkah={langkah} kini={stepIdx} />
        </div>
      </div>

      {d.on_hold && <p className="notice-bar warning" data-testid="design-detail-hold-banner"><span>Ditahan {d.hold?.by} sejak {kapan(d.hold?.at)}: {d.hold?.reason}. Selama ditahan, desain tidak bisa masuk proofing dan tidak bisa diaktifkan.</span></p>}
      {d.status === "revision" && d.reject_reason && <p className="notice-bar warning" data-testid="design-detail-revision-note"><span>Diminta revisi: {d.reject_reason}. Unggah hasil revisinya, lalu tekan Ajukan.</span></p>}

      {/* G5-07 / Fase 4 · R4 — tab = PageTabs baku; testid `design-tab-*` tetap. */}
      <PageTabs testId="design-detail-tabs" value={tab} onChange={setTab} ariaLabel="Rincian desain" className="!mb-0"
        tabs={TABS.filter(([k]) => k !== "ownership" || ACC_STATUSES.includes(d.status)).map(([k, l]) => ({
          key: k, testId: `design-tab-${k}`, label: l,
          count: { feedback: d.feedback_count, proofing: d.proofing?.samples?.length, refs: (d.files || []).filter((f) => f.kind === "reference").length }[k] || undefined,
        }))} />
      <div>
        {tab === "summary" && <Summary d={d} canEdit={uploadOpen} canAssess={canAssess} canPaper={canPaper} onDone={done} onError={fail} />}
        {tab === "final" && <FinalPanel design={d} canEdit={canEdit} onDone={done} onError={fail} />}
        {tab === "proofing" && <ProofingPanel design={d} />}
        {tab === "ownership" && <div data-testid="design-ownership-tab"><DesignOwnershipPanel d={d} currentUser={currentUser} onChanged={() => done("")} /></div>}
        {tab === "history" && <HistoryPanel design={d} />}
        {tab === "feedback" && <FeedbackThread design={d} currentUser={currentUser} canWrite={canEdit} onDone={done} onError={fail} />}
        {tab === "refs" && <FilesPanel design={d} kind="reference" canEdit={canEdit} onDone={done} onError={fail} />}
      </div>

      {edit && (
        <DesignFormModal mode="edit" design={d} canManageMaster={canManageMaster} onClose={() => setEdit(false)}
          onSaved={() => { setEdit(false); done("Desain diperbarui."); }} />
      )}
    </div>
  );
}

/** Tab Ringkasan: ronde di kiri, keterangan tetap di kanan. */
function Summary({ d, canEdit, canAssess, canPaper, onDone, onError }) {
  const [editProd, setEditProd] = useState(false);
  const [prods, setProds] = useState(d.recommended_products || []);
  const [sibuk, setSibuk] = useState(false);
  const saveProds = async () => {
    setSibuk(true);
    try { await patchDesign(d.id, { recommended_product_ids: prods.map((p) => p.id) }); setEditProd(false); onDone?.("Peruntukan barang disimpan."); }
    catch (e) { onError?.(errMsg(e, "Peruntukan barang belum tersimpan.")); }
    setSibuk(false);
  };
  const accDone = ["approved", "final_submitted", "active"].includes(d.status);
  const barang = d.recommended_products || [];
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Bagian judul="Ronde">
        <RoundsTimeline design={d} canEdit={canEdit} canPaper={canPaper} onDone={onDone} onError={onError} />
      </Bagian>
      <div className="grid content-start gap-5">
        <Bagian judul="Keterangan" testId="design-detail-meta">
          <DaftarNilai kolom={1} isi={[
            ["Desainer", d.created_by || "—"],
            ["Kategori motif", d.category_name || d.category_code || "—"],
            ["Kategori desain", d.design_category_name || d.design_category_code || "—"],
            ["Lini", d.line_code || "Semua lini"],
            ["Tag", (d.tags || []).join(", ") || "—", "design-detail-tags"],
            accDone && ["Nilai akhir", d.final_score !== null && d.final_score !== undefined ? `${fmtScore(d.final_score)} dari 2` : "—", "design-detail-score"],
            ["Revisi", d.revision_count ? `${d.revision_count} kali` : "Belum pernah", "design-detail-round"],
            ["Proofing", (PROOFING_STATE_META[d.proofing?.state] || PROOFING_STATE_META.none).label, "design-detail-proofing"],
            d.repeat_cm && ["Repeat", `${d.repeat_cm} cm`],
            Number(d.screen_count) > 0 && ["Screen", d.screen_count],
          ].filter(Boolean)} />
          {d.story && <p className="mt-2 whitespace-pre-wrap text-fs-14" data-testid="design-detail-story">{d.story}</p>}
        </Bagian>
        <Bagian judul="Peruntukan barang" kanan={canAssess && accDone && !editProd && (
          <Button kecil testId="design-detail-products-edit" onClick={() => { setProds(barang); setEditProd(true); }}>{barang.length ? "Ubah" : "Pilih barang"}</Button>)}>
          {editProd ? (
            <div className="grid gap-2">
              <ProductPicker value={prods} onChange={setProds} testId="design-detail-products-picker" />
              <div className="flex gap-2">
                <Button jenis="utama" sibuk={sibuk} testId="design-detail-products-save" onClick={saveProds}>Simpan</Button>
                <Button onClick={() => setEditProd(false)}>Batal</Button>
              </div>
            </div>
          ) : barang.length ? (
            <ul className="divide-y divide-kn-row text-fs-14" data-testid="design-detail-products">
              {barang.map((p) => <li key={p.id} className="py-1.5"><b>{p.sku}</b> {p.name}</li>)}
            </ul>
          ) : <p className="text-fs-14 text-kn-text-2" data-testid="design-detail-products-empty">{accDone ? "Belum dipilih." : "Dipilih penilai saat menyetujui."}</p>}
        </Bagian>
      </div>
    </div>
  );
}
