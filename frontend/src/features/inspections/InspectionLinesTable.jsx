/**
 * InspectionLinesTable — barang yang diperiksa di jendela SPK inspeksi, dengan tombol tiap baris. Aksinya dimiliki panel
 * (dioper sebagai callback); tombol yang bukan wewenang akun ini tidak ditampilkan.
 */
import AttachmentGallery from "../../components/AttachmentThumb";
import Button from "../../components/Button";
import QtyDual from "../../components/QtyDual";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku (ikon + teks + warna token)
import { API } from "../../services/apiClient";
import { LEGACY_TONE } from "../../utils/statusVocab";
import { formatQty } from "../../utils/formatters";
import { Bagian } from "../purchasing/daftarBagian";
import { INS_COLOR_LABEL, INS_HANDFEEL_LABEL, resultPill } from "./inspectionsApi";

/** Foto cacat (QC) dan foto kain (MD Quality) milik satu baris. */
const fotoBaris = (doc, ln) => [...(ln.qc_photos || []), ...(ln.md_photos || [])].map((f) => ({ url: `${API}/inspections/${doc.id}/lines/${ln.id}/photos/${f.id}`, filename: f.filename, content_type: f.content_type }));

/** Grade sebelum dan sesudah diperiksa; sebelum diperiksa QC tampil "belum QC" (bukan seolah hasil periksa). */
function Grade({ ln }) {
  if (!ln.grade_after) return ln.grade_before ? <span className="text-kn-text-2" data-testid={`ins-line-grade-pending-${ln.id}`}>{ln.grade_before}, belum QC</span> : "—";
  const r = ln.grade_rule || {};
  return (
    <span data-testid={`ins-line-grade-${ln.id}`}>{ln.grade_before && ln.grade_before !== ln.grade_after ? `${ln.grade_before} menjadi ` : ""}<b>{ln.grade_after}</b>
      {r.status === "candidate_unvalidated" && <span data-testid={`ins-line-grade-candidate-${ln.id}`} title="Hasil lama sebelum aturan grade diputuskan" className="ml-1.5 text-fs-12 text-kn-warning-text">hasil lama</span>}
      {r.grade_source && <span data-testid={`ins-line-grade-source-${ln.id}`} className="ml-1.5 text-fs-12 text-kn-text-2">{r.grade_source === "user" ? "diisi QC" : "menurut poin"}</span>}
    </span>
  );
}

/** GQ-1 — putusan petugas atas satu roll pesanan; yang tidak lolos menyebut alasannya. */
function HasilRoll({ ln }) {
  if (!ln.qc_at) return <StatusBadge tone="neutral" testId={`ins-line-hasil-${ln.id}`}>Belum diperiksa</StatusBadge>;
  const gagal = ln.decision === "tolak";
  return (
    <span className="inline-grid gap-0.5"><StatusBadge status={gagal ? "failed" : "passed"} testId={`ins-line-hasil-${ln.id}`}>{gagal ? "Tidak lolos" : "Lolos"}</StatusBadge>
      {gagal && <span className="text-fs-12 text-kn-text-2">{ln.qc_remark || ln.remark}</span>}</span>);
}

