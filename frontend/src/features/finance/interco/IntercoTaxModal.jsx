/**
 * FASE G-6b — Modal **FAKTUR PAJAK INTERNAL** untuk transaksi antar-PT ber-PPN.
 *
 * Kenapa layar ini ada: PPN antar-PT sudah benar di jurnal, tetapi tiap PT tetap
 * butuh DOKUMEN pajaknya sendiri (keluaran di penjual, masukan di pembeli) supaya
 * rekap PPN kurang/lebih bayar di Pusat Pajak jujur. Modal ini menampilkan angka
 * bersih (sesudah retur), alasan bila tombol belum boleh ditekan, dan jalur
 * **Faktur Pengganti** ketika angkanya berubah — dokumen terbit tidak pernah diedit.
 *
 * Fase 3 · P4 (L-03) — overlay `fixed inset-0` buatan sendiri → `FormModal` baku; tombol hitam → `primary-button`
 * (pembatalan = `danger-button`), tombol lain `secondary-button`. Isian & aksi tidak berubah.
 */
import { useCallback, useEffect, useState } from "react";
import { Receipt, FileCheck2, AlertTriangle, RefreshCw, Ban } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { fmtDate } from "./intercoApi";

export default function IntercoTaxModal({ doc, onClose, onDone }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  // PK-12 — `sending` hanya selama aksi tulis menunggu jawaban: tombol Tutup / Esc / klik latar ikut mati (memuat
  // data tidak mengunci tombol Tutup).
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState("");
  const [nsfp, setNsfp] = useState("");
  const [reason, setReason] = useState("");
  const [mode, setMode] = useState("");   // "" | "replace" | "cancel"
  // PK-12 — satu Idempotency-Key per niat, satu instans per aksi: terbit / ganti / batal faktur pajak internal.
  const issueIntent = useIntentKey("ic-fp");
  const replaceIntent = useIntentKey("ic-fp-ganti");
  const cancelIntent = useIntentKey("ic-fp-batal");

  const load = useCallback(async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.get(`${API}/interco/transactions/${doc.id}/tax-invoice`);
      setState(r.data);
    } catch (e) { setErr(apiErrorText(e)); }
    finally { setBusy(false); }
  }, [doc.id]);

  useEffect(() => { load(); }, [load]);

  /** Kirim aksi faktur pajak internal.
   *
   * Path ditulis LITERAL per aksi (bukan `...tax-invoice${path}`) supaya gate
   * `verify_api_contract` CHECK B bisa mencocokkannya ke route backend — path
   * dinamis membuat kontrak FE↔BE tidak bisa diverifikasi otomatis.
   * PK-12: dikirim lewat `moneyPost` ber-Idempotency-Key (CHECK B saat ini hanya membaca `axios.*`).
   */
  const act = async (action, body) => {
    setBusy(true); setSending(true); setErr("");
    const base = `${API}/interco/transactions/${doc.id}`;
    const isi = { id: doc.id, aksi: action || "issue", ...body };
    try {
      if (action === "replace") await replaceIntent.send(isi, (k) => moneyPost(`${base}/tax-invoice/replace`, body, k));
      else if (action === "cancel") await cancelIntent.send(isi, (k) => moneyPost(`${base}/tax-invoice/cancel`, body, k));
      else await issueIntent.send(isi, (k) => moneyPost(`${base}/tax-invoice`, body, k));
      setSending(false);
      setMode(""); setReason("");
      await load();
      onDone?.();
    } catch (e) { setErr(apiErrorText(e)); }
    finally { setBusy(false); setSending(false); }
  };

  const out = state?.out;
  const inn = state?.in;

  const subtitle = `${doc.number} · ${state?.seller_entity_name || "…"} → ${state?.buyer_entity_name || "…"}`
    + (state?.tax_apply ? ` · PPN ${formatDecimal(state.tax_rate)}%` : " · tanpa PPN");

  return (
    <FormModal open onClose={onClose} icon={Receipt} testId="interco-tax-modal" busy={sending}
      title="Faktur Pajak Internal" subtitle={subtitle}
      footer={(
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button type="button" onClick={onClose} data-testid="interco-tax-cancel-btn" className="secondary-button"
            disabled={sending}>
            Tutup
          </button>
          {out && !mode && (
            <>
              <button type="button" onClick={() => setMode("cancel")} disabled={busy}
                      data-testid="interco-tax-open-cancel"
                      className="secondary-button text-kn-danger-text">
                <Ban size={14} /> Batalkan Faktur
              </button>
              <button type="button" onClick={() => setMode("replace")} disabled={busy}
                      data-testid="interco-tax-open-replace"
                      className="secondary-button">
                <RefreshCw size={14} /> Faktur Pengganti
              </button>
            </>
          )}
          {mode && (
            <button
              type="button"
              onClick={() => act(mode === "replace" ? "replace" : "cancel", { reason })}
              disabled={busy || reason.trim().length < 5}
              data-testid="interco-tax-confirm-reason"
              className={mode === "replace" ? "primary-button" : "danger-button"}>
              {busy ? "Memproses…" : mode === "replace" ? "Terbitkan Pengganti" : "Batalkan Faktur"}
            </button>
          )}
          {state?.can_issue && !mode && (
            <button type="button" onClick={() => act("", { nsfp, kode_transaksi: "01" })} disabled={busy}
                    data-testid="interco-tax-issue-btn"
                    className="primary-button">
              <FileCheck2 size={14} /> {busy ? "Menerbitkan…" : "Terbitkan Faktur Pajak"}
            </button>
          )}
        </div>
      )}>
      <div className="space-y-4">
        {err && <ErrorNotice message={err} onDismiss={() => setErr("")} />}

        <div className="grid gap-3 sm:grid-cols-3">
          <Box label="DPP bersih" value={formatCurrency(state?.net_dpp || 0)} testid="interco-tax-dpp" />
          <Box label="PPN bersih" value={formatCurrency(state?.net_ppn || 0)} testid="interco-tax-ppn" />
          <Box label="Total" value={formatCurrency(state?.net_total || 0)} testid="interco-tax-total" />
        </div>

        {state?.blocked_reason && (
          <div className="flex items-start gap-2 rounded-lg bg-kn-warning-soft px-3 py-2.5 text-fs-13 text-kn-warning-text"
               data-testid="interco-tax-blocked">
            <AlertTriangle size={15} className="mt-0.5 shrink-0" />
            <span>{state.blocked_reason}</span>
          </div>
        )}

        {state?.needs_replacement && (
          <div className="flex items-start gap-2 rounded-lg bg-kn-danger-soft px-3 py-2.5 text-fs-13 text-kn-danger-text"
               data-testid="interco-tax-needs-replacement">
            <AlertTriangle size={15} className="mt-0.5 shrink-0" />
            <span>
              Angka faktur yang sudah terbit <b>tidak lagi sama</b> dengan nilai bersih
              transaksi (ada retur sesudah faktur terbit). Terbitkan <b>Faktur Pengganti</b>
              {" "}— dokumen pajak yang sudah terbit tidak boleh diubah diam-diam.
            </span>
          </div>
        )}

        {(out || inn) && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3" data-testid="interco-tax-docs">
            <FakturCard title="Faktur Pajak Keluaran (penjual)" doc={out}
                        testid="interco-tax-out" />
            <FakturCard title="Faktur Pajak Masukan (pembeli)" doc={inn}
                        testid="interco-tax-in" />
          </div>
        )}

        {!out && !state?.blocked_reason && (
          <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-3 space-y-2">
            <label className="block text-fs-12 font-medium text-kn-neutral">
              NSFP resmi DJP (opsional — boleh diisi menyusul)
            </label>
            <input
              value={nsfp}
              onChange={(e) => setNsfp(e.target.value)}
              placeholder="mis. 010.000-26.00000001"
              data-testid="interco-tax-nsfp-input"
              className="w-full rounded-lg border border-kn-divider bg-white px-3 py-2 text-fs-13 text-kn-text"
            />
            <p className="text-fs-12 text-kn-text-2">
              Tanpa NSFP, faktur tetap terbit dengan nomor internal — nomor seri resmi
              bisa ditambahkan setelah alokasi dari Coretax/e-Faktur.
            </p>
          </div>
        )}

        {mode && (
          <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-3 space-y-2">
            <label className="block text-fs-12 font-medium text-kn-neutral">
              Alasan {mode === "replace" ? "penggantian" : "pembatalan"} (wajib, minimal 5 huruf)
            </label>
            <textarea
              value={reason} rows={2}
              onChange={(e) => setReason(e.target.value)}
              data-testid="interco-tax-reason-input"
              className="w-full rounded-lg border border-kn-divider bg-white px-3 py-2 text-fs-13 text-kn-text"
              placeholder="mis. ada retur sebagian sesudah faktur terbit"
            />
          </div>
        )}
      </div>
    </FormModal>
  );
}

