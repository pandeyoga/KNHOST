import { apiErrorText } from "../../utils/apiError";
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import {
  CheckCircle2, XCircle, Send, Banknote, Printer, Pencil,
  Building2, ReceiptText, Ban, Undo2,
} from "lucide-react";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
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
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import SettlementCashModal from "./SettlementCashModal";   // PP-41, uang kembali utuh
import { askReason } from "../../services/confirmService";   // Kas & Bank 4 — Batalkan PD beralasan
import { Bagian } from "../../components/Kotak";
import BatalkanUang from "../../components/BatalkanUang";
import Button from "../../components/Button";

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
  const [errCair, setErrCair] = useState("");
  const [kembali, setKembali] = useState(false);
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
      return { ok: true };
    } catch (e) {
      const error = apiErrorText(e, "Aksi gagal.");
      if (!["reject", "disburse"].includes(path)) setErr(error);   // tolak & cairkan: galatnya tampil di jendelanya
      return { ok: false, error };
    } finally { setBusy(false); }
  }

  const bolehKembali = ca.status === "disbursed" && !ca.settling_stl_id && can(currentUser?.permissions, "cash_advance", "disburse");
  /** PP-41 — sesudah uangnya dibatalkan atau kembali utuh: PD dibaca ulang beserta bidang turunannya. */
  async function segarkan(pesan) {
    flash(pesan);
    try { onChanged((await axios.get(`${API}/cash-advances/${ca.id}`)).data); }
    catch (e) { setErr(apiErrorText(e, "Rincian PD belum bisa dimuat ulang.")); }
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
<section>
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2 border-b border-kn-divider pb-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <h2 className="text-fs-18 font-bold" data-testid="ca-detail-number">{ca.number}</h2>
            <StatusPill status={ca.status} testId="ca-detail-status" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button kecil icon={Printer} testId="ca-print" onClick={() => printCashAdvance(ca, entityName)}>Cetak PD</Button>
            {ca.status === "disbursed" || ca.status === "settled" ? (
              <Button kecil icon={ReceiptText} testId="ca-print-tt" onClick={() => printTandaTerima({
                dari: entityName, nama: pemegangNama, berupa: "Uang Tunai (Pencairan PD)",
                jumlah: ca.total_amount, keterangan: `${ca.number} — ${ca.kegiatan || ""}`, entityName,
              })}>Tanda Terima</Button>
            ) : null}
            {canEdit && <Button kecil icon={Pencil} testId="ca-edit" onClick={() => onEdit(ca)}>Ubah</Button>}
            {canSubmit && <Button jenis="utama" kecil icon={Send} testId="ca-submit-btn" onClick={() => act("submit", {}, `${ca.number} diajukan untuk persetujuan.`)} disabled={busy || tertahan} aria-describedby={tertahan ? "ca-submit-reason" : undefined}>Ajukan</Button>}
            {(canApproveStage || canRejectStage) && <>
              {canApproveStage && <Button jenis="utama" kecil icon={CheckCircle2} testId="ca-approve-btn" onClick={() => act("approve", { note: "" }, `${ca.number} disetujui tahap ini.`)} disabled={busy}>Setujui</Button>}
              {canRejectStage && <Button jenis="bahaya" kecil icon={XCircle} testId="ca-reject-btn" onClick={() => setReject(true)} disabled={busy}>Tolak</Button>}
            </>}
            {stageHint && <Button jenis="utama" kecil icon={CheckCircle2} testId="ca-approve-btn-locked" disabled title={stageHint}>Setujui</Button>}
            {canDisburse && <Button jenis="utama" kecil icon={Banknote} testId="ca-disburse-btn" onClick={() => setDisburse(true)} disabled={busy}>Cairkan</Button>}
            {bolehKembali && <Button kecil icon={Undo2} testId="ca-kembali-btn" onClick={() => setKembali(true)} disabled={busy}>Terima uang kembali utuh</Button>}
            {ca.status === "disbursed" && !ca.settling_stl_id && (
              <BatalkanUang jenis="cair_pd" docId={ca.id} label="Batalkan pencairan" onDone={() => segarkan(`Pencairan ${ca.number} dibatalkan. PD-nya kembali menunggu dicairkan.`)} />)}
            {ca.status === "settled" && ca.kembali_utuh?.cash_txn_id && (
              <BatalkanUang jenis="pd_kembali_utuh" docId={ca.id} label="Batalkan pengembalian" onDone={() => segarkan(`Pengembalian ${ca.number} dibatalkan.`)} />)}
            {canCancel && <Button kecil icon={Ban} testId="ca-cancel-btn" onClick={batalkan} disabled={busy}>Batalkan PD</Button>}
          </div>
        </div>
        {tertahan && <p id="ca-submit-reason" className="text-fs-12 text-kn-text-2 mt-2" data-testid="ca-submit-reason">{ca.alasan_ajukan}</p>}
        {stageHint && <p className="text-fs-12 text-kn-text-2 mt-2" data-testid="ca-decide-hint">{stageHint}</p>}
        {err && <div className="notice-bar danger mt-2" data-testid="ca-detail-error"><span>{err}</span><button onClick={() => setErr("")}>×</button></div>}
        {busy && <div data-testid="ca-detail-loading" className="mt-2 h-1 rounded bg-kn-action-soft overflow-hidden"><div className="h-full w-1/3 bg-kn-action animate-pulse" /></div>}

        <div className="grid gap-4 pt-3">
          {/* Meta */}
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-fs-12">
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
            {ca.kembali_utuh?.cash_txn_number && <Meta k="Kembali utuh" testId="ca-detail-kembali" v={`${ca.kembali_utuh.cash_txn_number} · ${formatCurrency(ca.kembali_utuh.amount)}`} />}
            {ca.rejected_reason && <Meta k="Alasan Tolak" v={ca.rejected_reason} danger />}
            {ca.status === "cancelled" && (
              <Meta k="Dibatalkan" testId="ca-detail-cancelled" danger
                v={`${ca.cancelled_reason || "—"}${ca.cancelled_by ? ` · oleh ${ca.cancelled_by}` : ""}`} />
            )}
          </div>

          {/* Lines */}
          <div className="rounded-md border border-kn-divider overflow-hidden">
            <div className="grid kn-kepala-baris grid-cols-[1.6fr_90px_100px_130px_130px] px-3 py-2">
              <span>Uraian</span><span className="text-right">Qty</span><span>Satuan</span><span className="text-right">Harga</span><span className="text-right">Jumlah</span>
            </div>
            {(ca.lines || []).map((l, i) => (
              <div key={i} className="grid grid-cols-[1.6fr_90px_100px_130px_130px] items-center px-3 py-2 border-t border-kn-divider text-fs-12">
                <div className="min-w-0"><p className="font-semibold truncate">{l.description || "—"}</p>{l.catatan && <p className="text-fs-12 text-kn-text-2 truncate">{l.catatan}</p>}</div>
                <span className="text-right tabular-nums">{formatQty(l.qty)}</span>
                <span className="capitalize">{l.satuan}</span>
                <span className="text-right tabular-nums">{formatCurrency(l.unit_price)}</span>
                <span className="text-right tabular-nums font-semibold">{formatCurrency(l.amount)}</span>
              </div>
            ))}
            {(ca.lines || []).length === 0 && (
              <div data-testid="ca-detail-lines-empty" className="px-3 py-4 text-center text-fs-12 text-kn-text-2 border-t border-kn-divider">Belum ada rincian pada PD ini.</div>
            )}
            <div className="flex justify-between items-center px-3 py-2 border-t border-kn-divider bg-kn-neutral-soft">
              <span className="text-fs-12 font-bold text-kn-text-2">Total Pengajuan</span>
              <span data-testid="ca-detail-total" className="text-fs-16 font-bold tabular-nums text-kn-action">{formatCurrency(ca.total_amount)}</span>
            </div>
          </div>

          {ca.catatan && <p className="text-fs-12 text-kn-neutral"><b>Catatan:</b> {ca.catatan}</p>}
        </div>
      </section>

      {/* Timeline approval */}
      <Bagian garis judul="Riwayat persetujuan" testId="ca-timeline">
          {(ca.approvals || []).length === 0 ? (
            <p className="text-fs-12 text-kn-text-2">Belum ada aktivitas persetujuan. Status: <b>{CA_STATUS[ca.status]?.label || ca.status}</b>.</p>
          ) : (
            <div className="space-y-2.5">
              {ca.approvals.map((a, i) => (
                <div key={i} data-testid={`ca-approval-${i}`} className="flex items-start gap-2.5">
                  {a.decision === "rejected"
                    ? <XCircle size={16} className="text-kn-danger-text mt-0.5 shrink-0" />
                    : <CheckCircle2 size={16} className="text-kn-success-text mt-0.5 shrink-0" />}
                  <div className="min-w-0">
                    <p className="text-fs-12 font-semibold">{a.label} — {a.decision === "rejected" ? "Ditolak" : "Disetujui"}</p>
                    <p className="text-fs-12 text-kn-text-2">oleh {a.by} ({a.role}) · {fmtDate(a.at)}{a.note ? ` · "${a.note}"` : ""}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
      </Bagian>

      <ConfirmModal
        open={reject}
        title={`Tolak ${ca.number}`}
        message="Berikan alasan penolakan. PD akan kembali ke status Ditolak dan dapat direvisi."
        confirmLabel="Tolak PD" danger withReason reasonLabel="Alasan penolakan" reasonPlaceholder="mis. Nominal melebihi anggaran"
        onConfirm={(reason) => tutupBilaBerhasil(() => act("reject", { note: reason }, `${ca.number} ditolak.`), () => setReject(false))}
        onCancel={() => setReject(false)}
        testId="ca-reject-modal"
      />

      {kembali && (
        <SettlementCashModal mode="utuh" entities={entities} onClose={() => setKembali(false)}
          stl={{ id: ca.id, number: ca.number, entity_id: ca.entity_id, employee: pemegangNama, amount: ca.disbursement?.amount || ca.total_amount }}
          onDone={() => { setKembali(false); segarkan(`Uang muka ${ca.number} kembali utuh. PD-nya selesai tanpa LPJ.`); }} />
      )}

      {disburse && (
        <FormModal open onClose={() => { setDisburse(false); setErrCair(""); }} size="sm" icon={Banknote} testId="ca-disburse-modal" error={errCair}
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
            setErrCair("");
            const r = await tutupBilaBerhasil(() => act("disburse", { cash_type: cashType, ...(accountId ? { account_id: accountId } : {}) },
              `${ca.number} dicairkan (${formatCurrency(ca.total_amount)}).`), () => setDisburse(false));
            if (!r.ok) setErrCair(r.error);
          }}>
          <div className="grid gap-1.5">
            <label className="text-fs-12 font-bold text-kn-text-2">Sumber Kas</label>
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
      <span className="text-kn-text-2 w-24 shrink-0 flex items-center gap-1">{Icon && <Icon size={12} />}{k}</span>
      <span className={`font-semibold min-w-0 break-words ${danger ? "text-kn-danger-text" : ""}`} data-testid={testId}>{v}</span>
    </div>
  );
}