export default function InspectionLinesTable({
  doc, lines, open, busy, mdOnly, isMdKind, isRandom, isQc4, isPesanan = false,
  canMdq, canQc, canInspectAll, canReleaseHold, onOpenLine, onRelease, onReject,
}) {
  const berjalan = ["assigned", "in_progress"].includes(doc.status);
  const tombol = (ln) => (
    <>
      {/* F-13 (keputusan owner Q-06b) — MD Quality hanya sesudah SPK ditugaskan (bukan draft) */}
      {canMdq && open && doc.status !== "draft" && (
        <Button kecil testId={`ins-line-mdq-${ln.id}`} onClick={() => onOpenLine(ln, "md_quality")}>{ln.md_quality_at ? "Ubah MD Quality" : "MD Quality"}</Button>
      )}
      {/* Cek UI UAT v3 (S6) — SPK QC pesanan / retur: petugas QC mendapat QC 4 titik bila "Isi hasil" tidak ada. */}
      {canQc && ln.roll_id && !mdOnly && (isMdKind || isRandom || isQc4 || isPesanan || !canInspectAll) && berjalan && (
        <Button kecil testId={`ins-line-qc-${ln.id}`} onClick={() => onOpenLine(ln, "qc")}>{isPesanan ? (ln.qc_at ? "Ubah hasil" : "Periksa") : ln.qc_at ? "Ubah 4 titik" : "Isi 4 titik"}</Button>
      )}
      {canInspectAll && !isMdKind && !isRandom && !isQc4 && !isPesanan && open && doc.status !== "draft" && (
        <Button kecil testId={`ins-line-inspect-${ln.id}`} onClick={() => onOpenLine(ln, "")}>{ln.inspected_at ? "Ubah hasil" : "Isi hasil"}</Button>
      )}
      {ln.hold && canReleaseHold && ln.md_quality_decision?.action !== "reject" && (
        <Button kecil jenis="bahaya" testId={`ins-line-reject-${ln.id}`} disabled={busy} onClick={() => onReject(ln)}>Tolak</Button>
      )}
      {ln.hold && canReleaseHold && <Button kecil testId={`ins-line-release-${ln.id}`} disabled={busy} onClick={() => onRelease(ln)}>Lepas tahanan</Button>}
      {ln.hold && !canReleaseHold && (
        <span data-testid={`ins-line-hold-note-${ln.id}`} className="text-fs-12 text-kn-warning-text">{isRandom ? "Dilepas saat SPK diputuskan" : "Menunggu MD Quality atau manajer"}</span>
      )}
    </>
  );
  // PP-06 — roll gagal yang tahanannya dilepas orang: SPK ini tidak menahannya lagi, jadi pembacanya perlu tahu siapa dan kenapa.
  const dilepas = [...lines.filter((ln) => !ln.hold && ln.decision === "tolak" && ln.hold_released_at).reduce((m, ln) => {
    const k = `${ln.hold_released_by}|${ln.hold_release_reason}`;
    m.set(k, [ln.hold_released_by || "orang lain", ln.hold_release_reason, [...(m.get(k)?.[2] || []), ln.roll_no || ln.sku || "Roll"]]);
    return m;
  }, new Map()).values()];
  const adaTombol = lines.some((ln) => ln.hold) || (open && doc.status !== "draft" && (canMdq || canInspectAll || canQc));

  return (
    <Bagian judul="Barang yang diperiksa">
      <ResponsiveTable testId="ins-lines" what="roll" rows={lines} rowKey="id" rowTestId={(ln) => `ins-line-${ln.id}`} cardFields={5}
        empty="Belum ada barangnya. Biasanya karena roll penerimaannya belum dibuat."
        columns={[
          { key: "roll_no", header: "Roll", mobile: "title", render: (ln) => <b>{ln.roll_no || ln.sku || "—"}</b> },
          ...(isPesanan ? [{ key: "hasil", header: "Hasil", mobile: "badge", render: (ln) => <HasilRoll ln={ln} /> }] : []),
          { key: "hold", header: "Keadaan", mobile: isPesanan ? undefined : "badge", render: (ln) => (ln.hold || ln.random_check_result || ln.md_quality_decision?.action === "reject" ? (
            <span className="inline-flex gap-1">
              {ln.hold && <StatusBadge status="hold" tone="danger" icon="lock" testId={`ins-line-hold-${ln.id}`}>Ditahan</StatusBadge>}
              {ln.random_check_result && <StatusBadge status={ln.random_check_result === "lulus" ? "passed" : "failed"} testId={`ins-line-rc-${ln.id}`}>{ln.random_check_result === "lulus" ? "Lulus cek acak" : "Gagal cek acak"}</StatusBadge>}
              {ln.md_quality_decision?.action === "reject" && <StatusBadge status="rejected" testId={`ins-line-mdq-rejected-${ln.id}`}>Ditolak MD Quality</StatusBadge>}
            </span>) : "—") },
          { key: "article", header: "Barang", mobile: "subtitle", lebar: 180, render: (ln) => ln.article },
          { key: "quantity", header: "Jumlah", align: "right", mobile: "amount", render: (ln) => <QtyDual rolls={ln.qty_rolls} measure={ln.quantity} unit={ln.unit} testId={`ins-line-qty-${ln.id}`} compact /> },
          { key: "points", header: "Poin", align: "right", render: (ln) => (ln.points_snapshot == null ? "—" : formatQty(ln.points_snapshot)) },
          { key: "grade", header: "Grade", render: (ln) => <Grade ln={ln} /> },
          ...(isPesanan ? [] : [{ key: "color", header: "Warna", render: (ln) => <StatusBadge tone={LEGACY_TONE[resultPill(ln.color_result)]}>{INS_COLOR_LABEL[ln.color_result] || "Belum diperiksa"}</StatusBadge> },
          { key: "handfeel", header: "Handfeel", render: (ln) => <StatusBadge tone={LEGACY_TONE[resultPill(ln.handfeel_result)]}>{INS_HANDFEEL_LABEL[ln.handfeel_result] || "Belum diperiksa"}</StatusBadge> }]),
          ...(lines.some((ln) => fotoBaris(doc, ln).length) ? [{ key: "foto", header: "Foto", render: (ln) => <AttachmentGallery items={fotoBaris(doc, ln)} size={36} testId={`ins-line-foto-${ln.id}`} emptyText="—" /> }] : []),
          { key: "oleh", header: "Diperiksa oleh", render: (ln) => [ln.md_quality_by && `${ln.md_quality_by} (MDQ)`, ln.qc_by && `${ln.qc_by} (QC)`].filter(Boolean).join(", ") },
        ]}
        actions={adaTombol ? tombol : undefined} stickyActions />
      {dilepas.length > 0 && (
        <ul data-testid="ins-hold-released" className="mt-1.5 grid gap-0.5 text-fs-13">
          {dilepas.map(([oleh, alasan, nomor]) => <li key={`${oleh}|${alasan}`}><b>{nomor.join(", ")}</b> gagal, tahanannya sudah dilepas {oleh}{alasan ? `: ${alasan}` : ""}</li>)}
        </ul>
      )}
      {lines.some((l) => l.hold) && (
        <p data-testid="ins-hold-explainer" className="mt-1.5 text-fs-12 text-kn-text-2">
          {isRandom ? "Roll cek acak ditahan selama diperiksa. Saat SPK diputuskan, yang lulus dilepas dan yang ditolak tetap ditahan."
            : "Barang yang ditahan belum bisa ditaruh di rak sampai MD Quality atau manajer melepasnya dengan alasan."}
        </p>
      )}
    </Bagian>
  );
}
