import { apiErrorText } from "../../utils/apiError";
import { useState } from "react";
import { API } from "../../services/apiClient";
import {
  CheckCircle2, XCircle, Send, Banknote, Printer, Pencil,
  FileText, Clock, Building2, ReceiptText, Ban,
} from "lucide-react";
import { formatCurrency, formatDate } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import {
  CA_STATUS, StatusPill, TenggatBadge, fmtDate, namaPemegang, pemegangTeks, printCashAdvance, printTandaTerima,
} from "./pettyCashShared";
import { can } from "../../config/roles";
import { useCanDecideMap } from "../../hooks/useCanDecide";   // KP-T4
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { usePaymentMethods } from "../../config/paymentMethods";   // PM-T1 — label cara bayar dari daftar induk
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason, cashAccountLabel } from "../../components/CashAccountField";   // PK-20
import { confirmMoney } from "../../utils/moneyConfirm";   // PK-24 — konfirmasi cairkan menyebut nominal & PT
import { askReason } from "../../services/confirmService";   // Kas & Bank 4 — Batalkan PD beralasan

/**
 * CashAdvanceDetail — Detail Form PD: ringkasan, rincian, timeline approval,
 * dan aksi state-machine (submit → approve/reject berjenjang → disburse) + cetak.
 *
 * Fase 3 · P4 (L-03) — isi pop-up rincian: Kas Kecil (`PettyCashView`, MN-T2; dulu CashAdvancesView) membungkusnya dengan DetailModal framed (× di pojok
 * menggantikan tombol "Kembali"). Dialog "Cairkan" (`.modal-card` buatan sendiri) → FormModal.
 *
 * Kas & Bank 4 (C7, §5.1, §5.2, §7.9.3–4) — bidang turunan server (`GET /cash-advances/{id}`):
 *  · **Ajukan** mati bila `bisa_ajukan` false, dengan kalimat server `alasan_ajukan` di bawahnya (pemegang masih memegang
 *    PD terbuka sebanyak batas PT); bidang tidak ada (jawaban aksi / dokumen lama) → hidup, server tetap menjaga (409).
 *  · **Batalkan PD** (PD belum cair: draf, ditolak, dalam persetujuan, disetujui) oleh pembuat PD ber-izin buat atau
 *    pemegang izin tolak — sama dengan pintu server; alasan wajib (`askReason`), satu POST …/cancel ber-Idempotency-Key.
 *  · Ringkasan: **Pemegang uang** (karyawan HR atau pembuat), **Tenggat LPJ** (tanggal + lencana, atau "LPJ sudah
 *    diajukan"), alasan batal. Cairkan & Tanda Terima menyebut pemegang uang (orang yang memegang uangnya).
 */
// Kas & Bank 4 — PD belum cair yang boleh dibatalkan (server `_status_bisa_batal`).
const STATUS_BISA_BATAL = ["draft", "rejected", "pending_atasan", "pending_pimpinan", "pending_finance", "approved"];
// KP-T4 — status uang muka → nomor jenjang Aturan Persetujuan (`approval_kinds` `level_status`).
const CA_LEVEL = { pending_atasan: 1, pending_pimpinan: 2, pending_finance: 3 };
const caDecideParams = (ca) => (CA_LEVEL[ca.status]
  ? { docKind: "cash_advance", entityId: ca.entity_id, amount: ca.total_amount || 0, level: CA_LEVEL[ca.status] } : null);

