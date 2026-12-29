/**
 * InspectionDetailPanel — FASE I · isi jendela SPK inspeksi: keterangan, barang yang diperiksa, penugasan, keputusan, lalu
 * riwayat. Tombol langkah berikutnya (mulai, tutup, buka kembali) di kaki jendela.
 *
 * Tombol yang bukan wewenang akun ini tidak ditampilkan. Angkanya ringkasan dari dokumen; poin cacat dan grade dihitung
 * server, tidak dihitung ulang di layar.
 */
import { useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku
import KNSelect from "../../components/KNSelect";
import QtyDual from "../../components/QtyDual";
import { can } from "../../config/roles";
import { askConfirm, askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import { formatDate, formatQty } from "../../utils/formatters";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import InspectLineModal from "./InspectLineModal";
import InspectSheetGrid from "./InspectSheetGrid";
import ReturnRemedyChoice, { remedyProblem } from "../wms/ReturnRemedyChoice";   // FIX-6 (D2)
import InspectionLinesTable from "./InspectionLinesTable";
import { InspectionHistory, localTs, Qc4Picker } from "./InspectionDetailParts";
import { Bagian, DaftarNilai, Isian, KakiPanel } from "../purchasing/daftarBagian";
import { aturanSpk, pilihanDisposisi, tahananSpk } from "./aturanSpk";
import {
  apiText, assignInspection, finishInspection, INS_DECISION_LABEL,
  INS_KIND_LABEL,
  createInspection, createQc4point, rejectHold, releaseHold, reopenInspection, startInspection,
} from "./inspectionsApi";
import useIntentKey from "../../hooks/useIntentKey";
import { kalimatHasil, kirimHasilPesanan, ringkasHasil } from "./hasilPesanan";   // GQ-1 — QC yang diminta sales

export default function InspectionDetailPanel({ doc, meta, currentUser, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intentQc4 = useIntentKey("qc4");
  const [assignee, setAssignee] = useState(doc.assigned_to || "");
  const [bagian, setBagian] = useState(doc.bagian && doc.bagian !== "Bagian Inspect" ? doc.bagian : "Bagian Inspeksi");
  const [decision, setDecision] = useState("");
  const [lineOpen, setLineOpen] = useState(null);
  const [linePart, setLinePart] = useState("");
  const { isRandom, isQc4, isPesanan, mdOnly, isMakloonQc, isPoReceipt, isMdKind, canInspectAll, canMdq, canQc, canInspect, canAssign, canDecide,
    canReleaseHold, minAlasan, open } = aturanSpk(doc, meta, currentUser?.permissions);
  const [disposition, setDisposition] = useState("");
  const [remedy, setRemedy] = useState("");              // FIX-6 (D2) — replace | bill_cut
  const [remedyReason, setRemedyReason] = useState("");
  const [rejectedRolls, setRejectedRolls] = useState([]);
  // P11.2 — SPK QC 4-point untuk SEBAGIAN roll kedatangan (null = pemilih tertutup).
  const [qc4Pick, setQc4Pick] = useState(null);
  const sampling = doc.sampling || {};

  const summary = doc.summary || {};
  const lines = doc.lines || [];
  const decisionOptions = (meta?.decisions || []).length
    ? meta.decisions
    : Object.entries(INS_DECISION_LABEL).map(([value, label]) => ({ value, label }));

  async function run(fn, pesan) {
    setBusy(true); setErr("");
    try {
      const fresh = await fn();
      notifySuccess("Berhasil", pesan);
      onChanged?.(fresh);
      return fresh;
    } catch (e) {
      setErr(apiText(e, "Belum berhasil. Coba lagi."));
      return null;
    } finally { setBusy(false); }
  }

  const needsDisposition = isPoReceipt && ["tolak", "terima_sebagian"].includes(decision);
  const partialMissing = isPoReceipt && decision === "terima_sebagian"
    && (rejectedRolls.length === 0 || rejectedRolls.length >= (doc.lines || []).length);
  const needsRemedy = needsDisposition && disposition === "return";   // FIX-6 (keputusan pemilik 10 Nov, D2)
  const quarantineExtra = () => (isPoReceipt
    ? { reject_disposition: needsDisposition ? disposition : "", rejected_roll_ids: decision === "terima_sebagian" ? rejectedRolls : [],
        ...(needsRemedy ? { return_remedy: remedy, return_remedy_reason: remedyReason } : {}) }
    : {});
  const toggleRejected = (rid) => setRejectedRolls((cur) => (cur.includes(rid) ? cur.filter((x) => x !== rid) : [...cur, rid]));
  const { rolls: heldRolls, blokir: acceptHoldBlocked, nomor: heldNos } = tahananSpk(doc, meta);
  const acceptAllWithHeld = decision === "terima" && heldRolls.length > 0;

  async function tutupDenganKeputusan() {
    if (!decision) return;
    if (needsDisposition && !disposition) { setErr("Pilih dulu roll yang ditolak dikembalikan atau dicatat rusak."); return; }
    if (needsRemedy && remedyProblem(remedy, remedyReason)) { setErr(remedyProblem(remedy, remedyReason)); return; }
    if (partialMissing) { setErr("Centang roll yang ditolak, paling sedikit satu dan tidak semuanya."); return; }
    if (acceptAllWithHeld) {
      if (acceptHoldBlocked) {
        setErr(`${heldRolls.length} roll masih ditahan (${heldNos}). Pilih Diterima sebagian atau Ditolak, atau putuskan roll itu dulu.`);
        return;
      }
      const ok = await askConfirm({
        title: "Terima semua walau ada roll ditahan?",
        message: `${heldRolls.length} roll masih ditahan: ${heldNos}. Roll itu tetap ditahan sampai dilepas atau ditolak satu per satu.`,
        confirmLabel: "Tetap terima semua",
        cancelLabel: "Kembali",
      });
      if (!ok) return;
    }
    // “Tolak” WAJIB ber-alasan dan alasannya tersimpan DI DOKUMEN (bukan hanya di
    // jejak audit yang tak pernah dibaca orang yang sedang bertanya).
    if (decision === "tolak") {
      const alasan = await askReason({
        title: "Tolak hasil inspeksi",
        message: `Mengapa ${doc.number} ditolak? Alasannya dibaca pemasok atau mitra dan jadi dasar klaim.`,
        confirmLabel: "Tolak dan tutup SPK",
        reasonMinLength: minAlasan,
      });
      if (!alasan) return;
      await run(() => finishInspection(doc.id, decision, alasan, quarantineExtra()), "SPK ditutup: ditolak.");
      return;
    }
    await run(() => finishInspection(doc.id, decision, "", quarantineExtra()),
      `SPK ditutup: ${INS_DECISION_LABEL[decision] || decision}.`);
  }

  /** GQ-1 — hasil pesanan: putusannya sudah ada di tiap roll, jadi cukup dikirim. */
  async function kirimPesanan() {
    setBusy(true); setErr("");
    try {
      const fresh = await kirimHasilPesanan(doc);
      if (fresh) { notifySuccess("Hasil QC terkirim", `${doc.ref_doc_number || doc.number}, sales dan gudang dikabari`); onChanged?.(fresh); }
    } catch (e) { setErr(apiText(e, "Hasilnya belum terkirim. Coba lagi.")); } finally { setBusy(false); }
  }

  /** Pesanan yang sudah lulus diperiksa sekali lagi: server menerbitkan SPK baru dan barangnya menunggu hasilnya. */
  async function periksaUlang() {
    if (!(await askConfirm({ title: `Periksa ulang ${doc.ref_doc_number || "pesanan ini"}?`, message: "SPK baru dibuat untuk roll pesanan ini. Barangnya belum boleh berangkat sampai hasilnya dikirim.", confirmLabel: "Periksa ulang" }))) return;
    setBusy(true); setErr("");
    try {
      const baru = await createInspection({ kind: "sales_order", ref_doc_id: doc.ref_doc_id });
      notifySuccess("SPK periksa ulang dibuat", baru?.number || "");
      if (baru?.id) onChanged?.(baru);
    } catch (e) { setErr(apiText(e, "SPK periksa ulang belum dibuat. Coba lagi.")); } finally { setBusy(false); }
  }

  async function bukaKembali() {
    const alasan = await askReason({
      title: `Buka kembali ${doc.number}?`,
      message: "Keputusan sebelumnya dibatalkan. Tulis alasannya.",
      confirmLabel: "Buka kembali",
      reasonMinLength: minAlasan,
    });
    if (!alasan) return;
    await run(() => reopenInspection(doc.id, alasan), "SPK dibuka kembali.");
  }

  async function lepasTahanan(line) {
    const alasan = await askReason({
      title: "Lepas tahanan barang",
      message: `${line.roll_no || line.sku || "Barang ini"} ditahan karena ${line.hold_reason || "berbeda dari sample"}. Tulis mengapa tetap boleh masuk gudang.`,
      confirmLabel: "Lepas tahanan",
      reasonMinLength: minAlasan,
    });
    if (!alasan) return;
    await run(() => releaseHold(doc.id, line.id, alasan), "Tahanan dilepas.");
  }

  async function tolakBarang(line) {
    const alasan = await askReason({
      title: "Tolak barang yang ditahan",
      message: `${line.roll_no || line.sku || "Barang ini"} ditolak dan tetap ditahan. Alasannya dibaca pemasok atau mitra dan jadi dasar klaim.`,
      confirmLabel: "Tolak barang",
      reasonMinLength: minAlasan,
    });
    if (!alasan) return;
    await run(() => rejectHold(doc.id, line.id, alasan), "Barang ditolak MD Quality.");
  }

  function bukaBaris(ln, part) {
    setLinePart(part);
    setLineOpen(ln);
  }

  const sumber = [INS_KIND_LABEL[doc.kind] || doc.kind, doc.ref_doc_number && `dari ${doc.ref_doc_number}`, doc.supplier_name, doc.customer_name].filter(Boolean).join(", ");
  const bisaMulai = canInspect && ["draft", "assigned"].includes(doc.status);
  const bisaTutup = canDecide && ["assigned", "in_progress"].includes(doc.status);
  const bisaBuka = canDecide && doc.status === "done" && !isRandom && !isPesanan && !doc.quarantine_result;
  const kirimHasil = isPesanan && bisaTutup;
  const hasil = isPesanan ? ringkasHasil(lines) : null;
  const bisaUlang = isPesanan && doc.status === "done" && Boolean(doc.ref_doc_id) && can(currentUser?.permissions, "inspection", "create");
  const h = doc.quarantine_result;

  return (
    <div data-testid="ins-detail-panel" className="grid gap-5 px-0.5">
      <header className="pr-12">
        <h3 className="flex flex-wrap items-center gap-2 text-fs-16 font-semibold">
          <span data-testid="ins-detail-number">{doc.number}</span>
          <StatusBadge status={doc.status} domain="inspection" testId="ins-detail-status" />
          {summary.hold ? <StatusBadge status="hold" tone="danger" icon="lock" testId="ins-detail-hold-badge">{summary.hold} barang ditahan</StatusBadge> : null}
        </h3>
        <p className="mt-0.5 text-fs-14 text-kn-text-2">{sumber}</p>
      </header>

      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="ins-detail-error" />}
      {doc.status === "draft" && (canMdq || canInspect) && (
        <p className="notice-bar warning" data-testid="ins-draft-hint"><span>SPK ini belum ditugaskan. Hasilnya baru bisa diisi sesudah petugasnya dipilih.</span></p>
      )}
      {doc.reject_reason && <p className="notice-bar warning"><span data-testid="ins-detail-reject-reason">Ditolak: {doc.reject_reason}</span></p>}
      {h && (
        <p className="notice-bar success"><span data-testid="ins-quarantine-result">
          Diterima {formatQty(h.accepted_qty)}{h.rejected_qty > 0 && `, ditolak ${formatQty(h.rejected_qty)} ${h.purchase_return?.number ? `lewat retur ${h.purchase_return.number}` : "sebagai barang rusak"}`}
        </span></p>
      )}
      {(h?.varian_grade_peringatan || []).map((p) => <p key={p} className="notice-bar warning" data-testid="ins-peringatan-mutu"><span>{p}</span></p>)}
      {mdOnly && (
        <div data-testid="ins-md-only-note" className="notice-bar info flex-wrap justify-between gap-2">
          <span>SPK ini untuk MD Quality: warna dan handfeel. Pemeriksaan 4 titik punya SPK sendiri dan boleh kapan saja.</span>
          {canQc && qc4Pick === null && (
            <Button testId="ins-create-qc4" disabled={busy} onClick={() => setQc4Pick(lines.filter((ln) => ln.roll_id).map((ln) => ln.roll_id))}>Buat SPK 4 titik</Button>
          )}
        </div>
      )}
      {mdOnly && canQc && qc4Pick !== null && (
        <Qc4Picker lines={lines} pick={qc4Pick} setPick={setQc4Pick} busy={busy}
          onSubmit={async () => {
            const isi = { inspection_id: doc.id, roll_ids: qc4Pick };
            const fresh = await run(() => intentQc4.send(isi, (kunci) => createQc4point(isi, kunci)),
              `SPK 4 titik dibuat untuk ${qc4Pick.length} roll.`);
            if (fresh) setQc4Pick(null);
          }} />
      )}

      <Bagian judul="Keterangan">
        <DaftarNilai isi={[
          ["Tanggal SPK", doc.spk_date && formatDate(doc.spk_date), "ins-detail-spk-date"],
          ["Barang diperiksa", <QtyDual rolls={summary.rolls} measure={summary.measure} unit={summary.unit} testId="ins-detail-qty-dual" />, "ins-detail-qty"],
          ["Petugas", doc.assigned_name || "Belum ditugaskan", "ins-detail-officer"],
          ["Sudah diperiksa", `${summary.inspected || 0} dari ${summary.lines || 0}`, "ins-detail-inspected"],
          ["Bagian", doc.bagian === "Bagian Inspect" ? "Bagian Inspeksi" : doc.bagian, "ins-detail-bagian"],
          ["Total poin cacat", summary.points_total ? formatQty(summary.points_total) : "", "ins-detail-points"],
          ["Mulai diperiksa", localTs(doc.started_at), "ins-detail-started"],
          ["Beda warna, beda handfeel", `${summary.color_mismatch || 0}, ${summary.handfeel_mismatch || 0}`, "ins-detail-mismatch"],
          ["Selesai", localTs(doc.finished_at), "ins-detail-finished"],
          ["Keputusan", doc.decision_label || "Belum diputuskan", "ins-detail-decision"],
          sampling.part && [sampling.part === "md_quality" ? "Dicek MD Quality" : "Diperiksa 4 titik",
            <span className={sampling.checked >= sampling.required_rolls ? "" : "text-kn-warning-text"}>{sampling.checked} dari {sampling.total} roll, wajib {sampling.required_rolls}</span>, "ins-detail-sampling"],
          ["Sample acuan", doc.baseline_sample_number ? `${doc.baseline_sample_number}${doc.baseline_color ? `, ${doc.baseline_color}` : ""}` : "Belum ada", "ins-detail-baseline"],
        ]} />
        {sampling.part && sampling.total > sampling.checked && (
          <p className="mt-1.5 text-fs-12 text-kn-text-2">{sampling.part === "md_quality" ? "Roll yang tidak dicek diloloskan dengan tanda sampling." : "Roll yang tidak dicek dikeluarkan dari SPK saat ditutup."}</p>
        )}
        {!doc.baseline_sample_number && <p className="mt-1.5 text-fs-12 text-kn-text-2">Belum ada sample ACC untuk barang ini, jadi warna dan handfeel dicatat sebagai pengamatan, bukan perbandingan.</p>}
      </Bagian>

      {(isQc4 || isRandom) && canQc && (
        <InspectSheetGrid doc={doc} meta={meta} editable={["assigned", "in_progress"].includes(doc.status)}
          onSaved={(fresh) => { notifySuccess("Berhasil", "Lembar inspeksi tersimpan."); onChanged?.(fresh); }} />
      )}

      <InspectionLinesTable doc={doc} lines={lines} open={open} busy={busy} mdOnly={mdOnly} isMdKind={isMdKind}
        isRandom={isRandom} isQc4={isQc4} isPesanan={isPesanan} canMdq={canMdq} canQc={canQc} canInspectAll={canInspectAll}
        canReleaseHold={canReleaseHold} onOpenLine={bukaBaris} onRelease={lepasTahanan} onReject={tolakBarang} />

      {canAssign && open && (
        <Bagian judul="Penugasan">
          <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_200px_auto]">
            <Isian label="Petugas"><KNSelect data-testid="ins-assign-select" value={assignee} onValueChange={setAssignee} options={meta?.officers || []} className="field" placeholder="Pilih petugas" /></Isian>
            <Isian label="Bagian"><input data-testid="ins-assign-bagian" className="field" value={bagian} onChange={(e) => setBagian(e.target.value)} placeholder="Contoh: Bagian Inspeksi" /></Isian>
            <Button jenis={doc.status === "draft" ? "utama" : undefined} testId="ins-assign-button" disabled={busy || !assignee}
              onClick={() => run(() => assignInspection(doc.id, assignee, bagian), "SPK ditugaskan.")}>{doc.assigned_to ? "Ubah penugasan" : "Tugaskan"}</Button>
          </div>
        </Bagian>
      )}

      {kirimHasil && lines.length > 0 && (
        <p className={`notice-bar ${hasil.belum.length ? "info" : hasil.tolak.length ? "warning" : "success"}`} data-testid="ins-hasil-pesanan"><span>{kalimatHasil(lines)}</span></p>
      )}
      {bisaTutup && !isPesanan && (
        <Bagian judul="Keputusan akhir">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Keputusan"><KNSelect data-testid="ins-decision-select" value={decision} onValueChange={setDecision} options={decisionOptions} className="field" placeholder="Pilih keputusan" /></Isian>
            {needsDisposition && (
              <Isian label="Roll yang ditolak"><KNSelect data-testid="ins-reject-disposition" value={disposition} onValueChange={setDisposition}
                options={pilihanDisposisi(isMakloonQc)}
                className="field" placeholder="Pilih tindakan" /></Isian>
            )}
          </div>
          {isPoReceipt && decision === "terima_sebagian" && (
            <div className="mt-3" data-testid="ins-reject-rolls">
              <p className="field-label">Centang roll yang ditolak</p>
              <div className="flex flex-wrap gap-x-5">
                {lines.filter((ln) => ln.roll_id).map((ln) => (
                  <label key={ln.id} className="inline-flex min-h-touch cursor-pointer items-center gap-2 text-fs-14">
                    <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid={`ins-reject-roll-${ln.id}`} checked={rejectedRolls.includes(ln.roll_id)} onChange={() => toggleRejected(ln.roll_id)} />
                    {ln.roll_no}, {formatQty(ln.quantity)} {ln.unit}{ln.grade_after ? `, grade ${ln.grade_after}` : ""}
                  </label>
                ))}
              </div>
            </div>
          )}
          {needsRemedy && <div className="mt-3"><ReturnRemedyChoice testId="ins-return-remedy" value={remedy} reason={remedyReason} onChange={setRemedy} onReason={setRemedyReason} /></div>}
          {acceptAllWithHeld && (
            <p data-testid="ins-held-warning" className={`notice-bar mt-3 ${acceptHoldBlocked ? "danger" : "warning"}`}>
              <span>{heldRolls.length} roll masih ditahan ({heldNos}) dan tetap ditahan walau diterima seluruhnya.
                {acceptHoldBlocked ? " Pengaturan QC tidak membolehkannya. Pilih Diterima sebagian atau Ditolak, atau putuskan roll itu dulu." : " Anda akan diminta memastikan."}</span>
            </p>
          )}
          {isPoReceipt && <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="ins-quarantine-note">Keputusan ini langsung berlaku untuk barang yang ditahan: yang diterima jadi stok, yang ditolak dikembalikan atau dicatat rusak.</p>}
        </Bagian>
      )}

      {/* Cetak / tanda tangan lewat PLATFORM DOKUMEN (G-4). SPK draf (belum ada petugas) belum bisa dicetak. */}
      {doc.status !== "draft" && (
        <Bagian judul="Dokumen"><DocumentActionsBar docType="inspection_spk" sourceId={doc.id} entityId={doc.entity_id} number={doc.number} currentUser={currentUser} /></Bagian>
      )}

      <InspectionHistory doc={doc} />

      {(bisaMulai || bisaTutup || bisaBuka || bisaUlang) && (
        <KakiPanel>
          {bisaBuka && <Button testId="ins-reopen-button" disabled={busy} onClick={bukaKembali}>Buka kembali</Button>}
          {bisaMulai && <Button testId="ins-start-button" disabled={busy || !doc.assigned_to} title={!doc.assigned_to ? "Tugaskan petugasnya dulu" : undefined}
            onClick={() => run(() => startInspection(doc.id), "Pemeriksaan dimulai.")}>Mulai periksa</Button>}
          {bisaUlang && <Button testId="ins-ulang-button" disabled={busy} onClick={periksaUlang}>Periksa ulang</Button>}
          {kirimHasil && <Button jenis="utama" testId="ins-kirim-hasil" sibuk={busy} disabled={!lines.length || hasil.belum.length > 0}
            title={hasil.belum.length ? `${hasil.belum.length} roll belum diperiksa` : undefined} onClick={kirimPesanan}>Kirim hasil</Button>}
          {bisaTutup && !isPesanan && (
            <Button jenis="utama" testId="ins-finish-button" onClick={tutupDenganKeputusan}
              disabled={busy || !decision || (needsDisposition && !disposition) || partialMissing
                || (needsRemedy && !!remedyProblem(remedy, remedyReason)) || (acceptAllWithHeld && acceptHoldBlocked)}
              title={!decision ? "Pilih keputusan akhirnya dulu" : acceptAllWithHeld && acceptHoldBlocked ? "Masih ada roll yang ditahan" : undefined}>Tutup SPK</Button>
          )}
        </KakiPanel>
      )}

      <InspectLineModal
        open={Boolean(lineOpen)} onClose={() => setLineOpen(null)}
        doc={doc} line={lineOpen} meta={meta} part={linePart}
        onSaved={(fresh) => { setLineOpen(null); onChanged?.(fresh); }}
      />
    </div>
  );
}
