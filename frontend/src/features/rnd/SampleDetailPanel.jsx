/**
 * SampleDetailPanel — isi jendela permintaan sample. Urutannya mengikuti pekerjaan: permintaannya, hasil per jenis (labdip,
 * handfeel, proofing) tiap pemasok, keputusan, spesifikasi dan produk yang lahir, bahan, lalu keterangan dan riwayat. Langkah
 * berikutnya menjadi tombol utama di kaki jendela. Dirender di dalam `DetailModal framed` oleh pemanggil.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { OrderBriefPhotos, WantedColors, sampleColors } from "../../components/OrderBrief";   // G1-A
import PerkiraanSelesai, { catatanRiwayat } from "../../components/PerkiraanSelesai";   // G6-A
import { RevisionBadge, sampleRevisionCount } from "../../components/RevisionProgress";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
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
import SampleColorModal from "./SampleColorModal";
import SampleFinishModal from "./SampleFinishModal";
import KontrakPemenangModal from "./KontrakPemenangModal";
import SampleMasterDataPanel from "./SampleMasterDataPanel";
import SampleSpecPanel from "./SampleSpecPanel";
import SampleSendModal from "./SampleSendModal";
import SampleTypeTabs from "./SampleTypeTabs";
import SampleWorkOrderBox from "./SampleWorkOrderBox";
import axios, { API } from "../../services/apiClient";
import {
  assessRound, cancelSample, createWinnerContract, decideSample, deliverSample, finishSample, getSample,
  issueMaterial, openRound, patchSample, picDecision, rndMeta, sendSample, submitRound, uploadRoundProof,
} from "./rndApi";
import { Bagian, DaftarNilai, KakiPanel, RiwayatDaftar, Tahapan } from "../purchasing/daftarBagian";
import { ketKontrak, errMsg, nadaPil, SAMPLE_STEPS, sampleStatusMeta } from "./rndMeta";
import { deliverLabel, sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import { can, roleLabel } from "../../config/roles";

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
    catch (e) { setErr(errMsg(e, "Permintaan sample belum bisa dimuat.")); }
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
    } catch (e) { const m = errMsg(e, "Belum berhasil. Coba lagi."); if (modal) setModalErr(m); else setErr(m); }
    finally { setBusy(false); }
  };
  useEffect(() => { setModalErr(""); }, [modal]);
  const uploadProof = (round, file) => act(() => uploadRoundProof(sample.id, round.id, file), `Bukti "${file.name}" terunggah di ronde ${round.round_no}.`);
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
  const pemutus = decideRoles.map((x) => roleLabel(x)).join(" atau ");
  const codes = sampleCodes;
  // UAT 24 Okt (audit UI tahap 2) — G5-45: tombol utama = LANGKAH BERIKUTNYA (dulu "Pilih pemenang" selalu primary
  // walau nonaktif, lebih menonjol dari langkah yang disarankan).
  const nextStep = !sample ? ""
    : active && (sample.participants || []).length === 0 ? "send"
      : active && canDecideNow && mayPickWinner ? "decide"
        : decided && !sample.finished_at ? "finish"
          : !cancelled && sample.finished_at && !sample.delivered_at ? "deliver" : "";
  const jenis = (key) => (nextStep === key ? "utama" : undefined);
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

  const bisaIsiWarna = canEdit && !isReval && sample.status === "draft" && codes.includes("labdip");   // sesudah terkirim, warnanya dipegang pemasok
  const jumlahAcc = (sample.rounds || []).filter((r) => r.result === "acc").length;
  const petunjuk = active && !hasAcc ? ((sample.participants || []).length === 0
    ? "Langkah berikutnya: kirim ke pemasok. Ronde pertama dibuka untuk tiap pemasok dan jenis."
    : "Menunggu hasil. Unggah buktinya dan setor hasil di jenisnya, lalu nilai.") : "";
  const tanggalAtauBelum = (iso) => (iso ? formatDateId(wibDate(iso), "dd MMM yyyy") : "Belum");

  return (
    <div data-testid="sample-detail-panel" className="grid gap-5 px-0.5">
      <header className="pr-12">
        <h3 className="flex flex-wrap items-center gap-2 text-fs-16 font-semibold">
          <span data-testid="sample-detail-number">{sample.number}</span>
          <span data-testid="sample-detail-status"><StatusBadge status={sample.status} tone={nadaPil(meta.cls)} label={meta.label} /></span>
          {sampleRevisionCount(sample) > 0 && <RevisionBadge count={sampleRevisionCount(sample)} testId="sample-detail-revision" />}
        </h3>
        <p className="mt-0.5 text-fs-14 text-kn-text-2">
          <span data-testid="sample-detail-types">{codes.map((c) => typeLabel(c, types).split(" (")[0]).join(", ")}</span>
          {sample.title ? `, ${sample.title}` : ""}{sample.spec_number ? `, dari ${sample.spec_number}` : ""}
        </p>
        {sample.purpose === "revalidation" && <p className="text-fs-14 text-kn-text-2" data-testid="sample-detail-existing-sku">Uji tambahan untuk {sample.product_sku}; kode dan barangnya tetap</p>}
        {!isReval && !cancelled && <div className="mt-2"><Tahapan testId="sample-stepper" awalan="sample-step" langkah={SAMPLE_STEPS} kini={SAMPLE_STEPS.findIndex((x) => x.key === sample.status)} /></div>}
      </header>

      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="sample-detail-error" />}
      {petunjuk && <p className="notice-bar info" data-testid="sample-next-hint"><span>{petunjuk}</span></p>}
      {active && canDecide && canDecideNow && !mayPickWinner && (
        <p className="notice-bar warning" data-testid="sample-decide-not-allowed"><span>Pemenangnya diputus oleh {pemutus}. Minta mereka memutus dari jendela ini.</span></p>
      )}
      {/* Keputusan pemilik K-16 (26 Okt) — labdip yang dilanjutkan TANPA handfeel ACC selalu terlihat beserta alasannya. */}
      {sample.chain_override?.missing === "handfeel_acc" && (
        <p className="notice-bar warning" data-testid="sample-detail-chain-override"><span>Labdip dilanjutkan tanpa handfeel ACC. Alasan: {sample.chain_override.reason || "tidak ditulis"}</span></p>
      )}

      <Bagian judul="Permintaan" kanan={bisaIsiWarna && (
        <Button kecil testId="sample-color-button" disabled={busy} onClick={() => setModal({ kind: "color" })}>{sampleColors(sample).length ? "Ubah warna" : "Isi warna"}</Button>
      )}>
        <p data-testid="sample-detail-brief" className="whitespace-pre-wrap text-fs-14">{sample.brief || <span className="text-kn-text-2">Belum ada keterangan untuk pemasok.</span>}</p>
        {(sample.order_briefs || []).some((b) => (b.notes || []).some((n) => n.internal)) && (
          <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="sample-detail-brief-internal">"Catatan internal" hanya untuk orang dalam, tidak tercetak di surat ke pemasok.</p>
        )}
        <WantedColors colors={sampleColors(sample)} testId="sample-detail-color" className="mt-2" />
        <div className="mt-2 empty:hidden"><OrderBriefPhotos briefs={sample.order_briefs} testId="sample-order-photos" fileUrl={(id) => `${API}/rnd/samples/${sample.id}/order-references/${id}`} /></div>
      </Bagian>

      <SampleTypeTabs sample={sample} types={types} measurements={measurements} busy={busy} loading={loading}
        highlightRoundId={focusRoundId} initialType={initialType} canSubmit={canSubmit} canAssess={canAssess}
        canAddType={canEdit && active}
        onAddType={(code) => act(() => patchSample(sample.id, { sample_types: [...codes, code] }), `${typeLabel(code, types)} ditambahkan ke permintaan.`)}
        onUpload={uploadProof}
        onSubmit={(r) => setModal({ kind: "submit", round: r })}
        onAssess={(r) => setModal({ kind: "assess", round: r })}
        onOpenRound={(p, tc) => setModal({ kind: "round", participant: p, typeCode: tc })} />

      {isReval && <RevalidationBox sample={sample} canPic={canPic} busy={busy} onPic={() => setModal({ kind: "pic" })} />}
      {isReval && <SupplierEligibilityPanel productId={sample.product_id} refreshKey={sample.updated_at} />}

      {!isReval && sample.decision?.supplier_id && (
        <Bagian judul="Pemenang" testId="sample-decision-box">
          <DaftarNilai isi={[
            ["Pemasok", `${sample.decision.supplier_name}${sample.decision.score != null ? `, nilai ${sample.decision.score}` : ""}`],
            sample.decision.price != null && ["Harga kesepakatan", formatCurrency(sample.decision.price)],
            ["Alasan", sample.decision.reason_label || sample.decision.reason_code],
            (sample.decision.supplier_color_name || sample.decision.supplier_color_code) && ["Warna di pemasok", [sample.decision.supplier_color_name, sample.decision.supplier_color_code].filter(Boolean).join(", "), "sample-decision-color"],
            ["Kontrak harga", sample.decision.contract_number || <span className="font-normal text-kn-warning-text">{ketKontrak(sample.master_data?.contract_state, sample.decision).replace(/^./, (h) => h.toUpperCase())}</span>, "sample-decision-contract"],
            sample.decision.product_sku && ["Barang baru", sample.decision.product_sku],
          ]} />
          {sample.decision.note && <p className="mt-2 text-fs-14 text-kn-text-2">Catatan: {sample.decision.note}</p>}
          {canDecide && mayPickWinner && ["belum", "gagal"].includes(sample.master_data?.contract_state) && (
            <div className="mt-3"><Button kecil disabled={busy} testId="sample-contract-button" onClick={() => setModal({ kind: "contract" })}>Buat kontrak harga</Button></div>)}
        </Bagian>
      )}

      {!isReval && <SampleSpecPanel sample={sample} canEdit={canEdit} types={types} onChanged={() => { load(); onChanged?.(); }} />}
      {!isReval && <SampleMasterDataPanel sample={sample} canApprove={canApproveSpecBtn} canRelease={canReleaseBtn} specApprovers={specApprovers} busy={busy} onAct={(fn, msg) => act(fn, msg)} />}

      <SampleWorkOrderBox sample={sample} canSubmit={canSubmit} onError={setErr} onOpenSample={(id) => onOpenSample?.(id)} onSendBatch={() => setModal({ kind: "send-batch" })} />

      {(issues.length > 0 || (active && canSubmit)) && (
        <Bagian judul="Bahan dari gudang" kanan={active && canSubmit && <Button kecil disabled={busy} testId="sample-issue-button" onClick={() => setModal({ kind: "issue" })}>Ambil bahan</Button>}>
          {issues.length === 0 ? (
            <p className="text-fs-14 text-kn-text-2" data-testid="sample-no-material">Belum ada bahan yang diambil. Bila sample dibuat dari stok sendiri, ambil dari roll: stoknya berkurang dan nilainya masuk biaya sample.</p>
          ) : (
            <ResponsiveTable testId="sample-material" what="bahan" rows={issues} rowKey="id" rowTestId={(m) => `sample-material-row-${m.id}`} columns={[
              { key: "roll_no", header: "Roll", mobile: "title", render: (m) => <b>{m.roll_no}</b> },
              { key: "product_name", header: "Barang", mobile: "subtitle", render: (m) => m.product_name || m.product_id },
              { key: "qty", header: "Jumlah", align: "right", render: (m) => `${formatQty(m.qty)} ${m.unit}` },
              ...(sample.cost_total != null ? [{ key: "cost", header: "Nilai", align: "right", mobile: "amount", render: (m) => formatCurrency(m.cost || 0) }] : []),
              { key: "journal_number", header: "Jurnal", render: (m) => m.journal_number || "—" },
            ]} />
          )}
        </Bagian>
      )}

      <Bagian judul="Keterangan" kanan={(
        <span className="flex gap-2">
          {sample.color_target?.color_id && <Button kecil testId="sample-labdip-history-button" onClick={() => setHistoryOpen(true)}>Riwayat labdip</Button>}
          <Button kecil testId="sample-trace-button" onClick={() => { openTrace({ docType: "md_sample", docId: sample.id, number: sample.number }); onClose?.(); }}>Jejak dokumen</Button>
        </span>)}>
        <DaftarNilai isi={[
          ["Diajukan oleh", sample.created_by, "sample-detail-creator"],
          recordedBy && ["Dicatat oleh", recordedBy, "sample-detail-recorder"],
          sample.so_number && ["Pesanan", sample.so_number, "sample-detail-order"],
          sample.design_code && ["Desain", `${sample.design_code} v${sample.design_version || 1}`, "sample-detail-design"],
          !!Number(sample.qty_requested) && ["Jumlah diminta", `${formatQty(sample.qty_requested)} ${sample.unit}`],
          ["Tenggat", sample.target_date && formatDateId(sample.target_date, "dd MMM yyyy"), "sample-detail-target"],
          ["Pemasok", (sample.participants || []).length, "sample-detail-suppliers"],
          ["Ronde", `${(sample.rounds || []).length}${jumlahAcc ? `, ${jumlahAcc} ACC` : ""}`, "sample-detail-rounds"],
          sample.cost_total != null && ["Biaya sample", formatCurrency(sample.cost_total), "sample-detail-cost"],
          ["Dikirim ke pemasok", tanggalAtauBelum(sample.sent_at), "sample-detail-sent"],
          ["Sample diterima", tanggalAtauBelum(sample.finished_at), "sample-detail-finished"],
          ["Diserahkan", sample.delivered_at ? `${tanggalAtauBelum(sample.delivered_at)}, ${deliverLabel(sample.delivered_to, deliverTargets)}${sample.delivered_to_name ? ` (${sample.delivered_to_name})` : ""}` : "Belum", "sample-detail-delivered"],
        ]} />
        <PerkiraanSelesai jenis="sample" dok={sample} className="border-b border-kn-row py-1.5 max-sm:text-fs-14" onSaved={() => { load(); onChanged?.(); }} />
      </Bagian>

      <Bagian judul="Riwayat">
        <RiwayatDaftar testId="sample-timeline" isi={(sample.timeline || []).slice().reverse().map((t) => ({ judul: t.label, catatan: catatanRiwayat(t), oleh: t.actor, kapan: formatDateTime(t.at) }))} />
      </Bagian>

      <KakiPanel>
        {canCancel && active && <Button jenis="teks" disabled={busy} testId="sample-cancel-button" onClick={batalkan}>Batalkan permintaan</Button>}
        {canSend && canSubmit && <Button jenis={jenis("send")} disabled={busy} testId="sample-send-button" onClick={() => setModal({ kind: "send" })}>{(sample.participants || []).length ? "Kirim ke pemasok lain" : "Kirim ke pemasok"}</Button>}
        {!cancelled && !pendingPic && canSubmit && !sample.finished_at && (
          <Button jenis={jenis("finish")} disabled={busy || !decided} testId="sample-finish-button"
            title={decided ? "Catat sample dari pemenang sudah diterima" : "Pilih pemenangnya dulu"} onClick={() => setModal({ kind: "finish" })}>Terima sample</Button>
        )}
        {active && canDecide && (
          <Button jenis={jenis("decide")} disabled={busy || !canDecideNow || !mayPickWinner} testId="sample-decide-button"
            title={!mayPickWinner ? `Pemenang diputus oleh ${pemutus}` : canDecideNow ? undefined : "Belum ada hasil yang dinilai"}
            onClick={() => setModal({ kind: isReval ? "reval" : "decide" })}>{isReval ? "Catat hasil uji ulang" : "Pilih pemenang"}</Button>
        )}
        {!cancelled && canSubmit && sample.finished_at && !sample.delivered_at && (
          <Button jenis={jenis("deliver")} disabled={busy} testId="sample-deliver-button" onClick={() => setModal({ kind: "deliver" })}>{forCustomer ? "Kirim ke pelanggan" : "Arsipkan atau serahkan"}</Button>
        )}
      </KakiPanel>

      {modal?.kind === "contract" && (
        <KontrakPemenangModal sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => createWinnerContract(sample.id, body), "Kontrak harga pemenang dibuat.")} />
      )}
      {modal?.kind === "send-batch" && (
        <SampleSendModal mode="send" sample={sample} policy={policy} types={types} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => axios.post(`${API}/rnd/samples/${sample.id}/send-batch`, body).then((r) => r.data),
            "Semua warna terkirim ke pemasok.")} />
      )}
      {modal?.kind === "color" && (
        <SampleColorModal sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(warna) => act(() => patchSample(sample.id, { color_target: warna }), "Warna labdip tersimpan.")} />
      )}
      {modal?.kind === "send" && (
        <SampleSendModal mode="send" sample={sample} policy={policy} types={types} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => sendSample(sample.id, body), "Permintaan terkirim ke pemasok.")} />
      )}
      {historyOpen && (
        <LabdipHistoryModal colorId={sample.color_target?.color_id}
          label={[sample.color_target?.code, sample.color_target?.name].filter(Boolean).join(" ")}
          entityId={sample.entity_id} onClose={() => setHistoryOpen(false)} />
      )}
      {modal?.kind === "round" && (
        <SampleSendModal mode="round" sample={sample} participant={modal.participant} typeCode={modal.typeCode} types={types}
          policy={policy} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => openRound(sample.id, body), "Ronde berikutnya dibuka.")} />
      )}
      {modal?.kind === "submit" && (
        <RoundActionModal mode="submit" sampleId={sample.id} round={modal.round} types={types} measurements={measurements} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => submitRound(sample.id, modal.round.id, body), "Hasil tersimpan, menunggu dinilai.")} />
      )}
      {modal?.kind === "assess" && (
        <RoundActionModal mode="assess" round={modal.round} types={types} measurements={measurements} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => assessRound(sample.id, modal.round.id, body), "Penilaian tersimpan.")} />
      )}
      {modal?.kind === "decide" && (
        <DecideModal sample={sample} reasons={reasons} canApproveSpec={mayApproveSpec} specApprovers={specApprovers} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(async () => {
            const r = await decideSample(sample.id, body);
            // Cek UI UAT v3 (S13) — SKU gagal lahir (spesifikasi belum lengkap) dulu hanya teks kecil di panel master data.
            const me = r?.decision?.master_error;
            if (me) setErr(`Pemenang tersimpan, tetapi kode barangnya belum dibuat. ${me} Lengkapi spesifikasinya, lalu setujui spesifikasi.`);
          }, body.approve_spec ? "Pemenang tersimpan. Barang dan kontrak harganya dibuat." : "Pemenang tersimpan.")} />
      )}
      {modal?.kind === "reval" && (
        <RevalDecideModal sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => decideSample(sample.id, body), body.result === "pass" ? "Uji ulang lulus tersimpan." : "Uji ulang gagal tersimpan, menunggu keputusan PIC.")} />
      )}
      {modal?.kind === "pic" && (
        <PicDecisionModal sample={sample} canOverride={canOverride} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => picDecision(sample.id, body), "Keputusan PIC tersimpan. Hasilnya tetap gagal.")} />
      )}
      {modal?.kind === "issue" && (
        <IssueMaterialModal busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => issueMaterial(sample.id, body), "Bahan diambil. Stok berkurang dan biaya sample bertambah.")} />
      )}
      {modal?.kind === "finish" && (
        <SampleFinishModal mode="finish" sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          onConfirm={(body) => act(() => finishSample(sample.id, body), "Sample sudah diterima.")} />
      )}
      {modal?.kind === "deliver" && (
        <SampleFinishModal mode="deliver" sample={sample} busy={busy} error={modalErr} onClose={() => setModal(null)}
          targets={forCustomer ? deliverTargets : (deliverTargets || []).filter((t) => t.value !== "customer")}
          onConfirm={(body) => act(() => deliverSample(sample.id, body), "Penyerahan sample tersimpan.")} />
      )}
    </div>
  );
}
