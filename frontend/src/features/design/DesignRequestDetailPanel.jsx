/**
 * DesignRequestDetailPanel — isi pop-up rincian permintaan desain (dipakai layar Permintaan Desain dan Meja MD).
 *
 * G7-L2 — urutannya mengikuti pekerjaan: permintaannya, hasil desainnya (unggah dan ajukan langsung di sini), lalu keterangan
 * dan riwayat. Tombol keputusan di kaki jendela. Permintaan yang sudah punya desain diputus di halaman desainnya (ada nilai 0–2).
 */
import { useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import KNDatePicker, { formatDateId } from "../../components/KNDatePicker";
import { WantedColors } from "../../components/OrderBrief";   // G1-A
import { designRequestRounds, RevisionBadge, ROUND_RESULT_STYLE } from "../../components/RevisionProgress";
import StatusBadge from "../../components/StatusBadge";
import { canCurrent } from "../../config/roles";
import { askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime } from "../../utils/formatters";
import { Bagian, DaftarNilai, Isian, KakiPanel } from "../purchasing/daftarBagian";
import { openRnd } from "../rnd/rndDeepLink";
import { nadaPil } from "../rnd/rndMeta";
import LinkedDesignsPanel from "./LinkedDesignsPanel";
import ReferenceGallery from "./ReferenceGallery";
import {
  apiText, approveDesignRequest, assignDesignRequest, cancelDesignRequest, deleteReference, DSR_STATUS_CLASS,
  DSR_STATUS_LABEL, DSR_STEPS, getDesignRequest, rejectDesignRequest, startDesignRequest,
  submitDesignRequest, updateDesignRequest, uploadReference,
} from "./designRequestsApi";

/** Tahap permintaan dalam satu baris; tahap sekarang tebal. */
function Tahap({ status }) {
  const kini = status === "revision" ? 2 : DSR_STEPS.findIndex((s) => s.key === status);
  if (status === "cancelled") return null;
  return (
    <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-14 text-kn-text-2" data-testid="dsr-stepper">
      {DSR_STEPS.map((s, i) => (
        <li key={s.key} data-testid={`dsr-step-${s.key}`} aria-current={i === kini ? "step" : undefined} className={i === kini ? "font-semibold text-kn-text" : ""}>
          {i > 0 && <span className="mr-2 font-normal text-kn-text-2" aria-hidden="true">›</span>}{i === 2 && status === "revision" ? "Revisi" : s.label}
        </li>
      ))}
    </ol>
  );
}

export default function DesignRequestDetailPanel({ doc, meta, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [assignee, setAssignee] = useState(doc.assigned_to || "");
  const [due, setDue] = useState(doc.due_date || "");
  const [cat, setCat] = useState(doc.category_code || "");
  const [dcat, setDcat] = useState(doc.design_category_code || "");

  // PR-T7 (#3) — tombol dari izin akun aktif, pasangan = `require_permission` di `backend/routers/design_requests.py`
  // (dulu daftar nama peran): ACC/minta revisi `decide` · tugaskan `assign` · kategori `update` · tandai dikerjakan &
  // tautkan desain `deliver` · rujukan & ajukan `create` · batalkan `cancel`.
  const DR = (action) => canCurrent("design_request", action);
  const canDecide = DR("decide");
  const canAssign = DR("assign");
  const canEditCats = DR("update");
  const canWork = DR("deliver");
  const canSubmitReq = DR("create");
  const canCancelReq = DR("cancel");
  const canRefs = DR("create") && !["approved", "cancelled"].includes(doc.status);
  const rounds = designRequestRounds(doc);
  const designs = doc.designs || [];
  const hasCats = !!doc.category_code && !!doc.design_category_code;
  const active = !["approved", "cancelled"].includes(doc.status);
  const patternOpts = (meta?.categories?.pattern || []).map((c) => ({ value: c.code, label: `${c.code} — ${c.name}` }));
  const designOpts = (meta?.categories?.design || []).map((c) => ({ value: c.code, label: `${c.code} — ${c.name}` }));

  async function run(fn, pesan) {
    setBusy(true); setErr("");
    try {
      await fn();
      notifySuccess("Berhasil", pesan);
      onChanged?.(await getDesignRequest(doc.id));
    } catch (e) {
      setErr(apiText(e, "Aksi gagal."));
    } finally { setBusy(false); }
  }

  async function mintaRevisi() {
    const alasan = await askReason({ title: "Minta revisi", message: `Apa yang harus diubah pada ${doc.number}? Alasan ini dibaca desainer.`, confirmLabel: "Kirim permintaan revisi" });
    if (!alasan) return;
    await run(() => rejectDesignRequest(doc.id, alasan), "Permintaan revisi terkirim.");
  }
  async function batalkan() {
    // UAT 24 Okt (audit UI tahap 2) — G5-37: konfirmasi pembatalan berwarna bahaya (dulu biru).
    const alasan = await askReason({ title: `Batalkan permintaan ${doc.number}?`, message: "Permintaan desain dihentikan dan tidak bisa dilanjutkan. Sebutkan alasannya.", confirmLabel: "Batalkan permintaan", danger: true, reasonLabel: "Alasan pembatalan" });
    if (!alasan) return;
    await run(() => cancelDesignRequest(doc.id, alasan), "Permintaan dibatalkan.");
  }

  const bukaDesain = () => openRnd({ view: "rnd-designs", designId: (designs.filter((x) => x.studio).pop() || designs[designs.length - 1]).id });
  const bisaMulai = canWork && ["assigned", "revision"].includes(doc.status) && designs.length > 0;
  const bisaAjukan = canSubmitReq && doc.status === "draft";
  const putusDiSini = canDecide && doc.status === "delivered" && !doc.studio_linked;
  const putusDiDesain = canDecide && doc.status === "delivered" && doc.studio_linked && designs.length > 0;
  const adaTindakan = (canCancelReq && active) || bisaMulai || putusDiSini || putusDiDesain || bisaAjukan;

  return (
    <div data-testid="dsr-detail-panel" className="grid gap-5 px-0.5">
      <header className="pr-12">
        <h3 className="flex flex-wrap items-center gap-2 text-fs-16 font-semibold">
          <span data-testid="dsr-detail-number">{doc.number}</span>
          <span data-testid="dsr-detail-status"><StatusBadge status={doc.status} tone={nadaPil(DSR_STATUS_CLASS[doc.status])} label={DSR_STATUS_LABEL[doc.status] || doc.status} /></span>
          {doc.revision_count > 0 && <RevisionBadge count={doc.revision_count} testId="dsr-detail-revision" />}
        </h3>
        <p className="mt-0.5 text-fs-14 text-kn-text-2">
          {hasCats ? <><span data-testid="dsr-detail-category">{doc.category_name || doc.category_code}</span>, <span data-testid="dsr-detail-dcategory">{doc.design_category_name || doc.design_category_code}</span></>
            : <span className="text-kn-warning-text">Kategori belum diisi</span>}
          {[doc.source_label, doc.so_number && `pesanan ${doc.so_number}`, doc.customer_name].filter(Boolean).map((t) => <span key={t}>, {t}</span>)}
        </p>
        <div className="mt-2"><Tahap status={doc.status} /></div>
      </header>

      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="dsr-detail-error" />}
      {doc.status === "revision" && doc.reject_reason && (
        <p className="notice-bar warning" data-testid="dsr-detail-revision-note"><span>Diminta revisi: {doc.reject_reason}</span></p>
      )}
      {doc.cancelled_reason && <p className="notice-bar info" data-testid="dsr-detail-cancel-reason"><span>Dibatalkan: {doc.cancelled_reason}</span></p>}

      <Bagian judul="Permintaan">
        <p data-testid="dsr-detail-brief" className="whitespace-pre-wrap text-fs-14">{doc.brief}</p>
        <WantedColors colors={doc.color_targets} testId="dsr-detail-colors" className="mt-2" />
        <div className="mt-3">
          <ReferenceGallery requestId={doc.id} files={doc.references || []} canEdit={canRefs} busy={busy}
            onPick={(list) => run(async () => { for (const f of list) await uploadReference(doc.id, f); },
              `${list.length} gambar contoh ditambahkan${designs.length ? ", ikut ke desainnya" : ""}.`)}
            onRemove={(f) => run(() => deleteReference(doc.id, f.id), "Gambar contoh dihapus.")} />
        </div>
      </Bagian>

      <LinkedDesignsPanel doc={doc} canWork={canWork}
        onChanged={async (fresh, pesan) => {
          notifySuccess("Berhasil", pesan || "Desain ditautkan.");
          onChanged?.(fresh || await getDesignRequest(doc.id));
        }}
        onError={(e) => setErr(typeof e === "string" ? e : apiText(e, "Belum berhasil. Coba lagi."))} />

      {canAssign && active && (
        <Bagian judul={doc.assigned_to ? "Penugasan" : "Tugaskan desainer"} testId="dsr-assign-box">
          <div className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_200px_auto]">
            <Isian label="Desainer"><KNSelect data-testid="dsr-assign-select" value={assignee} onValueChange={setAssignee}
              options={(meta?.designers || []).map((d) => ({ value: d.id, label: d.has_account ? d.name : `${d.name} (belum punya akun)` }))}
              className="field" placeholder="Pilih desainer" searchable /></Isian>
            <Isian label="Tenggat"><KNDatePicker data-testid="dsr-assign-due" value={due} onChange={setDue} placeholder="Pilih tanggal" /></Isian>
            <Button testId="dsr-assign-button" disabled={busy || !assignee} onClick={() => run(() => assignDesignRequest(doc.id, assignee, due), "Permintaan ditugaskan.")}>
              {doc.assigned_to ? "Ubah penugasan" : "Tugaskan"}</Button>
          </div>
        </Bagian>
      )}

      {canEditCats && active && !hasCats && (
        <Bagian judul="Lengkapi kategori" testId="dsr-category-box">
          <p className="mb-2 text-fs-14 text-kn-text-2">Tanpa kategori, desainer belum bisa membuat desainnya karena kodenya dibentuk dari sini.</p>
          <div className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
            <Isian label="Kategori pattern"><KNSelect data-testid="dsr-edit-category" value={cat} onValueChange={setCat} options={patternOpts} className="field" placeholder="Pilih" searchable /></Isian>
            <Isian label="Kategori desain"><KNSelect data-testid="dsr-edit-dcategory" value={dcat} onValueChange={setDcat} options={designOpts} className="field" placeholder="Pilih" /></Isian>
            <Button testId="dsr-save-category" disabled={busy || !cat || !dcat} onClick={() => run(() => updateDesignRequest(doc.id, { category_code: cat, design_category_code: dcat }), "Kategori disimpan.")}>Simpan kategori</Button>
          </div>
        </Bagian>
      )}

      <Bagian judul="Keterangan">
        <DaftarNilai isi={[
          ["Diminta oleh", doc.requested_by, "dsr-detail-requester"],
          ["Desainer", doc.assigned_name || "Belum ditugaskan", "dsr-detail-assignee"],
          ["Tenggat", doc.due_date && <span className={doc.is_overdue ? "text-kn-danger-text" : ""}>{formatDateId(doc.due_date, "dd MMM yyyy")}{doc.is_overdue ? " terlambat" : ""}</span>, "dsr-detail-due"],
          ["Diminta revisi", doc.revision_count ? `${doc.revision_count} kali` : "Belum pernah", "dsr-detail-revisions"],
          ...rounds.map((r) => [r.title, `${r.sub ? `${formatDateId(r.sub, "dd MMM yyyy")}, ` : ""}${(ROUND_RESULT_STYLE[r.result] || ROUND_RESULT_STYLE.draft).label}`, `dsr-round-${r.key}`]),
        ]} testId="dsr-rounds-progress" />
      </Bagian>

      <Bagian judul="Riwayat">
        <ol data-testid="dsr-detail-history" className="divide-y divide-kn-row text-fs-14">
          {(doc.history || []).slice().reverse().map((h, i) => (
            <li key={`${h.at}-${i}`} className="py-1.5">
              {h.label}{h.note ? `: ${h.note}` : ""}
              <span className="block text-fs-12 text-kn-text-2">{h.actor}, {formatDateTime(h.at)}</span>
            </li>
          ))}
          {(doc.history || []).length === 0 && <li className="py-1.5 text-kn-text-2">Belum ada riwayat.</li>}
        </ol>
      </Bagian>

      {adaTindakan && <KakiPanel>
        {canCancelReq && active && <Button jenis="teks" testId="dsr-cancel-button" disabled={busy} onClick={batalkan}>Batalkan permintaan</Button>}
        {bisaMulai && (
          <Button testId="dsr-start-button" disabled={busy} onClick={() => run(() => startDesignRequest(doc.id), "Ditandai sedang dikerjakan.")}>Tandai dikerjakan</Button>
        )}
        {putusDiSini && <Button testId="dsr-reject-button" disabled={busy} onClick={mintaRevisi}>Minta revisi</Button>}
        {putusDiSini && <Button jenis="utama" testId="dsr-approve-button" disabled={busy} onClick={() => run(() => approveDesignRequest(doc.id, ""), "Desain disetujui.")}>Setujui desain</Button>}
        {putusDiDesain && <Button jenis="utama" testId="dsr-open-studio-button" title="Setujui atau minta revisi di halaman desainnya; status permintaan mengikuti" onClick={bukaDesain}>Nilai desain</Button>}
        {bisaAjukan && <Button jenis="utama" testId="dsr-submit-button" disabled={busy} onClick={() => run(() => submitDesignRequest(doc.id), "Permintaan diajukan.")}>Ajukan permintaan</Button>}
      </KakiPanel>}
    </div>
  );
}
