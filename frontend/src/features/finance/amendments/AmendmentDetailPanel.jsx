/**
 * AmendmentDetailPanel — FASE G-1 · meninjau & memutus satu amandemen.
 *
 * Yang ditampilkan bukan sekadar "setuju / tolak", melainkan seluruh bahan
 * keputusan: perubahan baris demi baris, dampak rupiah & persen, cara penerapan,
 * AMBANG YANG BERLAKU SAAT USULAN DIBUAT (`policy_snapshot`) supaya keputusan bisa
 * diaudit ulang bertahun kemudian, serta jejak dokumen yang dihasilkan.
 *
 * Aturan yang di-mirror dari backend (bukan diakali di UI):
 *   · hanya status `pending_approval` yang bisa diputus (tidak ada putusan ganda);
 *   · peran pemutus harus sesuai `required_role` (admin selalu boleh);
 *   · bila kontrol ganda aktif, pengusul tidak boleh menyetujui usulannya sendiri.
 * UI menonaktifkan tombolnya lebih awal DAN menjelaskan alasannya — server tetap
 * menjadi penjaga terakhir.
 */
import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2, Loader2, Scale, ShieldAlert, UserCheck, XCircle,
} from "lucide-react";
import { formatCurrency } from "../../../utils/formatters";
import { can, roleLabel } from "../../../config/roles";
import { useCanDecideMap } from "../../../hooks/useCanDecide";
import DampakPerubahan from "../../orders/perubahan/DampakPerubahan";   // G6-B — dampak yang sama dengan yang dibaca pengusul
import { BuktiPermintaan } from "../../orders/perubahan/BuktiUnggah";
import { adalahPerubahan, daftarNama } from "../../orders/perubahan/perubahanApi";
import AmendmentChangeList from "./AmendmentChangeList";
import AmendmentImpactCard from "./AmendmentImpactCard";
import { amendmentDetail, angkaBerubah, approverLabel, decideAmendment, errText, statusMeta } from "./amendmentApi";
import { NoteNumber, NoteRecognitionHints, NoteStatusPill } from "./CreditNoteBadges";   // PK-32

// UAT 24 Okt (audit UI tahap 2) — G1-05: jejak dokumen dulu mencetak kode mentah (APPLIED_TO, AMENDS, sales_order).
const REL_LABEL = {
  applied_to: "Diterapkan ke", amends: "Mengoreksi", amended_by: "Dikoreksi oleh", issued: "Menerbitkan",
  issued_by: "Diterbitkan oleh", parent: "Berasal dari", child: "Menurunkan", corrects: "Mengoreksi",
  corrected_by: "Dikoreksi oleh", reverses: "Membalik", reversed_by: "Dibalik oleh", settles: "Melunasi",
  settled_by: "Dilunasi oleh", references: "Mengacu ke", referenced_by: "Diacu oleh", replaces: "Mengganti",
  replaced_by: "Diganti oleh", journal_of: "Jurnal atas", journaled_by: "Dijurnal di",
};
const DOC_TYPE_LABEL = {
  sales_order: "Pesanan Penjualan", doc_amendment: "Amandemen", credit_note: "Nota Kredit", debit_note: "Nota Debit",
  sales_credit_note: "Nota Kredit", sales_debit_note: "Nota Debit", invoice: "Faktur", ar_receipt: "Kwitansi",
  journal_entry: "Jurnal", purchase_order: "Pesanan Pembelian", vendor_bill: "Tagihan Supplier",
  sales_return: "Retur Penjualan", shipment: "Pengiriman", delivery: "Surat Jalan", payment_plan: "Rencana Pembayaran",
  cash_transaction: "Transaksi Kas", special_order: "Pesanan Khusus",
};
const humanCode = (v) => {
  const t = String(v || "").replace(/_/g, " ").trim().toLowerCase();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
};
/** Label relasi dokumen (dipakai juga rincian Kasus Keuangan — kode mentah `parent`/`settles` tidak tampil). */
export const relLabel = (v) => REL_LABEL[String(v || "").toLowerCase()] || humanCode(v);
const docTypeLabel = (v) => DOC_TYPE_LABEL[String(v || "").toLowerCase()] || humanCode(v);


