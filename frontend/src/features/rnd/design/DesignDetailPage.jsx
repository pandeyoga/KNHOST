/**
 * DesignDetailPage — halaman satu desain: stepper siklus hidup, kotak progres ronde (Pengajuan awal → Revisi N → ACC → Final),
 * aksi sesuai peran, tab Ringkasan · Ronde & Nilai · Final (warna + mockup) · Timeline · Umpan Balik · Referensi.
 *
 * Fase 3 · P6 (D-09) — isi unik galeri showcase lama (`DesignShowcaseModal`): kepemilikan white/customer label,
 * klaim pelanggan, data pemakaian & tautan desain → induk kini tab **Kepemilikan & Pemakaian** di sini (desain ACC),
 * sehingga mode Galeri dan Master membuka rincian yang sama.
 */
import DesignImage from "./DesignImage";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Pencil, RefreshCw } from "lucide-react";
import PageTabs from "../../../components/PageTabs";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import { getDesign, patchDesign, studioMeta } from "../rndApi";
import { DESIGN_LIFECYCLE_STEPS, DESIGN_STATUS_META, errMsg, fmtScore } from "../rndMeta";
import DesignFormModal from "../DesignFormModal";
import LifecycleActions from "./LifecycleActions";
import RoundsTimeline from "./RoundsTimeline";
import HistoryPanel from "./HistoryPanel";
import ProofingPanel from "./ProofingPanel";
import FeedbackThread from "./FeedbackThread";
import FilesPanel from "./FilesPanel";
import FinalPanel from "./FinalPanel";
import ProductPicker from "./ProductPicker";
import RoundsProgress, { RoundBadge } from "./RoundsProgress";
import { ScoreBadge } from "./ScoreInput";
import { HoldBadge, OriginBadge, ProofingBadge } from "./DesignBadges";
import { can } from "../../../config/roles";
import DesignOwnershipPanel from "../../hr/DesignOwnershipPanel";
import { ACC_STATUSES } from "./designFilters";