function Box({ label, value, testid }) {
  return (
    <div className="rounded-lg border border-kn-divider bg-white p-3" data-testid={testid}>
      <div className="text-fs-12 text-kn-text-2">{label}</div>
      <div className="mt-1 text-fs-16 font-semibold text-kn-text tabular-nums">{value}</div>
    </div>
  );
}

function FakturCard({ title, doc, testid }) {
  const STATUS_ID = {
    normal: "Normal", pengganti: "Pengganti", batal: "Dibatalkan",
    recorded: "Tercatat", cancelled: "Dibatalkan",
  };
  return (
    <div className="rounded-lg border border-kn-divider bg-white overflow-hidden" data-testid={testid}>
      <div className="px-3 py-2 bg-kn-neutral-soft text-fs-12 font-medium text-kn-neutral">{title}</div>
      <div className="p-3 space-y-1 text-fs-13">
        {doc ? (
          <>
            <div className="font-semibold text-kn-text">{doc.number}</div>
            <div className="text-kn-text-2">Tanggal {fmtDate(doc.faktur_date)}</div>
            <div className="text-kn-text-2">
              DPP {formatCurrency(doc.dpp)} · PPN {formatCurrency(doc.ppn_amount)}
            </div>
            <div className="text-kn-text-2">NSFP: {doc.nsfp || "belum diisi"}</div>
            <span className="inline-flex mt-1 px-2 py-0.5 rounded text-fs-12 bg-kn-action-soft text-kn-action">
              {STATUS_ID[doc.status] || doc.status}
            </span>
          </>
        ) : (
          <span className="text-kn-text-2">Belum diterbitkan.</span>
        )}
      </div>
    </div>
  );
}
