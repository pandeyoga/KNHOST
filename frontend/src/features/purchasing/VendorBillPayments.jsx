import { useState } from "react";
import { Undo2 } from "lucide-react";
import { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";
import useIntentKey from "../../hooks/useIntentKey";
import { formatCurrency } from "../../utils/formatters";
import { askReason } from "../../services/confirmService";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { kalimatDilewati } from "../finance/payments/potonganBayar";

// P18 APAR-01 — daftar pembayaran bill + batalkan satu pembayaran (alasan wajib).
// PK-42 (UX-09) — galat batal-bayar tampil DI SINI (di dalam pop-up rincian tagihan), bukan hanya dikirim ke halaman di
// belakang pop-up yang tak terlihat; `onError` tetap dipanggil.
// Perbaikan G4 (X-1) — pelunasan lewat KONTRABON (kas bersama semua tagihannya) tidak dibatalkan per tagihan: tanpa tombol,
// dengan petunjuk "Batalkan lewat kontrabon …" (server menolak 409 dengan kalimat yang sama).
/** Entri pembayaran yang lahir dari pelunasan kontrabon — sama dengan server `routers/vendor_bills.dari_kontrabon`. */
export const dariKontrabon = (p) => Boolean(p?.contra_bon_id) || String(p?.method || "").startsWith("kontrabon");
/** G5-B putaran 1 (butir 2) — pelunasan dari uang muka pemasok (bayar tagihan / faktur jasa makloon), tanpa kas. */
export const potonganUangMuka = (p) => p?.method === "uang_muka:deduction";
/** PP-13 — pelunasan dari nota debit retur beli, tanpa kas dan tanpa jurnal baru. */
export const potonganNotaDebit = (p) => p?.method === "nota_debit:deduction";
/** Isi dialog Batalkan per jenis pelunasan: potongan uang muka dibalik (uang muka kembali tersedia), kas dianulir. */
export function batalBayarTeks(p) {
  if (potonganUangMuka(p)) {
    return { title: `Batalkan potongan uang muka ${formatCurrency(p.amount)}?`,
      message: "Jurnal potongan uang muka dibalik, uang muka kembali tersedia untuk pemasok ini, dan hutang kembali "
        + "terbuka. Tidak ada kas yang bergerak.",
      confirmLabel: "Batalkan potongan" };
  }
  if (potonganNotaDebit(p)) {
    return { title: `Tarik potongan nota debit ${formatCurrency(p.amount)}?`,
      message: "Nota debitnya bisa dipotongkan lagi ke tagihan lain, dan hutang tagihan ini terbuka lagi sebesar potongannya. Tidak ada kas yang bergerak.",
      confirmLabel: "Tarik potongan" };
  }
  return { title: `Batalkan pembayaran ${formatCurrency(p.amount)}?`,
    message: `Kas ${p.cash_txn_number || ""} dianulir dan jurnalnya dibalik; hutang kembali terbuka.`,
    confirmLabel: "Batalkan pembayaran" };
}
export default function VendorBillPayments({ bill, canVoid, onAction, onError }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  // PK-12 — anulir bayar: satu niat = satu Idempotency-Key (kirim ulang tidak membalik kas dua kali).
  const intent = useIntentKey("vbvoid");
  const pays = bill.payments || [];
  if (!pays.length) return null;

  async function voidPay(p) {
    const reason = await askReason({
      ...batalBayarTeks(p),
      reasonLabel: "Alasan pembatalan (min. 5 karakter)", reasonRequired: true, reasonMinLength: 5,
      danger: true, testId: "vb-payment-void-confirm",
    });
    if (!reason) return;
    setBusy(p.id);
    setErr("");
    try {
      const body = { notes: reason };
      const r = await intent.send({ id: p.id, aksi: "void", ...body },
        (k) => moneyPost(`${API}/vendor-bills/${bill.id}/payments/${p.id}/void`, body, k));
      onAction?.("payment_void", r.data);
    } catch (e) {
      const msg = apiErrorText(e, "Gagal membatalkan pembayaran.");
      setErr(msg);
      onError?.(msg);
    } finally { setBusy(""); }
  }

  return (
    <div className="rounded-md border border-kn-divider overflow-hidden" data-testid="vb-payments">
      <div className="px-3 py-1.5 bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2">Pembayaran</div>
      {err && (
        <div className="px-3 pt-2">
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="vb-payments-error" />
        </div>
      )}
      <ul className="divide-y divide-kn-divider">
        {pays.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center gap-2 px-3 py-1.5 text-fs-13" data-testid={`vb-payment-${p.id}`}>
            <span className={`font-bold tabular-nums ${p.voided ? "line-through text-kn-text-2" : ""}`}>{formatCurrency(p.amount)}</span>
            <span className="text-kn-text-2">{potonganUangMuka(p) ? (p.notes || "Dipotong uang muka") : potonganNotaDebit(p) ? (p.notes || "Dipotong nota debit")
              : dariKontrabon(p) && !p.cash_txn_number ? "Potongan kontrabon" : `${p.method} · ${p.cash_txn_number || ""}`}</span>
            {(p.potongan_dilewati || []).length > 0 && (   /* PP-13 — nota debit atau uang muka yang tidak dipotong, dengan alasannya */
              <span className="basis-full text-fs-12 text-kn-warning-text" data-testid={`vb-payment-dilewati-${p.id}`}>
                {kalimatDilewati(p.potongan_dilewati, p.alasan_dilewati, formatCurrency)}
              </span>
            )}
            {p.voided && (
              <>
                <StatusBadge testId={`vb-payment-voided-${p.id}`} tone="danger" icon="ban" label="Dibatalkan" />
                {/* S4 (pelatihan 18 Nov) — alasan & pembatal di luar pil: pil status berhuruf kapital tiap kata dan tidak
                    turun baris, jadi alasan tampil "Salah Rekening: Dibayar Dari Kas Toko…" dan terpotong. */}
                <span className="min-w-0 break-words text-fs-12 text-kn-text-2" data-testid={`vb-payment-void-reason-${p.id}`}>
                  {p.void_reason}{p.voided_by ? ` · ${p.voided_by}` : ""}
                </span>
              </>
            )}
            {!p.voided && canVoid && dariKontrabon(p) && (
              <span className="ml-auto text-fs-12 text-kn-text-2" data-testid={`vb-payment-via-cb-${p.id}`}>
                Batalkan lewat kontrabon {p.contra_bon_number || ""}
              </span>
            )}
            {!p.voided && canVoid && !dariKontrabon(p) && (
              <button type="button" className="ghost-button btn-sm ml-auto" disabled={!!busy}
                      data-testid={`vb-payment-void-${p.id}`} onClick={() => voidPay(p)}>
                <Undo2 size={12} /> {potonganNotaDebit(p) ? "Tarik potongan" : "Batalkan"}
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