export default function CashAdvanceDetail({ ca, currentUser, entities, onEdit, onChanged, flash }) {
  const [busy, setBusy] = useState(false);
  const payMethods = usePaymentMethods("keluar", ca?.entity_id);
  const [err, setErr] = useState("");
  const [reject, setReject] = useState(false);
  const [disburse, setDisburse] = useState(false);
  const [cashType, setCashType] = useState("kas_kecil");
  const [accountId, setAccountId] = useState("");   // PK-20 — rekening sumber pencairan (wajib)
  const [accState, setAccState] = useState("memuat");
  const [account, setAccount] = useState(null);
  // PK-12 — satu kunci idempotensi per aksi (ajukan / setujui / tolak / cairkan).
  const intents = {
    submit: useIntentKey("cas"), approve: useIntentKey("caa"),
    reject: useIntentKey("car"), disburse: useIntentKey("cad"),
    cancel: useIntentKey("cax"),   // Kas & Bank 4 — Batalkan PD
  };

  const entityName = entities.find((e) => e.id === ca.entity_id)?.short_name
    || entities.find((e) => e.id === ca.entity_id)?.legal_name || ca.entity_id;

  const isPending = Object.prototype.hasOwnProperty.call(CA_LEVEL, ca.status);
  // KP-T4 — tahap boleh diputus = jawaban server (izin + Aturan Persetujuan jenjang ini); dulu daftar peran per tahap
  // ditulis di layar. Bila tidak boleh, tombol tampil mati dengan petunjuk dari server.
  const dec = useCanDecideMap([ca], caDecideParams)[ca.id];
  const stageOk = isPending && !!dec?.allowed;
  const canApproveStage = stageOk && can(currentUser?.permissions, "cash_advance", "approve");
  const canRejectStage = stageOk && can(currentUser?.permissions, "cash_advance", "reject");
  const stageHint = isPending && dec && !dec.allowed && can(currentUser?.permissions, "cash_advance", "approve")
    ? dec.message : "";
  const canEdit = ["draft", "rejected"].includes(ca.status) && can(currentUser?.permissions, "cash_advance", "update");
  const canSubmit = ["draft", "rejected"].includes(ca.status) && can(currentUser?.permissions, "cash_advance", "submit");
  const canDisburse = ca.status === "approved" && can(currentUser?.permissions, "cash_advance", "disburse");
  // Kas & Bank 4 — Ajukan tertahan batas PD terbuka (kalimat server); Batalkan = pembuat ber-izin buat / izin tolak.
  const tertahan = canSubmit && ca.bisa_ajukan === false;
  const isCreator = ca.created_by_id ? ca.created_by_id === currentUser?.id : ca.created_by === currentUser?.name;
  const canCancel = STATUS_BISA_BATAL.includes(ca.status) && (can(currentUser?.permissions, "cash_advance", "reject")
    || (isCreator && can(currentUser?.permissions, "cash_advance", "create")));
  const pemegangNama = namaPemegang(ca);

  async function act(path, body, okMsg) {
    setBusy(true); setErr("");
    try {
      const b = body || {};
      const res = await intents[path].send({ id: ca.id, aksi: path, ...b },
        (k) => moneyPost(`${API}/cash-advances/${ca.id}/${path}`, b, k));
      flash(okMsg);
      onChanged(res.data);
    } catch (e) {
      setErr(apiErrorText(e, "Aksi gagal."));
    } finally { setBusy(false); }
  }

  async function batalkan() {
    const alasan = await askReason({
      title: `Batalkan ${ca.number}?`, danger: true, confirmLabel: "Batalkan PD", reasonLabel: "Alasan pembatalan",
      message: "PD yang dibatalkan tidak bisa diajukan atau dicairkan lagi, dan tidak lagi dihitung sebagai uang muka "
        + `terbuka ${pemegangNama || "pemegangnya"}.`,
      testId: "ca-cancel-confirm",
    });
    if (alasan === null) return;
    await act("cancel", { alasan }, `${ca.number} dibatalkan.`);
  }

  return (
    <div data-testid="ca-detail" className="grid gap-4">
      {/* Header */}
      <section className="section-card">
        <div className="section-head">
          <div className="flex items-center gap-2 min-w-0">
            <FileText size={15} className="text-[#0058CC]" />
            <h2 data-testid="ca-detail-number">{ca.number}</h2>
            <StatusPill status={ca.status} testId="ca-detail-status" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button data-testid="ca-print" className="btn-secondary btn-xs" onClick={() => printCashAdvance(ca, entityName)}><Printer size={13} /> Cetak PD</button>
            {ca.status === "disbursed" || ca.status === "settled" ? (
              <button data-testid="ca-print-tt" className="btn-secondary btn-xs" onClick={() => printTandaTerima({
                dari: entityName, nama: pemegangNama, berupa: "Uang Tunai (Pencairan PD)",
                jumlah: ca.total_amount, keterangan: `${ca.number} — ${ca.kegiatan || ""}`, entityName,
              })}><ReceiptText size={13} /> Tanda Terima</button>
            ) : null}
            {canEdit && <button data-testid="ca-edit" className="btn-secondary btn-xs" onClick={() => onEdit(ca)}><Pencil size={13} /> Ubah</button>}
            {canSubmit && <button data-testid="ca-submit-btn" className="btn-primary btn-xs" onClick={() => act("submit", {}, `${ca.number} diajukan untuk persetujuan.`)}
              disabled={busy || tertahan} aria-describedby={tertahan ? "ca-submit-reason" : undefined}><Send size={13} /> Ajukan</button>}
            {(canApproveStage || canRejectStage) && <>
              {canApproveStage && <button data-testid="ca-approve-btn" className="btn-primary btn-xs" onClick={() => act("approve", { note: "" }, `${ca.number} disetujui tahap ini.`)} disabled={busy}><CheckCircle2 size={13} /> Setujui</button>}
              {canRejectStage && <button data-testid="ca-reject-btn" className="btn-danger btn-xs" onClick={() => setReject(true)} disabled={busy}><XCircle size={13} /> Tolak</button>}
            </>}
            {stageHint && <button type="button" data-testid="ca-approve-btn-locked" className="btn-primary btn-xs" disabled
              title={stageHint}><CheckCircle2 size={13} /> Setujui</button>}
            {canDisburse && <button data-testid="ca-disburse-btn" className="btn-primary btn-xs" onClick={() => setDisburse(true)} disabled={busy}><Banknote size={13} /> Cairkan</button>}
            {canCancel && <button type="button" data-testid="ca-cancel-btn" className="btn-secondary btn-xs" onClick={batalkan} disabled={busy}><Ban size={13} /> Batalkan PD</button>}
          </div>
        </div>
        {tertahan && <p id="ca-submit-reason" className="text-fs-12 text-kn-text-2 mx-3 mb-2" data-testid="ca-submit-reason">{ca.alasan_ajukan}</p>}
        {stageHint && <p className="text-fs-12 text-kn-text-2 mx-3 mb-2" data-testid="ca-decide-hint">{stageHint}</p>}
        {err && <div className="notice-bar danger mx-3 mb-3" data-testid="ca-detail-error"><span>{err}</span><button onClick={() => setErr("")}>×</button></div>}
        {busy && <div data-testid="ca-detail-loading" className="mx-3 mb-2 h-1 rounded bg-[#E7F0FF] overflow-hidden"><div className="h-full w-1/3 bg-[#0058CC] animate-pulse" /></div>}

        <div className="section-body grid gap-4">
          {/* Meta */}
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-[12px]">
            <Meta icon={Building2} k="Entitas" v={entityName} />
            <Meta k="Divisi" v={ca.divisi || "—"} />
            <Meta k="Tanggal" v={fmtDate(ca.tanggal_pengajuan)} />
            <Meta k="Kegiatan" v={ca.kegiatan || "—"} />
            <Meta k="Periode" v={`${fmtDate(ca.period_from)} — ${fmtDate(ca.period_to)}`} />
            <Meta k="Cara bayar" v={ca.payment_method === "transfer" ? `${payMethods.labelOf("transfer")} · ${ca.bank_detail?.bank || ""} ${ca.bank_detail?.no_account || ""}` : payMethods.labelOf(ca.payment_method || "cash")} />
            <Meta k="Pemegang uang" v={pemegangTeks(ca)} testId="ca-detail-pemegang" />
            <Meta k="Dibuat oleh" v={ca.created_by || "—"} />
            {ca.lpj_jatuh_tempo && (
              <Meta k="Tenggat LPJ" testId="ca-detail-tenggat" v={(
                <span className="inline-flex flex-wrap items-center gap-1.5">
                  {formatDate(ca.lpj_jatuh_tempo)}
                  {ca.tenggat_status === "terpenuhi"
                    ? <span className="font-normal text-kn-text-2">· LPJ sudah diajukan</span>
                    : <TenggatBadge row={ca} testId="ca-detail-tenggat-badge" />}
                </span>)} />
            )}
            {ca.disbursement && <Meta k="Kas Keluar" v={`${ca.disbursement.cash_txn_number} · ${ca.disbursement.cash_type === "kas_besar" ? "Kas Besar" : "Kas Kecil"}`} />}
            {ca.rejected_reason && <Meta k="Alasan Tolak" v={ca.rejected_reason} danger />}
            {ca.status === "cancelled" && (
              <Meta k="Dibatalkan" testId="ca-detail-cancelled" danger
                v={`${ca.cancelled_reason || "—"}${ca.cancelled_by ? ` · oleh ${ca.cancelled_by}` : ""}`} />
            )}
          </div>

          {/* Lines */}
          <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
            <div className="grid grid-cols-[1.6fr_90px_100px_130px_130px] bg-[#FAFBFC] px-3 py-1.5 text-[10px] font-bold uppercase text-[#6B6B73]">
              <span>Uraian</span><span className="text-right">Qty</span><span>Satuan</span><span className="text-right">Harga</span><span className="text-right">Jumlah</span>
            </div>
            {(ca.lines || []).map((l, i) => (
              <div key={i} className="grid grid-cols-[1.6fr_90px_100px_130px_130px] items-center px-3 py-2 border-t border-[#F4F5F7] text-[12px]">
                <div className="min-w-0"><p className="font-semibold truncate">{l.description || "—"}</p>{l.catatan && <p className="text-[10.5px] text-[#9A9BA3] truncate">{l.catatan}</p>}</div>
                <span className="text-right tabular-nums">{l.qty}</span>
                <span className="capitalize">{l.satuan}</span>
                <span className="text-right tabular-nums">{formatCurrency(l.unit_price)}</span>
                <span className="text-right tabular-nums font-semibold">{formatCurrency(l.amount)}</span>
              </div>
            ))}
            {(ca.lines || []).length === 0 && (
              <div data-testid="ca-detail-lines-empty" className="px-3 py-4 text-center text-[12px] text-[#9A9BA3] border-t border-[#F4F5F7]">Belum ada rincian pada PD ini.</div>
            )}
            <div className="flex justify-between items-center px-3 py-2 border-t border-[#EFF0F2] bg-[#FAFBFC]">
              <span className="text-[11px] font-bold uppercase text-[#6B6B73]">Total Pengajuan</span>
              <span data-testid="ca-detail-total" className="text-[16px] font-bold tabular-nums text-[#0058CC]">{formatCurrency(ca.total_amount)}</span>
            </div>
          </div>

          {ca.catatan && <p className="text-[12px] text-[#3C3C43]"><b>Catatan:</b> {ca.catatan}</p>}
        </div>
      </section>

      {/* Timeline approval */}
      <section className="section-card" data-testid="ca-timeline">
        <div className="section-head"><div className="flex items-center gap-2"><Clock size={14} className="text-[#0058CC]" /><h2 className="text-[13px]">Riwayat Persetujuan</h2></div></div>
        <div className="section-body">
          {(ca.approvals || []).length === 0 ? (
            <p className="text-[12px] text-[#9A9BA3]">Belum ada aktivitas persetujuan. Status: <b>{CA_STATUS[ca.status]?.label || ca.status}</b>.</p>
          ) : (
            <div className="space-y-2.5">
              {ca.approvals.map((a, i) => (
                <div key={i} data-testid={`ca-approval-${i}`} className="flex items-start gap-2.5">
                  {a.decision === "rejected"
                    ? <XCircle size={16} className="text-red-500 mt-0.5 shrink-0" />
                    : <CheckCircle2 size={16} className="text-green-600 mt-0.5 shrink-0" />}
                  <div className="min-w-0">
                    <p className="text-[12px] font-semibold">{a.label} — {a.decision === "rejected" ? "Ditolak" : "Disetujui"}</p>
                    <p className="text-[10.5px] text-[#6B6B73]">oleh {a.by} ({a.role}) · {fmtDate(a.at)}{a.note ? ` · "${a.note}"` : ""}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <ConfirmModal
        open={reject}
        title={`Tolak ${ca.number}`}
        message="Berikan alasan penolakan. PD akan kembali ke status Ditolak dan dapat direvisi."
        confirmLabel="Tolak PD" danger withReason reasonLabel="Alasan penolakan" reasonPlaceholder="mis. Nominal melebihi anggaran"
        onConfirm={async (reason) => { setReject(false); await act("reject", { note: reason }, `${ca.number} ditolak.`); }}
        onCancel={() => setReject(false)}
        testId="ca-reject-modal"
      />

      {disburse && (
        <FormModal open onClose={() => setDisburse(false)} size="sm" icon={Banknote} testId="ca-disburse-modal"
          title={`Cairkan ${ca.number}`}
          subtitle={`Pencairan mencatat kas keluar ${formatCurrency(ca.total_amount)} & jurnal Uang Muka otomatis.`}
          busy={busy} submitLabel="Cairkan Dana" submitTestId="ca-disburse-confirm"
          submitDisabled={cashAccountBlocked(accState, accountId)}
          onSubmit={async () => {
            // PK-24 (N5) — cairkan = uang keluar: konfirmasi menyebut nominal, penerima, rekening, dan PT.
            const ok = await confirmMoney({
              title: `Cairkan ${ca.number}?`,
              effect: `Kas keluar dari ${account ? cashAccountLabel(account) : "rekening terpilih"} sebagai uang muka ${pemegangNama || "pemohon"}.`,
              amount: ca.total_amount, entityId: ca.entity_id, entities,
              confirmLabel: "Cairkan Dana", testId: "ca-disburse-money-confirm",
            });
            if (!ok) return;
            setDisburse(false);
            await act("disburse", { cash_type: cashType, ...(accountId ? { account_id: accountId } : {}) },
              `${ca.number} dicairkan (${formatCurrency(ca.total_amount)}).`);
          }}>
          <div className="grid gap-1.5">
            <label className="text-[11px] font-bold uppercase text-[#6B6B73]">Sumber Kas</label>
            <KNSelect data-testid="ca-disburse-cashtype" className="form-input" value={cashType} onValueChange={setCashType}
              options={[{ value: "kas_kecil", label: "Kas Kecil (tunai)" }, { value: "kas_besar", label: "Bank (transfer)" }]} />
            <CashAccountField entityId={ca.entity_id} cashType={cashType} value={accountId} onChange={setAccountId}
              onState={setAccState} onAccount={setAccount} testId="ca-disburse-account" />
            {cashAccountBlocked(accState, accountId) && accState !== "kosong" && (
              <p className="text-fs-12 text-kn-text-2" data-testid="ca-disburse-account-reason">
                {cashAccountBlockReason(accState)}
              </p>
            )}
          </div>
        </FormModal>
      )}
    </div>
  );
}

function Meta({ icon: Icon, k, v, danger, testId }) {
  return (
    <div className="flex gap-2">
      <span className="text-[#8E8E93] w-24 shrink-0 flex items-center gap-1">{Icon && <Icon size={12} />}{k}</span>
      <span className={`font-semibold min-w-0 break-words ${danger ? "text-red-600" : ""}`} data-testid={testId}>{v}</span>
    </div>
  );
}
