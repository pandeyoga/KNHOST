/**
 * JournalDetailModal — rincian satu jurnal (diklik dari tab Jurnal di GeneralLedger).
 *
 * Fase 4 · R2 (L-03) — diekstrak dari `GeneralLedger.jsx`; `div fixed inset-0` buatan sendiri → `DetailModal`
 * framed (Esc lewat tumpukan lapisan, klik latar gestur utuh, layar penuh di HP).
 *  · "Anulir Jurnal" dulu langsung memanggil API tanpa bertanya → kini `askReason` (danger, alasan wajib — S4 / N5).
 *  · Galat anulir dulu dilempar ke bilah galat HALAMAN (di belakang pop-up, tak terlihat) → kini tampil di DALAM
 *    pop-up (`gl-journal-detail-error`).
 * Testid lama tetap: `gl-journal-detail`, `gl-journal-detail-close`, `gl-reverse-*`, `gl-print-*`, `gl-journal-void`,
 * `gl-journal-reverse`, `gl-journal-back-to-trace`.
 * PK-43 (UX-13, `02` L8) — bilah **Dokumen sumber** (`gl-journal-source`): `source_doc` dari `GET /gl/journal/{id}`
 * (dimuat sendiri bila baris daftar belum membawanya). Ada tautan → tombol **Buka Dokumen Sumber**
 * (`gl-journal-open-source`, `onOpenDocument(link)`); tanpa tautan → teks alasannya; jurnal tanpa sumber → tidak tampil.
 * G5-C (BK-1) — jurnal kas (`source_type` `cash_transaction`) dibuka dengan `currentUser` berizin `cash_voucher.view`:
 * cetak bukti kas lewat dokumen **Bukti Kas Keluar/Masuk** bernomor (registri PDF, `BuktiKasModal` — buka bukti kas
 * transaksinya atau buat bila belum ada; `gl-journal-bukti-kas`), menggantikan cetak cepat dari baris jurnal. Pemanggil tanpa
 * `currentUser` (Buku Besar) tetap memakai cetak cepat.
 */
import { useEffect, useState } from "react";
import { ArrowLeftRight, ExternalLink, FileStack, Printer, X } from "lucide-react";
import { AskKnButton } from "../../components/AskKnButton";
import axios, { API } from "../../services/apiClient";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import KNDatePicker from "../../components/KNDatePicker";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { printPaymentVoucher, printReceivedVoucher } from "../../utils/docPrint";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { openTrace } from "../documents/trace/traceDeepLink";
import { useAppNav } from "../../context/AppNavContext";
import { can } from "../../config/roles";
import BuktiKasModal from "./buktikas/BuktiKasModal";   // G5-C (BK-1)


/** PK-10 — sama dengan `gl_service.is_reversal_type`: jurnal penutup/pembalik tidak bisa dibalik lagi. */
export function isReversalType(sourceType) {
  const st = sourceType || "";
  return st === "closing" || st === "reversal" || st.endsWith("_reversal") || st.endsWith("_void");
}

/** PK-43 — kalimat bila dokumen sumber tidak bisa dibuka dari sini. */
export function sourceDocNote(doc) {
  if (!doc) return "";
  const nama = `${doc.label || "Dokumen"} ${doc.number || ""}`.trim();
  if (doc.link_hidden === "izin") return `${nama} — Anda belum punya akses untuk membukanya`;
  if (doc.link_hidden === "pt") return `${nama} — di luar PT Anda`;
  return `${nama} — belum bisa dibuka dari sini`;
}

