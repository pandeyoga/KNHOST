/**
 * SampleDetailPanel — rincian **Permintaan Sample** bergaya studio (cermin panel Permintaan
 * Desain): kepala + stepper, kiri = brief · tab per jenis (Labdip / Handfeel / Proofing) ·
 * keputusan · bahan · riwayat; kanan = fakta + tindakan.
 *
 * Mekanisme server tidak berubah: kirim ke supplier → round ber-bukti → nilai → pilih
 * pemenang → sample jadi → kirim. Dirender di dalam `DetailModal framed` oleh pemanggil.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Ban, CalendarClock, CheckCircle2, GitBranch, History, PackageMinus, Send, Trophy } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import { OrderBriefPhotos, WantedColors, sampleColors } from "../../components/OrderBrief";   // G1-A
import PerkiraanSelesai from "../../components/PerkiraanSelesai";   // G6-A
import { RevisionBadge, sampleRevisionCount } from "../../components/RevisionProgress";
import { formatDateId } from "../../components/KNDatePicker";
import { formatCurrency, formatQty, wibDate, formatDateTime } from "../../utils/formatters";
import { askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import { openTrace } from "../documents/trace/traceDeepLink";
import DecideModal from "./DecideModal";
import PicDecisionModal from "./PicDecisionModal";
import RevalDecideModal from "./RevalDecideModal";
import RevalidationBox from "./RevalidationBox";
import SupplierEligibilityPanel from "./SupplierEligibilityPanel";
import IssueMaterialModal from "./IssueMaterialModal";
import LabdipHistoryModal from "./LabdipHistoryModal";
import RoundActionModal from "./RoundActionModal";
import SampleFinishModal from "./SampleFinishModal";
import SampleMasterDataPanel from "./SampleMasterDataPanel";
import SampleSpecPanel from "./SampleSpecPanel";
import SampleSendModal from "./SampleSendModal";
import SampleTypeTabs from "./SampleTypeTabs";
import SampleWorkOrderBox from "./SampleWorkOrderBox";
import axios, { API } from "../../services/apiClient";
import { TypeBadge } from "./SampleBoardCard";
import {
  assessRound, cancelSample, decideSample, deliverSample, finishSample, getSample,
  issueMaterial, openRound, patchSample, picDecision, rndMeta, sendSample, submitRound, uploadRoundProof,
} from "./rndApi";
import { errMsg, SAMPLE_STEPS, sampleStatusMeta } from "./rndMeta";
import { deliverLabel, sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import { can, roleLabel } from "../../config/roles";

function Row({ label, children, testId }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-kn-neutral-soft py-1.5 last:border-0">
      <span className="text-fs-12 text-kn-text-2">{label}</span>
      <span data-testid={testId} className="text-right text-fs-12 font-semibold text-kn-text">{children}</span>
    </div>
  );
}

function Stepper({ status }) {
  const cur = SAMPLE_STEPS.findIndex((s) => s.key === status);
  return (
    <ol className="flex flex-wrap items-center gap-1" data-testid="sample-stepper">
      {SAMPLE_STEPS.map((s, i) => {
        const state = status === "cancelled" ? "todo" : i < cur ? "done" : i === cur ? "cur" : "todo";
        const cls = { done: "bg-[#1A7A3A] text-white", cur: "bg-kn-action text-white", todo: "bg-kn-neutral-soft text-[#8E8E93]" }[state];
        return (
          <li key={s.key} className="flex items-center gap-1" data-testid={`sample-step-${s.key}`}>
            <span className={`whitespace-nowrap rounded-full px-2.5 py-1 text-fs-12 font-semibold ${cls}`}>{i + 1}. {s.label}</span>
            {i < SAMPLE_STEPS.length - 1 && <span className="h-px w-3 bg-[#D9D9DE]" />}
          </li>
        );
      })}
      {status === "cancelled" && <li className="rounded-full bg-kn-text-2 px-2.5 py-1 text-fs-12 font-semibold text-white">Dibatalkan</li>}
    </ol>
  );
}

/**
 * PR-T7 (#1, #2) — tombol rincian sample dari IZIN (pasangan = `require_permission` di `backend/routers/rnd.py`) dan
 * dari BENDERA server untuk wewenang kebijakan peran (`caps`, dihitung pemeriksa yang sama dengan server):
 *   Kirim/ronde/selesai/kirim hasil `rnd.submit` · Nilai `rnd.assess` atau `rnd.assess_<jenis>` untuk SEMUA jenis
 *   sample (`_require_typed`) · Pilih pemenang `rnd.decide` (uji ulang: `rnd.decide` atau `rnd.decide_<jenis>`) +
 *   `caps.pick_winner` · PIC uji ulang `rnd.pic_decide` · paksa lulus `rnd.override_fail` (server `pic-decision`) ·
 *   Batalkan `rnd.manage` · Ubah sample/spesifikasi `rnd.create` · ACC spesifikasi `rnd.assess` + `caps.approve_spec` ·
 *   Rilis produk `rnd.decide` + `caps.approve_spec`.
 */
