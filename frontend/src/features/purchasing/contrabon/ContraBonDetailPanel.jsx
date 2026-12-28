/**
 * FASE G-7 — **panel detail kontrabon**: satu tempat untuk seluruh siklus
 * `draf → diajukan → terverifikasi → disetujui → dijadwalkan → dibayar`.
 *
 * Prinsip layar ini:
 *   · MENUNTUN — tombol utama selalu langkah berikutnya (`nextStep`), bukan daftar
 *     panjang aksi yang harus dihafal;
 *   · JUJUR — setiap penolakan backend tampil apa adanya (INV-UI-03), termasuk
 *     alasan wajib, pemisahan tugas, dan ambang persetujuan;
 *   · TIDAK MEMAKSA — selisih 3-way wajib diputus berlabel sebelum verifikasi.
 */
import { useCallback, useEffect, useState } from "react";
import {
  X, RefreshCw, CheckCircle2, AlertTriangle, Ban, Clock, Building2,
} from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { moneyDelete, moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import DocRefsPanel from "../../documents/trace/DocRefsPanel";
import {
  BillsSection, DecisionsSection, DeductionsSection, DisputeBanner, NaikBanner, PaymentsSection,
  ReceiptSection, TimelineSection, TotalsGrid,
} from "./ContraBonParts";
import DeductionModal from "./DeductionModal";
import DecisionModal from "./DecisionModal";
import PaySupplierModal from "../../finance/payments/PaySupplierModal";   // MN-T3 — satu form Bayar pemasok (dulu PayModal)
import PaymentScheduleModal from "./PaymentScheduleModal";
import ReasonNoteModal from "./ReasonNoteModal";
import { STATUS_TAMPIL, fmtDate, nextStep, pendingExceptions, slaText } from "./contraBonApi";
import { can } from "../../../config/roles";
import { askReason } from "../../../services/confirmService";
import { useCanDecideMap } from "../../../hooks/useCanDecide";   // KP-T4

const EDITABLE = ["draft", "submitted", "disputed"];
/** KP-T4 — "boleh menyetujui?" ditanyakan ke server (Aturan Persetujuan jenis `contra_bon_approve`, nilai bersih terutang),
 *  sama dengan pintu `POST /contra-bons/{id}/approve`. Uji peran kustom 18 Nov (agen A): peran kustom tanpa peran dasar
 *  dengan izin setujui kontrabon melihat [Setujui kontrabon] lalu ditolak 403 "Peran Anda belum tercantum…". */
export const cbDecideParams = (c) => (c?.status === "verified"
  ? { docKind: "contra_bon_approve", entityId: c.entity_id, amount: (c.totals || {}).net_payable || 0 } : null);

export default function ContraBonDetailPanel({ cb, meta, currentUser, entityLabel,
  onClose, onChanged, onError, onNotify, onOpenDocument }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [modal, setModal] = useState("");            // deduction|pay|schedule|dispute|cancel
  const [decideOn, setDecideOn] = useState(null);
  // PP-13 — akibat menarik tiap potongan (perlu disetujui lagi, oleh siapa), dinilai server untuk pembacanya; dimuat ulang tiap kontrabonnya berubah.
  const [akibatTarik, setAkibatTarik] = useState({});
  const adaDiterapkan = (cb.deductions || []).some((d) => d.applied_at);
  useEffect(() => {
    if (!adaDiterapkan) { setAkibatTarik({}); return undefined; }
    let hidup = true;
    axios.get(`${API}/contra-bons/${cb.id}`).then((r) => { if (hidup) setAkibatTarik(r?.data?.akibat_tarik || {}); }).catch(() => {});
    return () => { hidup = false; };
  }, [cb.id, cb.version, adaDiterapkan]);
  const [receipt, setReceipt] = useState(null);
  const [loadingReceipt, setLoadingReceipt] = useState(false);
  // PK-12 — aksi alur (ajukan/verifikasi/setujui) & hapus potongan: satu niat per aksi = satu Idempotency-Key.
  const runIntents = { submit: useIntentKey("cbsub"), verify: useIntentKey("cbver"), approve: useIntentKey("cbapv") };
  const dedDelIntent = useIntentKey("cbdeddel");
  const voidPayIntent = useIntentKey("cbpayvoid");   // perbaikan G4 (X-1) — batal satu pembayaran kontrabon
  // Sisir lanjutan gerbang peran (2026-10-21): tiap langkah = izin endpointnya (ajukan/jadwal/sengketa/batal/potongan = contra_bon.update,
  // verifikasi = .verify, setujui = .approve, bayar = .pay).
  const canWrite = can(currentUser?.permissions, "contra_bon", "update");
  const canPayCb = can(currentUser?.permissions, "contra_bon", "pay");
  // Perbaikan G4 (X-1) — batal bayar = izin bayar (kontrabon Hutang Biaya + `expense_bill.pay`, sama dengan server).
  const canVoidPay = canPayCb && (cb.ap_ledger !== "biaya" || can(currentUser?.permissions, "expense_bill", "pay"));
  const STEP_PERM = { submit: "update", verify: "verify", approve: "approve", schedule: "update", pay: "pay" };
  const canEdit = canWrite && EDITABLE.includes(cb.status);
  const step = nextStep(cb);
  const pending = pendingExceptions(cb);
  const decide = useCanDecideMap([cb], cbDecideParams)[cb.id];
  // Langkah setujui: tombol hanya bila Aturan Persetujuan meloloskan pengguna ini; selama jawaban server belum datang
  // tombol tidak ditampilkan (bukan "boleh" lalu ditolak).
  const approveWait = step?.action === "approve" && !decide?.allowed;

  const loadReceipt = useCallback(async () => {
    setLoadingReceipt(true);
    try {
      const r = await axios.get(`${API}/contra-bons/${cb.id}/receipt`);
      setReceipt(r.data || null);
    } catch (e) {
      setErr(apiErrorText(e));
    } finally { setLoadingReceipt(false); }
  }, [cb.id]);

  useEffect(() => { setReceipt(null); setErr(""); loadReceipt(); }, [cb.id, loadReceipt]);

  /** Aksi siklus tanpa isian tambahan (ajukan / verifikasi / setujui). */
  async function run(action, successMsg) {
    setBusy(action); setErr("");
    try {
      const r = await runIntents[action].send({ id: cb.id, aksi: action },
        (k) => moneyPost(`${API}/contra-bons/${cb.id}/${action}`, {}, k));
      onChanged(r.data);
      onNotify?.(successMsg);
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setBusy(""); }
  }

  async function removeDeduction(dedId) {
    setBusy(`ded-${dedId}`); setErr("");
    try {
      const r = await dedDelIntent.send({ id: cb.id, potongan: dedId, aksi: "hapus" },
        (k) => moneyDelete(`${API}/contra-bons/${cb.id}/deductions/${dedId}`, k));
      onChanged(r.data);
      onNotify?.("Potongan dihapus — nilai bersih kontrabon dihitung ulang.");
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setBusy(""); }
  }

  /** PP-13 (PG-521) — tarik satu potongan yang sudah diterapkan; pembayaran kasnya tetap berlaku. */
  async function tarikPotongan(d) {
    const reason = await askReason({
      title: `Tarik potongan ${formatCurrency(d.amount)}?`,
      message: `${d.label} ${d.ref_number || ""} tersedia lagi untuk dokumen lain, dan hutang tagihannya terbuka lagi sebesar potongan ini`
        + `${d.posts_gl ? "; jurnalnya dibalik" : ""}. Pembayaran yang sudah keluar tetap berlaku.`
        + (akibatTarik[d.id] ? ` ${akibatTarik[d.id]}` : ""),
      reasonLabel: "Alasan menarik (min. 5 karakter)", reasonRequired: true, reasonMinLength: 5,
      confirmLabel: "Tarik potongan", danger: true, testId: "cb-tarik-confirm",
    });
    if (!reason) return;
    setBusy(`tarik-${d.id}`); setErr("");
    try {
      const body = { note: reason };
      const r = await dedDelIntent.send({ id: cb.id, potongan: d.id, aksi: "tarik", ...body },
        (k) => moneyPost(`${API}/contra-bons/${cb.id}/deductions/${d.id}/tarik`, body, k));
      onChanged(r.data);
      onNotify?.(`Potongan ${formatCurrency(d.amount)} ditarik. Sisa kontrabon ${cb.number} sekarang ${formatCurrency((r.data.totals || {}).outstanding)}.`);
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setBusy(""); }
  }

  /** Perbaikan G4 (X-1) — batalkan satu pembayaran: kas dibalik dan SEMUA faktur yang dilunasinya terbuka lagi. */
  async function voidPayment(p) {
    const reason = await askReason({
      title: `Batalkan pembayaran ${formatCurrency(p.amount)}?`,
      message: `Kas ${p.cash_txn_number || ""} dianulir dan jurnalnya dibalik; semua faktur yang dilunasinya `
        + `(${(p.allocations || []).map((a) => a.bill_number).join(", ") || "kontrabon ini"}) kembali terbuka.`,
      reasonLabel: "Alasan pembatalan (min. 5 karakter)", reasonRequired: true, reasonMinLength: 5,
      confirmLabel: "Batalkan pembayaran", danger: true, testId: "cb-payment-void-confirm",
    });
    if (!reason) return;
    setBusy(`void-${p.id}`); setErr("");
    try {
      const body = { note: reason };
      const r = await voidPayIntent.send({ id: cb.id, bayar: p.id, aksi: "void", ...body },
        (k) => moneyPost(`${API}/contra-bons/${cb.id}/payments/${p.id}/void`, body, k));
      onChanged(r.data);
      onNotify?.(`Pembayaran ${formatCurrency(p.amount)} dibatalkan — faktur kontrabon ${cb.number} terbuka lagi.`);
    } catch (e) {
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setBusy(""); }
  }

  function primaryAction() {
    if (!step) return;
    if (step.action === "submit") return run("submit", `${cb.number} diajukan untuk verifikasi.`);
    if (step.action === "verify") {
      return run("verify", `${cb.number} terverifikasi — 3-way match dijalankan ulang.`);
    }
    if (step.action === "approve") return run("approve", `${cb.number} disetujui.`);
    if (step.action === "schedule") return setModal("schedule");
    if (step.action === "pay") return setModal("pay");
    return undefined;
  }

  return (
    <div className="kn-jendela-panel" data-testid="cb-detail-panel">
      <div className="kn-modal-head kn-kepala-panel">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-1.5">
            <span className="kn-modal-title" data-testid="cb-detail-number">
              {cb.number}
            </span>
            <StatusBadge status={cb.status} {...STATUS_TAMPIL[cb.status]} label={cb.status_label || cb.status} testId="cb-detail-status" />
            {entityLabel && (
              <span className="inline-flex items-center gap-1 rounded-full bg-kn-neutral-soft px-2 py-0.5 text-fs-12 font-semibold text-kn-text-2">
                <Building2 size={9} /> {entityLabel}
              </span>
            )}
          </p>
          <p className="text-fs-12 text-kn-text-2">
            {cb.supplier_name} · tukar faktur {fmtDate(cb.cycle_date)}
            {cb.due_date ? ` · jatuh tempo ${fmtDate(cb.due_date)}` : ""}
          </p>
          <p className={`flex items-center gap-1 text-fs-12 ${
            cb.sla?.overdue ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}`}>
            <Clock size={12} aria-hidden="true" /> Batas proses: {slaText(cb).toLowerCase()}
            {cb.sla?.sla_days ? ` (dari ${cb.sla.sla_days} hari)` : ""}
          </p>
        </div>
        <IconButton icon={X} label="Tutup" testId="cb-detail-close" onClick={onClose} />
      </div>

      <div className="space-y-3 p-4">
        {err && (
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cb-detail-error" />
        )}

        <DisputeBanner cb={cb} />
        <NaikBanner cb={cb} />

        <TotalsGrid totals={cb.totals} />

        {/* ── Tombol siklus: langkah berikutnya menonjol, sisanya tindakan lain ── */}
        <div className="flex flex-wrap items-center gap-2" data-testid="cb-detail-actions">
          {step && can(currentUser?.permissions, "contra_bon", STEP_PERM[step.action] || "update") && approveWait
            && decide && !decide.loading && (
            <span className="text-fs-12 text-kn-text-2" data-testid="cb-decide-hint">
              {decide.message || "Menunggu persetujuan pemegang wewenang."}
            </span>
          )}
          {step && can(currentUser?.permissions, "contra_bon", STEP_PERM[step.action] || "update") && !approveWait && (
            <button className="primary-button" data-testid="cb-action-primary"
              disabled={!!busy} onClick={primaryAction}>
              {busy ? <RefreshCw size={14} className="spin" /> : <CheckCircle2 size={14} />}
              {step.label}
            </button>
          )}
          {canWrite && cb.status === "scheduled_payment" && (
            <button className="secondary-button" data-testid="cb-action-reschedule"
              onClick={() => setModal("schedule")}>
              Ubah jadwal bayar
            </button>
          )}
          {canWrite && ["submitted", "verified", "approved", "scheduled_payment"].includes(cb.status)
            && Number((cb.totals || {}).paid_total) === 0 && (
            <button className="secondary-button" data-testid="cb-action-dispute"
              onClick={() => setModal("dispute")}>
              <AlertTriangle size={14} /> Sengketakan
            </button>
          )}
          {canWrite && ["draft", "submitted", "verified", "disputed"].includes(cb.status) && Number((cb.totals || {}).paid_total || 0) === 0 && (
            <button className="secondary-button" data-testid="cb-action-cancel"
              style={{ color: "var(--kn-danger-text)" }} onClick={() => setModal("cancel")}>
              <Ban size={14} /> Batalkan
            </button>
          )}
          {/* Pelatihan keuangan 18 Nov (temuan F12) — Finance (izin lihat & bayar, K-17) dulu membaca "hanya bisa memantau
              … keputusan atas uang ada di Keuangan" padahal dialah Keuangan yang membayar. Pemegang izin bayar kini diberi
              tahu langkah berikutnya & kapan ia bisa membayar; teks lama tetap untuk peran pemantau (mis. Gudang). */}
          {!canWrite && (canPayCb ? (step && step.action !== "pay" && (
            <p className="text-fs-12 text-kn-text-2" data-testid="cb-detail-readonly">
              Langkah berikutnya — {step.label} — dikerjakan pemegang izin kontrabon (bawaan: Manajer). Anda mencatat
              pembayaran sesudah status kontrabon Dijadwalkan bayar.
            </p>
          )) : (
            <p className="text-fs-12 text-kn-text-2" data-testid="cb-detail-readonly">
              Peran Anda hanya bisa memantau kontrabon — keputusan atas uang ada di Keuangan.
            </p>
          ))}
        </div>

        {pending.length > 0 && (
          <p className="flex items-start gap-1 rounded-md border border-kn-divider bg-kn-neutral-soft px-2 py-1.5 text-fs-12 text-kn-warning-text"
            data-testid="cb-pending-warning">
            <AlertTriangle size={11} className="mt-[2px] shrink-0" />
            {pending.length} selisih 3-way di luar toleransi belum diputus — verifikasi akan
            ditolak sampai setiap selisih punya keputusan berlabel.
          </p>
        )}

        {cb.policy_snapshot_live && (
          <p className="text-fs-12 text-kn-text-2" data-testid="cb-detail-policy">
            Toleransi berlaku {formatDecimal(cb.policy_snapshot_live.qty_tolerance_percent)}% /{" "}
            {formatCurrency(cb.policy_snapshot_live.value_tolerance_rupiah)} · ambang persetujuan{" "}
            {formatCurrency(cb.policy_snapshot_live.approval_threshold)} (di atasnya butuh peran{" "}
            {cb.policy_snapshot_live.high_value_role}) — toleransi diatur di Pengaturan → Kontrabon, penyetuju di Pengaturan → Persetujuan → Aturan Persetujuan.
          </p>
        )}

        <BillsSection cb={cb} canDecide={canEdit} onDecide={(e) => setDecideOn(e)} perms={currentUser?.permissions} />

        <DeductionsSection cb={cb} canEdit={canEdit} busy={busy}
          onAdd={() => setModal("deduction")} onRemove={removeDeduction} canTarik={canVoidPay} onTarik={tarikPotongan} akibatTarik={akibatTarik} />

        <DecisionsSection cb={cb} />

        <PaymentsSection cb={cb} canVoid={canVoidPay} onVoid={voidPayment} busy={busy} />

        <ReceiptSection receipt={receipt} loading={loadingReceipt} />

        <div>
          <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
            Tanda Terima Kontrabon
          </p>
          <DocumentActionsBar docType="contra_bon" sourceId={cb.id} entityId={cb.entity_id}
            number={cb.number} currentUser={currentUser} />
          <p className="mt-1 text-fs-12 text-kn-text-2">
            Tanda terima memuat seluruh faktur, PO, penerimaan barang, potongan, dan nilai bersih
            — supplier bisa menandatanganinya secara elektronik.
          </p>
        </div>

        <DocRefsPanel docType="contra_bon" docId={cb.id} onOpenDocument={onOpenDocument} />

        <TimelineSection cb={cb} />
      </div>

      {modal === "deduction" && (
        <DeductionModal cb={cb} meta={meta} onClose={() => setModal("")}
          onSaved={(updated) => {
            setModal("");
            onChanged(updated);
            onNotify?.("Potongan ditambahkan — nilai bersih kontrabon dihitung ulang.");
          }}
          onError={onError} />
      )}

      {decideOn && (
        <DecisionModal cb={cb} exception={decideOn} meta={meta} onClose={() => setDecideOn(null)}
          onSaved={(updated, action) => {
            setDecideOn(null);
            onChanged(updated);
            onNotify?.(action === "deduct"
              ? "Selisih diputus DIPOTONG — potongan berikut jurnalnya dibuat otomatis."
              : action === "dispute"
                ? "Selisih disengketakan — kontrabon ditahan sampai supplier mengoreksi faktur."
                : "Selisih diterima — tagihan tetap dibayar penuh.",
            action === "dispute" ? "warning" : "success");
          }}
          onError={onError} />
      )}

      {modal === "schedule" && (
        <PaymentScheduleModal cb={cb} onClose={() => setModal("")}
          onSaved={(updated) => {
            setModal("");
            onChanged(updated);
            onNotify?.(`Pembayaran ${updated.number} dijadwalkan `
              + `${fmtDate((updated.schedule || {}).planned_payment_date)}.`);
          }}
          onError={onError} />
      )}

      {modal === "pay" && (
        <PaySupplierModal target={{ type: "contra_bon", id: cb.id }} onClose={() => setModal("")}
          onPaid={(updated) => {
            setModal("");
            onChanged(updated);
            const res = updated.payment_result || {};
            const cash = res.cash_transaction || {};
            onNotify?.(`Pembayaran dicatat: ${formatCurrency(
              (updated.payments || []).slice(-1)[0]?.amount)}`
              + (cash.number ? ` lewat kas ${cash.number}` : "")
              + (res.deductions_applied
                ? ` · potongan ${formatCurrency(res.deductions_applied)} diterapkan non-kas`
                : "")
              + (updated.status === "paid" ? " — kontrabon LUNAS." : "."));
          }}
          onError={onError} />
      )}

      {(modal === "dispute" || modal === "cancel") && (
        <ReasonNoteModal cb={cb} kind={modal} meta={meta} onClose={() => setModal("")}
          onDone={(updated) => {
            const kind = modal;
            setModal("");
            onChanged(updated);
            onNotify?.(kind === "dispute"
              ? `${updated.number} masuk status Sengketa — supplier diminta mengoreksi fakturnya.`
              : `${updated.number} dibatalkan — fakturnya dilepas dan bisa dikontrabon ulang.`,
            "warning");
          }}
          onError={onError} />
      )}
    </div>
  );
}