export default function JournalDetailModal({ je, sourceMeta, entities = [], selectedEntity, onClose, onVoid, onReverse,
  onOpenDocument, currentUser = null }) {
  const nav = useAppNav();
  const openDoc = onOpenDocument || (nav.role ? nav.openDocument : null);   // cadangan: jalur navigasi bersama
  const [srcDoc, setSrcDoc] = useState(je.source_doc);
  useEffect(() => {
    if (je.source_doc !== undefined || !je.id) { setSrcDoc(je.source_doc ?? null); return undefined; }
    let alive = true;
    // Bilah sumber hanya pelengkap: galat apa pun (termasuk jawaban kosong) = tanpa bilah, rincian tetap tampil.
    Promise.resolve().then(() => axios.get(`${API}/gl/journal/${je.id}`))
      .then((r) => { if (alive) setSrcDoc(r?.data?.source_doc ?? null); })
      .catch(() => { if (alive) setSrcDoc(null); });
    return () => { alive = false; };
  }, [je.id, je.source_doc]);
  const [revOpen, setRevOpen] = useState(false);
  const [revDate, setRevDate] = useState(todayWib());
  const [revReason, setRevReason] = useState("");
  const [revBusy, setRevBusy] = useState(false);
  const [revErr, setRevErr] = useState("");
  const [voidBusy, setVoidBusy] = useState(false);
  const [err, setErr] = useState("");
  const sm = sourceMeta(je.source_type);
  const entId = je.entity_id || (selectedEntity && selectedEntity !== "all" ? selectedEntity : "");
  const ent = entities.find((e) => e.id === entId);
  const entityName = ent?.short_name || ent?.legal_name || "";
  // G1-26 — arah kas dari baris akun kas/bank (1-11xx): debit = kas masuk, kredit = kas keluar.
  const cashLines = (je.lines || []).filter((l) => String(l.account_code || "").startsWith("1-11"));
  const cashIn = cashLines.reduce((a, l) => a + Number(l.debit || 0), 0);
  const cashOut = cashLines.reduce((a, l) => a + Number(l.credit || 0), 0);
  const cashDir = cashIn > 0 && cashOut <= 0 ? "in" : cashOut > 0 && cashIn <= 0 ? "out" : "";
  // Jurnal tanpa baris kas/bank (mis. pendapatan, HPP, penyesuaian) tidak punya bukti kas — tombol disembunyikan.
  const adaKas = cashLines.length > 0;
  // G5-C (BK-1) — jurnal satu transaksi kas: bukti kas bernomor dari registri (bukan cetak cepat) bila izinnya ada.
  const buktiRegistri = !!currentUser && je.source_type === "cash_transaction" && !!je.source_id
    && can(currentUser.permissions, "cash_voucher", "view");
  const [buktiBuka, setBuktiBuka] = useState(false);

  // S4 (pelatihan 18 Nov, standar N5) — pembatalan meminta alasan dan menyebut nominal & PT. Dulu hanya "Ya/Batal":
  // jurnal hilang dari buku besar tanpa alasan tercatat (Balik Jurnal sudah wajib alasan).
  const doVoid = async () => {
    const reason = await askReason({
      title: `Anulir jurnal ${je.number}?`,
      message: `Jurnal manual ${formatCurrency(je.total_debit)}${entityName ? ` di buku ${entityName}` : ""} ditandai Anulir dan `
        + "tidak lagi dihitung di buku besar (tanpa jurnal pembalik). Untuk jurnal yang sudah dibaca di laporan, pakai Balik Jurnal.",
      reasonLabel: "Alasan anulir",
      reasonPlaceholder: "Contoh: salah ketik nominal, dicatat ulang",
      confirmLabel: "Anulir Jurnal",
      danger: true,
      testId: "gl-void-confirm",
    });
    if (reason == null) return;   // batal di dialog
    setVoidBusy(true); setErr("");
    try { await onVoid(je, reason); } catch (e) { setErr(apiErrorText(e, "Gagal void jurnal.")); } finally { setVoidBusy(false); }
  };

  return (
    <DetailModal open onClose={onClose} framed showClose={false} size="md" label={`Jurnal ${je.number}`}
      testId="gl-journal-detail">
      <div className="sticky -top-4 z-10 -mx-4 -mt-4 mb-3 flex items-center gap-2 border-b border-kn-divider bg-white px-4 py-3">
        <FileStack size={16} className="shrink-0 text-kn-action" />
        <h3 className="min-w-0 font-bold text-fs-14">Jurnal <span className="font-mono tabular-nums text-kn-text-2">{je.number}</span></h3>
        <span className={`text-fs-12 font-bold rounded px-1.5 py-0.5 ${sm.tone}`}>{sm.label}</span>
        <button type="button" data-testid="gl-journal-detail-close" className="icon-button ml-auto" onClick={onClose} aria-label="Tutup"><X size={15} /></button>
      </div>

      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="gl-journal-detail-error" />
      <div className="mb-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-fs-12 text-kn-text-2">
        <span className="min-w-0">{formatDate(je.date)} · {je.description}</span>
        <span>oleh {je.created_by}</span>
      </div>
      {srcDoc && (
        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-12"
          data-testid="gl-journal-source">
          <span className="text-kn-text-2">Dokumen sumber</span>
          {srcDoc.link && openDoc ? (
            <>
              <b className="text-kn-text">{srcDoc.label} {srcDoc.number}</b>
              <button type="button" data-testid="gl-journal-open-source" className="secondary-button btn-sm ml-auto whitespace-nowrap"
                onClick={() => { onClose(); openDoc({ ...srcDoc.link, number: srcDoc.number }); }}>
                <ExternalLink size={13} aria-hidden="true" /> Buka Dokumen Sumber
              </button>
            </>
          ) : (
            <span className="text-kn-text" data-testid="gl-journal-source-note">{sourceDocNote(srcDoc)}</span>
          )}
        </div>
      )}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Akun</th>
              <th className="text-right">Debit</th>
              <th className="text-right">Kredit</th>
            </tr>
          </thead>
          <tbody>
            {(je.lines || []).map((l, i) => (
              <tr key={i}>
                <td><span className="font-mono text-fs-12 text-kn-text-2">{l.account_code}</span> {l.account_name}{l.description ? <span className="block text-fs-12 text-kn-text-2">{l.description}</span> : null}</td>
                <td className="text-right tabular-nums">{l.debit > 0 ? formatCurrency(l.debit) : "—"}</td>
                <td className="text-right tabular-nums">{l.credit > 0 ? formatCurrency(l.credit) : "—"}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="font-bold">
              <td className="text-right text-fs-12">Total</td>
              <td className="text-right tabular-nums">{formatCurrency(je.total_debit)}</td>
              <td className="text-right tabular-nums">{formatCurrency(je.total_credit)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      {(je.reversed_by_entry_id || je.reversed) && (
        <p data-testid="gl-journal-reversed-note" className="mt-2 text-fs-12 font-semibold text-kn-action">
          Sudah dibalik oleh {je.reversed_by_entry_number || je.reversed_by_entry_id || je.reversal_id}{je.reversal_reason ? ` · ${je.reversal_reason}` : ""}</p>)}
      {je.status === "void" && (
        <p data-testid="gl-journal-void-note" className="mt-2 text-fs-12 font-semibold text-kn-danger-text">
          Dianulir{je.voided_by ? ` oleh ${je.voided_by}` : ""}{je.voided_at ? ` · ${formatDate(je.voided_at)}` : ""}{je.void_reason ? ` · ${je.void_reason}` : ""}</p>)}
      {je.ref?.reverses_entry_number && (
        <p data-testid="gl-journal-reverses-note" className="mt-2 text-fs-12 font-semibold text-kn-action">
          Jurnal pembalik atas {je.ref.reverses_entry_number}{je.ref.reason ? ` · ${je.ref.reason}` : ""}</p>)}
      {revOpen && (
        <div data-testid="gl-reverse-form" className="mt-3 grid gap-2 rounded-lg border border-kn-divider bg-kn-action-soft p-3 text-fs-12">
          <p className="font-bold">Jurnal pembalik (debit ↔ kredit) — tanggal wajib di periode terbuka; jurnal asli tidak diubah.</p>
          <KNDatePicker data-testid="gl-reverse-date" clearable={false} value={revDate} onChange={setRevDate} />
          <textarea data-testid="gl-reverse-reason" className="field" rows={2} placeholder="Alasan pembalikan (wajib, minimal 5 huruf)"
            value={revReason} onChange={(e) => setRevReason(e.target.value)} />
          {revErr && <ErrorNotice message={revErr} onDismiss={() => setRevErr("")} testId="gl-reverse-error" />}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="secondary-button" onClick={() => setRevOpen(false)}>Batal</button>
            <button type="button" data-testid="gl-reverse-submit" className="primary-button"
              disabled={revBusy || !revDate || revReason.trim().length < 5 /* K-14 — seragam 5 huruf */}
              onClick={async () => {
                setRevBusy(true); setRevErr("");
                try { await onReverse(je, revDate, revReason); } catch (e) { setRevErr(apiErrorText(e, "Gagal membalik jurnal.")); } finally { setRevBusy(false); }
              }}>Buat Jurnal Pembalik</button>
          </div>
        </div>)}

      <div className="sticky -bottom-4 z-10 -mx-4 -mb-4 mt-4 flex flex-wrap justify-end gap-2 border-t border-kn-divider bg-kn-neutral-soft px-4 py-3">
        {je._from_trace?.docId && (
          <button type="button" data-testid="gl-journal-back-to-trace" className="secondary-button mr-auto"
            onClick={() => { onClose(); openTrace(je._from_trace); }}>
            <ArrowLeftRight size={13} /> Kembali ke Jejak {je._from_trace.number || ""}
          </button>
        )}
        {/* G1-26 — hanya bukti kas yang sesuai arah kas jurnal ini (dulu "Payment Voucher" & "Received Voucher"
            selalu tampil berdua, juga untuk jurnal kas masuk). Arah tak jelas → keduanya; tanpa baris kas → tidak ada. */}
        {buktiRegistri && (
          <button type="button" data-testid="gl-journal-bukti-kas" className="secondary-button" onClick={() => setBuktiBuka(true)}>
            <Printer size={13} aria-hidden="true" /> {cashDir === "in" ? "Bukti Kas Masuk" : "Bukti Kas Keluar"}</button>
        )}
        {!buktiRegistri && adaKas && cashDir !== "in" && (
          <button type="button" data-testid="gl-print-payment-voucher" className="secondary-button" onClick={() => printPaymentVoucher(je, entityName)}><Printer size={13} /> Bukti Kas Keluar</button>
        )}
        {!buktiRegistri && adaKas && cashDir !== "out" && (
          <button type="button" data-testid="gl-print-received-voucher" className="secondary-button" onClick={() => printReceivedVoucher(je, entityName)}><Printer size={13} /> Bukti Kas Masuk</button>
        )}
        {/* Uji S4 (18 Nov): jurnal yang sudah dibalik tidak bisa dianulir (server menolak "sudah/sedang dibalik") — dulu
            tombolnya tetap tampil lalu ditolak sesudah diklik. */}
        {je.source_type === "manual" && je.status !== "void" && !je.reversed_by_entry_id && !je.reversed && onVoid && (
          <button type="button" data-testid="gl-journal-void" className="secondary-button !text-kn-danger-text" disabled={voidBusy} onClick={doVoid}>Anulir Jurnal</button>
        )}
        {je.status !== "void" && !je.reversed_by_entry_id && !je.reversed && !isReversalType(je.source_type) && onReverse && (
          <button type="button" data-testid="gl-journal-reverse" className="secondary-button" onClick={() => setRevOpen(true)}>Balik Jurnal</button>
        )}
        {/* AG-T3 — "Tanya soal layar ini" (Asisten Keuangan; tampil menurut izin, bukan nama peran). */}
        <AskKnButton type="journal_entry" id={je.id} label={je.number} buttonLabel="Tanya soal layar ini" />
        <button type="button" className="primary-button" onClick={onClose}>Tutup</button>
      </div>
      {buktiBuka && (
        <BuktiKasModal cashId={je.source_id} currentUser={currentUser} entities={entities} onClose={() => setBuktiBuka(false)} />
      )}
    </DetailModal>
  );
}