export function sampleButtonPerms(perms, sample, codes = []) {
  const P = (action) => can(perms, "rnd", action);
  const typed = (action) => P(action) || (codes.length > 0 && codes.every((t) => P(`${action}_${t}`)));
  const isReval = sample?.purpose === "revalidation" && !!sample?.revalidation;
  const caps = sample?.caps || {};
  return {
    canSubmit: P("submit"),
    canAssess: typed("assess"),
    canDecide: isReval ? typed("decide") : P("decide"),
    canPic: P("pic_decide"),
    canOverride: P("override_fail"),
    canCancel: P("manage"),
    canEdit: P("create"),
    canApproveSpecBtn: P("assess") && !!caps.approve_spec,
    canReleaseBtn: P("decide") && !!caps.approve_spec,
    mayPickWinner: !!caps.pick_winner,
    mayApproveSpec: !!caps.approve_spec,
  };
}

export default function SampleDetailPanel({ sampleId, currentUser, types: typesProp, onClose, onChanged, focusRoundId = "", initialType = "", onOpenSample }) {
  const [sample, setSample] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [policy, setPolicy] = useState({});
  const [reasons, setReasons] = useState([]);
  const [types, setTypes] = useState(typesProp || []);
  const [measurements, setMeasurements] = useState([]);
  const [deliverTargets, setDeliverTargets] = useState([]);
  const [err, setErr] = useState("");
  // 23 Okt — galat aksi yang dipicu dari MODAL tampil di modal itu. Dulu semua ke bilah panel di BELAKANG modal
  // (tertutup lapisan gelap): mis. "Peran 'md' tidak berwenang memutus pemenang" tak terlihat, modal tetap terbuka.
  const [modalErr, setModalErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [modal, setModal] = useState(null);

  const sampleCodes = useMemo(() => sampleTypesOf(sample), [sample]);
  const {
    canSubmit, canAssess, canDecide, canPic, canOverride, canCancel: mayCancel, canEdit,
    canApproveSpecBtn, canReleaseBtn, mayPickWinner, mayApproveSpec,
  } = sampleButtonPerms(currentUser?.permissions, sample, sampleCodes);

  const load = useCallback(async () => {
    setLoading(true);
    try { setSample(await getSample(sampleId)); setErr(""); }
    catch (e) { setErr(errMsg(e, "Gagal memuat permintaan sample.")); }
    finally { setLoading(false); }
  }, [sampleId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    rndMeta().then((m) => {
      setPolicy(m?.policy || {}); setReasons(m?.reasons || []);
      setMeasurements(m?.measurements || []); setDeliverTargets(m?.deliver_targets || []);
      if ((m?.sample_types || []).length) setTypes(m.sample_types);
    }).catch(() => {});
  }, []);

  const act = async (fn, done) => {
    setBusy(true); setErr(""); setModalErr("");
    try {
      await fn(); await load(); onChanged?.(); setModal(null);
      if (done) notifySuccess("Berhasil", done);
    } catch (e) { const m = errMsg(e, "Aksi gagal dijalankan."); if (modal) setModalErr(m); else setErr(m); }
    finally { setBusy(false); }
  };
  useEffect(() => { setModalErr(""); }, [modal]);
  const uploadProof = (round, file) => act(() => uploadRoundProof(sample.id, round.id, file), `Bukti "${file.name}" terunggah pada ronde ${round.round_no}.`);
  const batalkan = async () => {
    // G5-45: aksi membatalkan = danger (dulu tombol konfirmasi biru).
    const alasan = await askReason({ title: `Batalkan permintaan ${sample.number}?`, message: "Permintaan sample dihentikan dan tidak bisa dilanjutkan. Sebutkan alasannya.", confirmLabel: "Batalkan permintaan", danger: true, reasonLabel: "Alasan pembatalan" });
    if (!alasan) return;
    await act(() => cancelSample(sample.id, alasan), "Permintaan sample dibatalkan.");
  };

  const meta = sampleStatusMeta(sample);
  const decided = sample?.status === "decided";
  const cancelled = sample?.status === "cancelled";
  const pendingPic = sample?.status === "pending_pic";
  const isReval = sample?.purpose === "revalidation" && !!sample?.revalidation?.supplier_id;
  const active = !!sample && !decided && !cancelled && !pendingPic;
  const canCancel = mayCancel && !pendingPic;
  const canSend = !!sample && ["draft", "sent", "in_progress"].includes(sample.status);
  // UAT 24 Okt (P4.7) — "Kirim ke pelanggan" hanya untuk sampel pesanan pelanggan; selain itu diarsipkan.
  const forCustomer = !!(sample?.special_order_id || sample?.so_id || sample?.customer_id);
  const hasAcc = (sample?.rounds || []).some((r) => r.result === "acc");
  const hasResult = (sample?.rounds || []).some((r) => r.result);
  const canDecideNow = isReval ? hasResult : hasAcc;
  // 23 Okt — pemutus pemenang mengikuti kebijakan server (Pusat Pengaturan → R&D & Desain), bukan daftar peran tetap:
  // dulu MD (di luar kebijakan) bisa membuka & mengisi seluruh formulir lalu baru ditolak server.
  const decideRoles = (Array.isArray(policy.sample_decision_roles) ? policy.sample_decision_roles
    : String(policy.sample_decision_roles || "").split(",")).map((x) => String(x).trim()).filter(Boolean);
  // PR-T7 (#2) — boleh memilih = bendera server `caps.pick_winner`; daftar kebijakan di atas hanya untuk teks penjelas.
  // ACC spesifikasi (lahirkan SKU) & rilis produk: kebijakan `spec_approval_roles` (bawaan Manajer/Admin).
  const specRoles = (Array.isArray(policy.spec_approval_roles) ? policy.spec_approval_roles
    : String(policy.spec_approval_roles || "").split(",")).map((x) => String(x).trim()).filter(Boolean);
  const specApprovers = specRoles.map((r) => roleLabel(r)).join(" / ");
  const issues = sample?.material_issues || [];
  const codes = sampleCodes;
  // UAT 24 Okt (audit UI tahap 2) — G5-45: tombol utama = LANGKAH BERIKUTNYA (dulu "Pilih pemenang" selalu primary
  // walau nonaktif, lebih menonjol dari langkah yang disarankan).
  const nextStep = !sample ? ""
    : active && (sample.participants || []).length === 0 ? "send"
      : active && canDecideNow && mayPickWinner ? "decide"
        : decided && !sample.finished_at ? "finish"
          : !cancelled && sample.finished_at && !sample.delivered_at ? "deliver" : "";
  const stepCls = (key) => (nextStep === key ? "primary-button" : "secondary-button");
  // "Dibuat oleh" (pengaju) vs pencatat riwayat "dibuat" — bila berbeda, keduanya disebut jelas.
  const createdEntry = (sample?.timeline || []).find((t) => t.kind === "created" || t.event === "created");
  const recordedBy = createdEntry?.actor && createdEntry.actor !== sample?.created_by ? createdEntry.actor : "";

  if (!sample) {
    return (
      <div data-testid="sample-detail-panel" className="grid gap-2 p-2">
        {err ? <ErrorNotice message={err} onRetry={load} testId="sample-detail-error" />
          : [0, 1, 2].map((i) => <div key={i} className="h-9 animate-pulse rounded-md bg-kn-neutral-soft" />)}
      </div>
    );
  }

  return (
    <div data-testid="sample-detail-panel" className="grid gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="kicker">Permintaan Sample · R&amp;D</p>
          <p data-testid="sample-detail-number" className="text-fs-16 font-bold text-kn-text">{sample.number}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-fs-12 text-kn-text-2">
            <span className="flex flex-wrap gap-1" data-testid="sample-detail-types">
              {codes.map((c) => <TypeBadge key={c} code={c} types={types} size="sm" testId={`sample-detail-type-${c}`} />)}
            </span>
            <span className="truncate">· {sample.title}</span>
            {sample.spec_number && <span>· dari <b>{sample.spec_number}</b></span>}
          </p>
        </div>
        <span className="flex shrink-0 flex-wrap items-center justify-end gap-1.5">
          {sample.color_target?.color_id && (
            <button className="secondary-button !px-2 !py-1 text-fs-12" data-testid="sample-labdip-history-button" onClick={() => setHistoryOpen(true)}>
              <History size={12} /> Riwayat labdip
            </button>
          )}
          <button className="secondary-button !px-2 !py-1 text-fs-12" data-testid="sample-trace-button"
            onClick={() => { openTrace({ docType: "md_sample", docId: sample.id, number: sample.number }); onClose?.(); }}>
            <GitBranch size={12} /> Jejak dokumen
          </button>
          <span data-testid="sample-detail-status" className={`status-pill ${meta.cls}`}>{meta.label}</span>
          <RevisionBadge count={sampleRevisionCount(sample)} testId="sample-detail-revision" />
          {sample.purpose === "revalidation" && <span className="rounded bg-[#EAF6EE] px-2 py-0.5 text-fs-12 font-bold text-[#1E7B3C]" data-testid="sample-detail-existing-sku">Uji tambahan SKU {sample.product_sku} · identitas tetap</span>}
        </span>
      </div>
      {!isReval && <Stepper status={sample.status} />}
      {/* Keputusan pemilik K-16 (26 Okt) — labdip yang dilanjutkan TANPA handfeel ACC selalu terlihat beserta alasannya. */}
      {sample.chain_override?.missing === "handfeel_acc" && (
        <div className="rounded-lg border border-[#F2B48A] bg-kn-warning-soft px-3 py-2 text-fs-12 text-[#8A5300]" data-testid="sample-detail-chain-override">
          <b>Labdip tanpa handfeel ACC.</b> Alasan: {sample.chain_override.reason || "—"}
        </div>
      )}
      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="sample-detail-error" />}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid gap-3">
          <div className="section-card section-pad">
            <p className="text-fs-12 font-bold tracking-wide text-[#9A9BA3]">Brief untuk supplier</p>
            <p data-testid="sample-detail-brief" className="mt-1 whitespace-pre-wrap text-fs-13 leading-relaxed text-kn-text">{sample.brief || "— tanpa brief —"}</p>
            {(sample.order_briefs || []).some((b) => (b.notes || []).some((n) => n.internal)) && (
              <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="sample-detail-brief-internal">"Catatan pesanan" hanya untuk orang dalam — tidak tercetak di surat ke supplier.</p>
            )}
            <WantedColors colors={sampleColors(sample)} testId="sample-detail-color" className="mt-2" />
            <div className="mt-2 flex flex-wrap gap-1.5 text-fs-12">
              {sample.design_code && <span className="rounded-full border border-[#EFF0F2] px-2 py-0.5" data-testid="sample-detail-design">Desain {sample.design_code} v{sample.design_version || 1}</span>}
              {sample.so_number && <span className="rounded-full border border-[#EFF0F2] px-2 py-0.5" data-testid="sample-detail-order">Pesanan {sample.so_number}</span>}
              {!!Number(sample.qty_requested) && <span className="rounded-full border border-[#EFF0F2] px-2 py-0.5">{formatQty(sample.qty_requested)} {sample.unit}</span>}
            </div>
            <div className="mt-2"><OrderBriefPhotos briefs={sample.order_briefs} testId="sample-order-photos" fileUrl={(id) => `${API}/rnd/samples/${sample.id}/order-references/${id}`} /></div>
          </div>

          {!isReval && <SampleSpecPanel sample={sample} canEdit={canEdit} types={types} onChanged={() => { load(); onChanged?.(); }} />}

          <SampleTypeTabs sample={sample} types={types} measurements={measurements} busy={busy} loading={loading}
            highlightRoundId={focusRoundId} initialType={initialType} canSubmit={canSubmit} canAssess={canAssess}
            canAddType={canEdit && active}
            onAddType={(code) => act(() => patchSample(sample.id, { sample_types: [...codes, code] }), `${typeLabel(code, types)} ditambahkan ke permintaan.`)}
            onUpload={uploadProof}
            onSubmit={(r) => setModal({ kind: "submit", round: r })}
            onAssess={(r) => setModal({ kind: "assess", round: r })}
            onOpenRound={(p, tc) => setModal({ kind: "round", participant: p, typeCode: tc })} />

          {isReval && (
            <>
              <RevalidationBox sample={sample} canPic={canPic} busy={busy} onPic={() => setModal({ kind: "pic" })} />
              <SupplierEligibilityPanel productId={sample.product_id} refreshKey={sample.updated_at} />
            </>
          )}

          {!isReval && sample.decision?.supplier_id && (
            <div className="rounded-lg border border-[#CDE9D6] bg-[#F4FCF6] p-3" data-testid="sample-decision-box">
              <p className="flex items-center gap-1.5 text-fs-12 font-bold text-[#1A7A3A]">
                <Trophy size={14} /> Pemenang: {sample.decision.supplier_name}{sample.decision.score != null ? ` · skor ${sample.decision.score}` : ""}
              </p>
              <p className="mt-1 text-fs-12 text-kn-neutral">
                Alasan: <b>{sample.decision.reason_label || sample.decision.reason_code}</b> · harga kesepakatan <b>{formatCurrency(sample.decision.price || 0)}</b>
                {sample.decision.note ? ` — “${sample.decision.note}”` : ""}
              </p>
              {(sample.decision.supplier_color_name || sample.decision.supplier_color_code) && (
                <p className="mt-1 text-fs-12 text-kn-neutral" data-testid="sample-decision-color">
                  Warna versi supplier: <b>{sample.decision.supplier_color_name || "—"}</b>{sample.decision.supplier_color_code ? ` (${sample.decision.supplier_color_code})` : ""} — tersimpan di Pustaka Warna.
                </p>
              )}
              <p className="mt-1 text-fs-12" data-testid="sample-decision-contract">
                {sample.decision.contract_number
                  ? <>Kontrak harga terbit: <b>{sample.decision.contract_number}</b>{sample.decision.supplier_item_id ? " · barang supplier terdaftar" : ""}.</>
                  : "Kontrak otomatis sedang dimatikan di Pusat Pengaturan; harga perlu dibuat manual."}
                {sample.decision.product_sku ? <> Produk <b className="font-mono">{sample.decision.product_sku}</b> lahir di master.</> : null}
              </p>
            </div>
          )}

          {!isReval && <SampleMasterDataPanel sample={sample} canApprove={canApproveSpecBtn} canRelease={canReleaseBtn} specApprovers={specApprovers} busy={busy} onAct={(fn, msg) => act(fn, msg)} />}

          <div className="section-card section-pad">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-fs-12 font-bold tracking-wide text-[#9A9BA3]">Bahan yang diambil dari gudang</p>
              {active && canSubmit && (
                <button className="secondary-button !px-2 !py-1 text-fs-12" disabled={busy} data-testid="sample-issue-button" onClick={() => setModal({ kind: "issue" })}>
                  <PackageMinus size={12} /> Ambil bahan
                </button>
              )}
            </div>
            {issues.length === 0 ? (
              <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="sample-no-material">
                Belum ada bahan diambil. Bila sample dibuat dari stok sendiri, ambil dari roll — stok gudang berkurang nyata dan nilainya dibebankan ke <b>Beban Sample &amp; Pengembangan</b>.
              </p>
            ) : (
              <div className="mt-1 divide-y divide-[#F4F5F7]">
                {issues.map((m) => (
                  <div key={m.id} data-testid={`sample-material-row-${m.id}`} className="flex flex-wrap items-center justify-between gap-2 py-1.5 text-fs-12">
                    <span className="font-semibold">{m.roll_no} · {m.product_name || m.product_id}</span>
                    <span className="tabular-nums text-kn-text-2">{formatQty(m.qty)} {m.unit} · {formatCurrency(m.cost || 0)}{m.journal_number ? ` · jurnal ${m.journal_number}` : ""}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="section-card section-pad">
            <p className="text-fs-12 font-bold tracking-wide text-[#9A9BA3]">Riwayat</p>
            <div data-testid="sample-timeline" className="mt-1 grid gap-1">
              {(sample.timeline || []).slice().reverse().map((t, i) => (
                <div key={`${t.at}-${i}`} className="flex items-start gap-2 text-fs-12">
                  <CalendarClock size={12} className="mt-0.5 shrink-0 text-[#9A9BA3]" />
                  <span className="text-kn-neutral">
                    <strong>{t.label}</strong>{t.actor ? ` · ${t.actor}` : ""} · {formatDateTime(t.at)}
                    {t.note ? <span className="text-kn-text-2"> — {t.note}</span> : null}
                  </span>
                </div>
              ))}
              {(sample.timeline || []).length === 0 && <p className="text-fs-12 text-[#8E8E93]">Belum ada riwayat.</p>}
            </div>
          </div>
        </div>

        <div className="grid content-start gap-3">
          <div className="section-card section-pad">
            <Row label="Diajukan oleh" testId="sample-detail-creator">{sample.created_by || "—"}</Row>
            {recordedBy && <Row label="Dicatat oleh" testId="sample-detail-recorder">{recordedBy}</Row>}
            <Row label="Target selesai" testId="sample-detail-target">{sample.target_date ? formatDateId(sample.target_date) : "—"}</Row>
            <PerkiraanSelesai jenis="sample" dok={sample} className="border-b border-kn-neutral-soft py-1" onSaved={() => { load(); onChanged?.(); }} />
            <Row label="Supplier" testId="sample-detail-suppliers">{(sample.participants || []).length || 0}</Row>
            <Row label="Ronde" testId="sample-detail-rounds">{(sample.rounds || []).length} · {(sample.rounds || []).filter((r) => r.result === "acc").length} ACC</Row>
            <Row label="Biaya sample" testId="sample-detail-cost">{formatCurrency(sample.cost_total || 0)}</Row>
            {/* G5-45: "Dikirim: Belum" dulu bertentangan dengan stepper "Terkirim ✓" — itu dua hal berbeda:
                dikirim KE SUPPLIER (permintaan) vs diserahkan ke pelanggan/arsip (sampel jadi). */}
            <Row label="Dikirim ke supplier" testId="sample-detail-sent">
              <span className={sample.sent_at ? "text-kn-success-solid" : "text-[#8E8E93]"}>{sample.sent_at ? formatDateId(wibDate(sample.sent_at)) : "Belum"}</span>
            </Row>
            <Row label="Sampel fisik diterima" testId="sample-detail-finished">
              <span className={sample.finished_at ? "text-kn-success-solid" : "text-[#8E8E93]"}>{sample.finished_at ? formatDateId(wibDate(sample.finished_at)) : "Belum"}</span>
            </Row>
            <Row label="Diserahkan" testId="sample-detail-delivered">
              <span className={sample.delivered_at ? "text-kn-success-solid" : "text-[#8E8E93]"}>
                {sample.delivered_at ? `${formatDateId(wibDate(sample.delivered_at))} → ${deliverLabel(sample.delivered_to, deliverTargets)}${sample.delivered_to_name ? ` (${sample.delivered_to_name})` : ""}` : "Belum"}
              </span>
            </Row>
          </div>

          <div className="section-card grid gap-2 section-pad">
            <p className="text-fs-12 font-bold tracking-wide text-[#9A9BA3]">Tindakan</p>
            {active && !hasAcc && (
              <p className="rounded-lg bg-[#F2F7FF] p-2.5 text-fs-12 text-[#004099]" data-testid="sample-next-hint">
                {(sample.participants || []).length === 0
                  ? <>Langkah berikutnya: <b>kirim ke supplier</b> — ronde 1 dibuka untuk tiap supplier × jenis.</>
                  : <>Menunggu hasil ronde. Unggah bukti & <b>setor hasil</b> di tab jenisnya, lalu <b>nilai</b> (ACC / revisi / tolak).</>}
              </p>
            )}
            <div className="grid gap-1.5">
              {canSend && canSubmit && (
                <button className={stepCls("send")} disabled={busy} data-testid="sample-send-button" onClick={() => setModal({ kind: "send" })}>
                  <Send size={13} /> Kirim ke supplier
                </button>
              )}
              {active && canDecide && (
                <button className={stepCls("decide")} disabled={busy || !canDecideNow || !mayPickWinner} data-testid="sample-decide-button"
                  title={!mayPickWinner ? `Pemenang diputus oleh: ${decideRoles.map((r) => roleLabel(r)).join(", ")}`
                    : canDecideNow ? (isReval ? "Catat hasil lulus/gagal" : "Pilih supplier pemenang") : "Belum ada ronde yang dinilai — nilai dulu hasil sample-nya"}
                  onClick={() => setModal({ kind: isReval ? "reval" : "decide" })}>
                  <Trophy size={13} /> {isReval ? "Catat hasil uji ulang" : "Pilih pemenang"}
                </button>
              )}
              {active && canDecide && canDecideNow && !mayPickWinner && (
                <p className="text-fs-12 text-kn-warning-text" data-testid="sample-decide-not-allowed">
                  Pemenang diputus oleh <b>{decideRoles.map((r) => roleLabel(r)).join(" / ")}</b> — minta mereka memutus dari layar ini.
                </p>
              )}
              {!cancelled && !pendingPic && canSubmit && !sample.finished_at && (
                <button className={stepCls("finish")} disabled={busy || !decided} data-testid="sample-finish-button"
                  title={decided ? "Catat sampel fisik dari supplier pemenang sudah diterima" : "Pilih pemenang dulu — sampel fisik yang diterima milik pemenang"}
                  onClick={() => setModal({ kind: "finish" })}>
                  <CheckCircle2 size={13} /> Terima sampel fisik
                </button>
              )}
              {!cancelled && !pendingPic && canSubmit && !sample.finished_at && !decided && (
                <p className="text-fs-12 text-kn-text-2" data-testid="sample-finish-hint">Urutan: kirim ke supplier → setor &amp; nilai ronde → pilih pemenang → terima sampel fisik → {forCustomer ? "kirim ke pelanggan" : "arsipkan"}.</p>
              )}
              {!cancelled && canSubmit && sample.finished_at && !sample.delivered_at && (
                <button className={stepCls("deliver")} disabled={busy} data-testid="sample-deliver-button" onClick={() => setModal({ kind: "deliver" })}>
                  <Send size={13} /> {forCustomer ? "Kirim ke pelanggan" : "Arsipkan / serahkan"}
                </button>
              )}
            </div>
            <SampleWorkOrderBox sample={sample} canSubmit={canSubmit} onError={setErr}
              onOpenSample={(id) => onOpenSample?.(id)}
              onSendBatch={() => setModal({ kind: "send-batch" })} />
            <div className="flex flex-wrap gap-1.5">
              {canCancel && active && (
                <button className="secondary-button" disabled={busy} data-testid="sample-cancel-button" onClick={batalkan}>
                  <Ban size={13} /> Batalkan
                </button>
              )}
              <button className="secondary-button" data-testid="sample-detail-close" onClick={onClose}>Tutup</button>
            </div>
          </div>
        </div>
      </div>

      {modal?.kind === "send-batch" && (
        <SampleSendModal mode="send" sample={sample} policy={policy} types={types} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => axios.post(`${API}/rnd/samples/${sample.id}/send-batch`, body).then((r) => r.data),
            "Semua warna kelompok labdip terkirim — ronde dibuka per supplier × warna.")} />
      )}
      {modal?.kind === "send" && (
        <SampleSendModal mode="send" sample={sample} policy={policy} types={types} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => sendSample(sample.id, body), "Permintaan terkirim — ronde 1 dibuka untuk tiap supplier × jenis.")} />
      )}
      {historyOpen && (
        <LabdipHistoryModal colorId={sample.color_target?.color_id}
          label={`warna ${sample.color_target?.code || ""} · ${sample.color_target?.name || ""}`}
          entityId={sample.entity_id} onClose={() => setHistoryOpen(false)} />
      )}
      {modal?.kind === "round" && (
        <SampleSendModal mode="round" sample={sample} participant={modal.participant} typeCode={modal.typeCode} types={types}
          policy={policy} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => openRound(sample.id, body), "Ronde berikutnya dibuka.")} />
      )}
      {modal?.kind === "submit" && (
        <RoundActionModal mode="submit" sampleId={sample.id} round={modal.round} types={types} measurements={measurements} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => submitRound(sample.id, modal.round.id, body), "Hasil ronde tersimpan — menunggu penilaian.")} />
      )}
      {modal?.kind === "assess" && (
        <RoundActionModal mode="assess" round={modal.round} types={types} measurements={measurements} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => assessRound(sample.id, modal.round.id, body), "Penilaian tersimpan — jejak QC sample tercatat.")} />
      )}
      {modal?.kind === "decide" && (
        <DecideModal sample={sample} reasons={reasons} canApproveSpec={mayApproveSpec} specApprovers={specApprovers} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(async () => {
            const r = await decideSample(sample.id, body);
            // Cek UI UAT v3 (S13) — SKU gagal lahir (spesifikasi belum lengkap) dulu hanya teks kecil di panel master data.
            const me = r?.decision?.master_error;
            if (me) setErr(`Pemenang tersimpan, tetapi SKU produk belum lahir. ${me} Lengkapi lewat Spesifikasi › Ubah, lalu ACC spesifikasi → lahirkan SKU.`);
          }, "Pemenang diputuskan — kontrak harga & barang supplier terbentuk.")} />
      )}
      {modal?.kind === "reval" && (
        <RevalDecideModal sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => decideSample(sample.id, body), body.result === "pass" ? "Uji ulang LULUS tercatat untuk supplier ini." : "Uji ulang GAGAL — masuk antrean keputusan PIC.")} />
      )}
      {modal?.kind === "pic" && (
        <PicDecisionModal sample={sample} canOverride={canOverride} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => picDecision(sample.id, body), "Keputusan PIC tercatat — hasil tetap GAGAL.")} />
      )}
      {modal?.kind === "issue" && (
        <IssueMaterialModal busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => issueMaterial(sample.id, body), "Bahan diambil — stok gudang berkurang & biaya sample bertambah.")} />
      )}
      {modal?.kind === "finish" && (
        <SampleFinishModal mode="finish" sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => finishSample(sample.id, body), "Sample ditandai JADI — tanggalnya tercatat.")} />
      )}
      {modal?.kind === "deliver" && (
        <SampleFinishModal mode="deliver" sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          targets={forCustomer ? deliverTargets : (deliverTargets || []).filter((t) => t.value !== "customer")}
          onConfirm={(body) => act(() => deliverSample(sample.id, body), "Pengiriman sample tercatat beserta tujuannya.")} />
      )}
    </div>
  );
}