// G2-C1 Fase 0 (audit 06 F7) — "boleh memutus?" ditanyakan ke server: Aturan Persetujuan jenis `amendment` pada nilai
// yang dinilai saat diusulkan (`approval_amount`, cadangan |dampak|) + kontrol dua orang `amandemen` atas pengusul.
const amdDecideParams = (amd) => (amd?.status !== "pending_approval" ? null : {
  docKind: "amendment", entityId: amd.entity_id,
  amount: amd.approval_amount ?? Math.abs(Number(amd.impact?.delta || 0)),
  kontrol: "amandemen", pengajuId: amd.proposed_by_id || "", nominal: Math.abs(Number(amd.impact?.delta || 0)),
});

function when(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" }); }
  catch { return iso; }
}

function PolicyRow({ label, value }) {
  return (
    <div className="flex items-start justify-between gap-2 text-[10.5px]">
      <span className="text-[#6B6B73]">{label}</span>
      <span className="text-right font-semibold tabular-nums text-[#3C3C43]">{value}</span>
    </div>
  );
}

export default function AmendmentDetailPanel({ amdId, currentUser, onDecided, onClose }) {
  const [amd, setAmd] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    if (!amdId) return;
    setLoading(true);
    try {
      setAmd(await amendmentDetail(amdId));
      setError("");
    } catch (e) {
      setError(errText(e, "Gagal memuat detail amandemen."));
    } finally {
      setLoading(false);
    }
  }, [amdId]);

  useEffect(() => { load(); setNote(""); }, [load]);
  const dec = useCanDecideMap(amd ? [amd] : [], amdDecideParams)[amd?.id];

  async function decide(action) {
    setBusy(action);
    setError("");
    try {
      const row = await decideAmendment(amd, action, note.trim());
      setAmd(row);
      onDecided?.(row);
    } catch (e) {
      setError(errText(e, "Keputusan gagal disimpan."));
      if (angkaBerubah(e)) await amendmentDetail(amdId).then(setAmd).catch(() => {});
    } finally {
      setBusy("");
    }
  }

  if (loading) {
    return (
      <aside className="section-card self-start" data-testid="amd-detail-loading">
        <div className="section-body py-10 text-center text-[12px] text-[#6B6B73]">
          <Loader2 size={16} className="mx-auto mb-2 animate-spin" /> Memuat amandemen…
        </div>
      </aside>
    );
  }
  if (!amd) {
    return (
      <aside className="section-card self-start" data-testid="amd-detail-error">
        <div className="section-body py-10 text-center text-[12px] text-[#A8221A]">{error || "Tidak ditemukan."}</div>
      </aside>
    );
  }

  const sm = statusMeta(amd.status);
  const policy = amd.policy_snapshot || {};
  const pending = amd.status === "pending_approval";
  const isProposer = !!currentUser?.id && currentUser.id === amd.proposed_by_id;
  // Sisir gerbang peran (2026-10-20): izin putus = approval_permission dokumen atau finance_amendment.approve
  // (= endpoint). G2-C1 Fase 0 (F7) — tanpa approval_permission, siapa yang memutus = jawaban server Aturan Persetujuan
  // (`dec.allowed`), bukan daftar nama peran; pengusul memutus sendiri = penilaian kontrol dua orang server
  // (`dec.kontrol`: izin putus sendiri / satu-satunya pemegang izin), cadangan `policy_snapshot.dual_control`.
  // G6-B — permintaan yang juga mengubah harga menuntut izin harga di samping izin memutus (sama dengan server).
  const permDecide = can(currentUser?.permissions, ...(amd.approval_permission || "finance_amendment.approve").split("."))
    && (!amd.extra_permission || can(currentUser?.permissions, ...amd.extra_permission.split(".")));
  const roleOk = !!amd.approval_permission || !!dec?.allowed;
  const dualBlocked = isProposer && (dec?.kontrol ? !!dec.kontrol.ditolak : !!policy.dual_control);
  const canDecide = pending && permDecide && roleOk && !dualBlocked;

  return (
    <aside className="section-card self-start" data-testid="amd-detail-panel">
      <div className="section-head">
        <div className="min-w-0">
          <p data-testid="amd-detail-number" className="text-[10px] font-bold uppercase tracking-wide text-[#0058CC]">
            {amd.number}
          </p>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
            <span data-testid="amd-detail-status" className="rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide"
              style={{ background: sm.bg, color: sm.fg }}>{sm.label}</span>
            <span className="text-[10.5px] text-[#6B6B73]">{amd.doc_number}</span>
          </div>
        </div>
        <button className="icon-button" data-testid="amd-detail-close" onClick={onClose}><XCircle size={14} /></button>
      </div>

      <div className="section-body space-y-3">
        {error && (
          <p data-testid="amd-detail-err" className="rounded border border-red-200 bg-red-50 px-2 py-1.5 text-[11px] text-red-700">
            {error}
          </p>
        )}

        <div>
          <p className="text-[10px] font-bold uppercase text-[#6B6B73]">Alasan</p>
          <p data-testid="amd-detail-reason" className="text-[12px] font-semibold text-[#1C1C1E]">{amd.reason_label}</p>
          {amd.note && <p data-testid="amd-detail-note" className="mt-0.5 text-[11px] italic text-[#4A4A52]">“{amd.note}”</p>}
          {amd.affects_master && (
            <p className="mt-1 rounded bg-[#FFF7EC] px-2 py-1 text-[10.5px] font-semibold text-[#9A5B00]">
              Alasan ini ditandai menyangkut data master.
            </p>
          )}
        </div>

        {adalahPerubahan(amd) ? <DampakPerubahan data={amd} testId="amd-detail-dampak" /> : (<>
          <AmendmentImpactCard data={amd} testId="amd-detail-impact" />
          <AmendmentChangeList changes={amd.changes || []} testId="amd-detail-changes" />
        </>)}

        <BuktiPermintaan amd={amd} testId="amd-detail-attachments" onBerubah={(attachments) => setAmd((kini) => ({ ...kini, attachments }))}
          bolehTambah={pending && can(currentUser?.permissions, "finance_amendment", "propose")} />

        {/* Ambang yang berlaku SAAT ITU — inti dari "keputusan bisa diaudit ulang" */}
        {/* G6-B — permintaan perubahan: siapa yang memutus sudah tampil di "Persetujuan", ambang lama tidak menentukan */}
        {!adalahPerubahan(amd) && <div data-testid="amd-detail-policy" className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2.5 space-y-1">
          <p className="flex items-center gap-1 text-[10px] font-bold uppercase text-[#6B6B73]">
            <Scale size={11} /> Ambang yang berlaku saat usulan dibuat
          </p>
          <PolicyRow label="Wajib disetujui di atas" value={formatCurrency(policy.approval_threshold_amount || 0)} />
          <PolicyRow label="Wajib disetujui di atas (%)" value={`${policy.approval_threshold_pct ?? 0}%`} />
          <PolicyRow label="Penyetuju standar" value={policy.approver_role ? approverLabel(policy.approver_role) : "—"} />
          <PolicyRow label="Naik ke admin di atas" value={formatCurrency(policy.admin_approval_above || 0)} />
          <PolicyRow label="Wajib penjelasan di atas" value={formatCurrency(policy.require_note_above || 0)} />
          <PolicyRow label="Kontrol ganda" value={policy.dual_control ? "Aktif" : "Nonaktif"} />
          <PolicyRow label="Dokumen terbit" value={policy.issued_doc_policy === "note_only" ? "Hanya lewat nota" : "Boleh dihitung ulang"} />
        </div>}

        {/* PK-32 — nota hasil amandemen: status seragam, lencana jurnal, bagian tertangguh / kelebihan bayar */}
        {(amd.notes || []).length > 0 && (
          <div data-testid="amd-detail-notes" className="rounded-md border border-kn-divider p-2 space-y-1.5">
            <p className="text-fs-12 font-bold uppercase text-kn-text-2">Nota hasil</p>
            {(amd.notes || []).map((n) => (
              <div key={n.id} className="space-y-0.5" data-testid={`amd-detail-note-${n.id}`}>
                <div className="flex flex-wrap items-center gap-1.5">
                  <NoteNumber note={n} className="text-fs-12" />
                  <NoteStatusPill note={n} />
                  <span className="text-fs-12 tabular-nums text-kn-text">{formatCurrency(n.gross_amount)}</span>
                </div>
                <NoteRecognitionHints note={n} />
              </div>
            ))}
          </div>
        )}

        {/* Jejak dua arah + dokumen hasil */}
        {(amd.refs || []).length > 0 && (
          <div data-testid="amd-detail-refs" className="rounded-md border border-[#EFF0F2] p-2 space-y-1">
            <p className="text-[10px] font-bold uppercase text-[#6B6B73]">Jejak dokumen</p>
            {(amd.refs || []).map((r, i) => (
              <p key={i} data-testid={`amd-detail-ref-${i}`} className="text-[10.5px] text-[#3C3C43]">
                <span className="rounded bg-[#EFF4FF] px-1 py-0.5 text-[9.5px] font-semibold text-[#0058CC]" title={r.rel}>{relLabel(r.rel)}</span>{" "}
                <b>{r.doc_number}</b> <span className="text-[#8E8E93]">({docTypeLabel(r.doc_type)})</span>
                {r.note ? ` · ${r.note}` : ""}
              </p>
            ))}
          </div>
        )}

        <div className="rounded-md border border-[#EFF0F2] p-2 space-y-0.5 text-[10.5px] text-[#6B6B73]">
          <p><UserCheck size={10} className="mr-1 inline text-[#0058CC]" />Diusulkan <b className="text-[#3C3C43]">{amd.proposed_by || "—"}</b> · {when(amd.proposed_at)}</p>
          {amd.decided_by && (
            <p data-testid="amd-detail-decider">Diputus <b className="text-[#3C3C43]">{amd.decided_by}</b> · {when(amd.decided_at)}</p>
          )}
          {amd.decision_note && <p className="italic">“{amd.decision_note}”</p>}
          {amd.applied_at && <p>Diterapkan {when(amd.applied_at)}</p>}
        </div>

        {/* Kotak keputusan */}
        {pending && (
          <div data-testid="amd-decision-box" className="rounded-md border border-[#FFE2B8] bg-[#FFF7EC] p-2.5 space-y-2">
            <p className="flex items-center gap-1 text-[10px] font-bold uppercase text-[#9A5B00]">
              <ShieldAlert size={11} /> Keputusan diperlukan ({daftarNama(amd.approvers) || (amd.approval_permission ? "Manajer / Admin / Finance" : approverLabel(amd.required_role))})
            </p>
            {dualBlocked && permDecide && (
              <p data-testid="amd-dual-control-warning" className="rounded bg-white px-2 py-1.5 text-[10.5px] text-[#9B1C1C]">
                Kontrol ganda aktif: Anda pengusul amandemen ini, jadi tidak boleh menyetujuinya sendiri.
                Minta rekan dengan wewenang yang sama untuk memutus.
              </p>
            )}
            {!dualBlocked && !roleOk && !amd.approval_permission && (
              <p data-testid="amd-role-warning" className="rounded bg-white px-2 py-1.5 text-[10.5px] text-[#9B1C1C]">
                {dec?.loading === false && dec?.message ? dec.message
                  : `Amandemen ini harus diputus oleh ${approverLabel(amd.required_role)}.`}
                {" "}Peran Anda: {roleLabel(currentUser?.role)}.
              </p>
            )}
            {!permDecide && (
              <p data-testid="amd-noperm-warning" className="rounded bg-white px-2 py-1.5 text-[10.5px] text-[#6B6B73]">
                Anda dapat memantau statusnya di sini, tetapi keputusan dilakukan oleh {daftarNama(amd.approvers) || "Manajer atau Admin"}.
              </p>
            )}
            {permDecide && <textarea data-testid="amd-decision-note" rows="2" value={note} onChange={(e) => setNote(e.target.value)}
              className="field" placeholder="Catatan keputusan (tersimpan permanen pada jejak audit)" />}
            {permDecide && <div className="flex gap-2">
              <button data-testid="amd-approve-btn" className="primary-button !py-1.5 flex-1 whitespace-nowrap" disabled={!canDecide || !!busy}
                onClick={() => decide("approve")}>
                <CheckCircle2 size={13} /> {busy === "approve" ? "Memproses…" : "Setujui & Terapkan"}
              </button>
              <button data-testid="amd-reject-btn" className="danger-button !py-1.5 flex-1 whitespace-nowrap" disabled={!canDecide || !!busy}
                onClick={() => decide("reject")}>
                <XCircle size={13} /> {busy === "reject" ? "Memproses…" : "Tolak"}
              </button>
            </div>}
          </div>
        )}
      </div>
    </aside>
  );
}