const TABS = [
  ["summary", "Ringkasan"], ["final", "Final: Mockup & File Asli"],
  ["proofing", "Proofing R&D"], ["ownership", "Kepemilikan & Pemakaian"], ["history", "Riwayat"], ["feedback", "Umpan Balik"], ["refs", "Referensi"],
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
  const stepIdx = d.status === "revision" ? 1 : DESIGN_LIFECYCLE_STEPS.findIndex((s) => s.key === d.status);
  const minAcc = meta?.code?.acc_min_score ?? 1.5;
  const cover = (d.files || []).find((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === d.version)
    || (d.files || []).find((f) => (f.kind || "artwork") === "artwork");
  const uploadOpen = canEdit && ["draft", "revision"].includes(d.status);
  const canEditHead = canEdit && !["archived", "retired", "active"].includes(d.status);
  const patternName = d.category_name || d.category_code;
  const designCatName = d.design_category_name || d.design_category_code;
  const metaParts = [
    patternName && ["pattern", <>Pattern <b>{patternName}</b></>],
    designCatName && ["design", <>Design <b>{designCatName}</b></>],
    d.created_by && ["by", <>desainer <b>{d.created_by}</b></>],
    d.final_score !== null && d.final_score !== undefined && ["score", <>nilai ACC final <b>{fmtScore(d.final_score)}</b> ({d.rounds?.find((r) => r.version === d.approved_version)?.label || `v${d.approved_version}`})</>],
  ].filter(Boolean);

  return (
    <div data-testid="design-detail-page" className="space-y-3">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="design-detail-error" />
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="design-detail-ok" />

      <div className="section-card">
        <div className="section-body">
          {/* UAT 24 Okt (audit UI tahap 2) — G5-07: kepala bertata letak HP. Dulu 3 kolom dalam satu baris flex-wrap
              → di 390 px kode "DSN-GEN-001" pecah per huruf & tertutup tombol ⟳/Ubah, metadata satu kata per baris.
              Sekarang < 640 px: tombol kembali + aksi kecil di baris atas, info selebar layar, aksi siklus di bawah. */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
            <div className="flex items-center justify-between gap-2 sm:contents">
              <button className="secondary-button !py-1.5 sm:order-1" onClick={onBack} data-testid="design-detail-back"><ArrowLeft size={13} /> Daftar</button>
              <div className="flex gap-1.5 sm:hidden">
                <button className="secondary-button !py-1.5" onClick={load} title="Muat ulang" aria-label="Muat ulang" data-testid="design-detail-refresh-m"><RefreshCw size={13} /></button>
                {canEditHead && (
                  <button className="secondary-button !py-1.5 text-fs-12" onClick={() => setEdit(true)} data-testid="design-detail-edit-m"><Pencil size={13} /> Ubah</button>
                )}
              </div>
            </div>
            <div className="flex min-w-0 flex-1 items-start gap-3 sm:order-2">
              <div className="h-16 w-16 shrink-0 overflow-hidden rounded-lg border border-kn-divider bg-kn-neutral-soft sm:h-20 sm:w-20">
                {cover ? <DesignImage src={`${API}/api/design-gallery/${d.id}/files/${cover.id}`} alt={d.title} className="h-full w-full object-cover" />
                  : <span className="flex h-full items-center justify-center text-fs-12 text-kn-text-2">tanpa berkas</span>}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="whitespace-nowrap font-mono text-fs-16 font-bold" data-testid="design-detail-code">{d.code}</h2>
                  {/* G5-68: satu lencana status di kepala; ronde hanya bila sudah ada revisi (progres ronde ada di bawah),
                      nilai tanpa label "ACC" kedua. */}
                  {(d.revision_count || 0) > 0 && <RoundBadge design={d} testId="design-detail-round" />}
                  <span className={`status-pill ${st.cls}`} data-testid="design-detail-status">{st.label}</span>
                  <HoldBadge design={d} size="lg" testId="design-detail-hold" />
                  <OriginBadge design={d} size="lg" testId="design-detail-origin" />
                  <ProofingBadge design={d} size="lg" testId="design-detail-proofing" />
                  {d.final_score !== null && d.final_score !== undefined && <ScoreBadge value={d.final_score} testId="design-detail-score" />}
                </div>
                <p className="text-fs-13 font-semibold" data-testid="design-detail-title">{d.title}</p>
                {(d.special_order_number || d.parent_design_id) && (
                  <p className="mt-0.5 text-fs-12 text-kn-text-2" data-testid="design-detail-origin-ref">
                    {d.special_order_number && <>Pesanan khusus <b>{d.special_order_number}</b></>}
                    {d.special_order_number && d.parent_design_id && " · "}
                    {d.parent_design_id && <>induk desain <b>{d.parent_design_code || d.parent_design_id}</b></>}
                  </p>
                )}
                {d.request_number && (
                  <p className="mt-0.5 inline-flex items-center gap-1 rounded-full bg-kn-action-soft px-2 py-0.5 text-fs-12 font-semibold text-kn-action" data-testid="design-detail-request">
                    Dari permintaan {d.request_number} — status permintaan mengikuti desain ini
                  </p>
                )}
                {/* G5-68: bagian kosong disembunyikan (dulu "Pattern — · Design — · desainer …"). */}
                {metaParts.length > 0 && (
                  <p className="text-fs-12 text-kn-text-2" data-testid="design-detail-meta">
                    {metaParts.map(([k, node], i) => <span key={k}>{i > 0 && " · "}{node}</span>)}
                  </p>
                )}
              </div>
            </div>
            <div className="flex flex-col gap-2 sm:order-3 sm:items-end">
              <div className="hidden gap-1.5 sm:flex">
                <button className="secondary-button !py-1.5" onClick={load} title="Muat ulang" aria-label="Muat ulang" data-testid="design-detail-refresh"><RefreshCw size={13} /></button>
                {canEditHead && (
                  <button className="secondary-button !py-1.5 text-fs-12" onClick={() => setEdit(true)} data-testid="design-detail-edit"><Pencil size={13} /> Ubah</button>
                )}
              </div>
              <LifecycleActions design={d} canAssess={canAssess} canEdit={canEdit} canHold={canHold} canRelease={canRelease} minAcc={minAcc} onDone={done} onError={fail} />
            </div>
          </div>

          {d.on_hold && (
            <div className="mt-3 rounded-lg border border-kn-warning-text bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="design-detail-hold-banner">
              <b>DITAHAN</b> sejak {d.hold?.at ? new Date(d.hold.at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" }) : "—"} oleh <b>{d.hold?.by}</b> — “{d.hold?.reason}”.
              Desain ini <b>tidak bisa masuk proofing R&amp;D</b> dan tidak bisa diaktifkan sampai penahanan dilepas.
            </div>
          )}

          <ol className="mt-3 flex items-center gap-1 overflow-x-auto" data-testid="design-lifecycle-stepper">
            {DESIGN_LIFECYCLE_STEPS.map((s, i) => {
              const state = d.status === "revision" && i === 1 ? "warn" : i < stepIdx ? "done" : i === stepIdx ? "cur" : "todo";
              const cls = { done: "bg-kn-success-solid text-white", cur: "bg-kn-action text-white", warn: "bg-kn-danger text-white", todo: "bg-kn-neutral-soft text-kn-text-2" }[state];
              return (
                <li key={s.key} className="flex items-center gap-1" data-testid={`design-step-${s.key}`}>
                  <span className={`whitespace-nowrap rounded-full px-2.5 py-1 text-fs-12 font-semibold ${cls}`}>
                    {i + 1}. {state === "warn" ? "Perlu Revisi" : s.label}
                  </span>
                  {i < DESIGN_LIFECYCLE_STEPS.length - 1 && <span className="h-px w-4 bg-kn-divider" />}
                </li>
              );
            })}
            {["archived", "retired"].includes(d.status) && <li className="rounded-full bg-kn-text-2 px-2.5 py-1 text-fs-12 font-semibold text-white">Diarsipkan</li>}
          </ol>

          <div className="mt-3">
            <p className="mb-1 text-fs-12 font-bold text-kn-text-2">Progres ronde · {d.revision_count || 0}× revisi</p>
            <RoundsProgress design={d} />
          </div>
          {d.status === "revision" && d.reject_reason && (
            <div className="mt-2 rounded-lg bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text" data-testid="design-detail-revision-note">
              <b>Catatan revisi penilai:</b> {d.reject_reason} — unggah hasil revisi di bawah, lalu <b>Ajukan</b>.
            </div>
          )}
        </div>
      </div>

      <div className="section-card section-pad">
        {/* G5-07 / Fase 4 · R4 — tab = PageTabs baku (dulu tombol garis-bawah ungu buatan sendiri): satu baris bergulir
            di HP, tab aktif digulir ke pandangan; testid `design-tab-*` tetap. */}
        <PageTabs testId="design-detail-tabs" value={tab} onChange={setTab} ariaLabel="Rincian desain" className="!mb-0 px-3 pt-1"
          tabs={TABS.filter(([k]) => k !== "ownership" || ACC_STATUSES.includes(d.status)).map(([k, l]) => ({
            key: k, testId: `design-tab-${k}`,
            label: k === "final" && d.status === "approved"
              ? <>{l} <span className="ml-1 rounded-full bg-kn-danger px-1.5 text-fs-12 text-white">wajib</span></> : l,
            count: k === "feedback" ? d.feedback_count : k === "proofing" ? (d.proofing?.samples?.length || 0)
              : k === "history" ? (d.timeline || []).length : undefined,
          }))} />
        <div className="section-body">
          {tab === "summary" && <Summary d={d} canEdit={uploadOpen} canAssess={canAssess} canPaper={canPaper} onDone={done} onError={fail} />}
          {tab === "final" && <FinalPanel design={d} canEdit={canEdit} onDone={done} onError={fail} />}
          {tab === "proofing" && <ProofingPanel design={d} />}
          {tab === "ownership" && (
            <div data-testid="design-ownership-tab">
              <DesignOwnershipPanel d={d} currentUser={currentUser} onChanged={() => done("")} />
            </div>
          )}
          {tab === "history" && <HistoryPanel design={d} />}
          {tab === "feedback" && <FeedbackThread design={d} currentUser={currentUser} canWrite={canEdit} onDone={done} onError={fail} />}
          {tab === "refs" && <FilesPanel design={d} kind="reference" canEdit={canEdit} onDone={done} onError={fail} />}
        </div>
      </div>

      {edit && (
        <DesignFormModal mode="edit" design={d} canManageMaster={canManageMaster} onClose={() => setEdit(false)}
          onSaved={() => { setEdit(false); done("Desain diperbarui."); }} />
      )}
    </div>
  );
}

function Summary({ d, canEdit, canAssess, canPaper, onDone, onError }) {
  const [editProd, setEditProd] = useState(false);
  const [prods, setProds] = useState(d.recommended_products || []);
  const saveProds = async () => {
    try { await patchDesign(d.id, { recommended_product_ids: prods.map((p) => p.id) }); setEditProd(false); onDone?.("Peruntukan produk disimpan."); }
    catch (e) { onError?.(errMsg(e, "Gagal menyimpan peruntukan produk.")); }
  };
  const accDone = ["approved", "final_submitted", "active"].includes(d.status);
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <div className="space-y-3 lg:col-span-2">
        <div>
          <p className="mb-2 text-fs-12 font-bold text-kn-text-2">Perjalanan ronde · {d.revision_count || 0}× revisi · nilai diberikan sekali saat ACC</p>
          <RoundsTimeline design={d} canEdit={canEdit} canPaper={canPaper} onDone={onDone} onError={onError} />
        </div>
        <div>
          <p className="mb-1 text-fs-12 font-bold text-kn-text-2">Cerita / catatan</p>
          <p className="whitespace-pre-wrap text-fs-12 text-kn-neutral" data-testid="design-detail-story">{d.story || "—"}</p>
        </div>
      </div>
      <div className="space-y-3 text-fs-12">
        <Info label="Peruntukan produk (ditetapkan penilai saat ACC)">
          {editProd ? (
            <div className="space-y-1.5">
              <ProductPicker value={prods} onChange={setProds} testId="design-detail-products-picker" />
              <div className="flex gap-1.5">
                <button className="primary-button !py-1 text-fs-12" onClick={saveProds} data-testid="design-detail-products-save">Simpan</button>
                <button className="secondary-button !py-1 text-fs-12" onClick={() => setEditProd(false)}>Batal</button>
              </div>
            </div>
          ) : (
            <>
              {(d.recommended_products || []).length ? (
                <div className="flex flex-wrap gap-1" data-testid="design-detail-products">
                  {d.recommended_products.map((p) => <span key={p.id} className="rounded-full bg-kn-action-soft px-2 py-0.5 text-fs-12 text-kn-action"><b>{p.sku}</b> {p.name}</span>)}
                </div>
              ) : <span className="text-kn-text-2" data-testid="design-detail-products-empty">{accDone ? "belum ditetapkan" : "ditentukan penilai saat ACC"}</span>}
              {canAssess && accDone && (
                <button className="mt-1 block text-fs-12 text-kn-action underline" onClick={() => { setProds(d.recommended_products || []); setEditProd(true); }}
                  data-testid="design-detail-products-edit">atur peruntukan</button>
              )}
            </>
          )}
        </Info>
        <Info label="Berkas final">
          Mockup {d.final?.mockup_files ?? 0}/1 · File desain asli {d.final?.source_files ?? 0}/1
        </Info>
        {/* G5-68: bagian kosong disembunyikan (dulu "Repeat — · 0 screen"). */}
        {(d.repeat_cm || Number(d.screen_count) > 0) && (
          <Info label="Spesifikasi cetak">
            {[d.repeat_cm && `repeat ${d.repeat_cm} cm`, Number(d.screen_count) > 0 && `${d.screen_count} screen`].filter(Boolean).join(" · ")}
          </Info>
        )}
        <Info label="Tag">
          <div className="flex flex-wrap gap-1" data-testid="design-detail-tags">
            {(d.tags || []).map((t) => <span key={t} className="rounded-full bg-kn-action-soft px-2 py-0.5 text-fs-12 text-kn-action">{t}</span>)}
            {!(d.tags || []).length && <span className="text-kn-text-2">—</span>}
          </div>
        </Info>
        <Info label="Lini">{d.line_code || "semua lini"}</Info>
      </div>
    </div>
  );
}

function Info({ label, children }) {
  return (
    <div>
      <p className="mb-1 text-fs-12 font-bold text-kn-text-2">{label}</p>
      <div>{children}</div>
    </div>
  );
}
