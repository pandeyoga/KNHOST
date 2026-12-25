/** G6-C — penyelesaian uang yang BELUM TUNTAS, tampil di layar utama retur (dulu tombolnya hanya di tab Kebijakan &
 *  keputusan). Selama ada, "Selesaikan" tidak ditawarkan (`penyelesaianTertunda`). "Lengkapi" menilai ulang sisa tagihan;
 *  bila kini ada uang yang harus dikembalikan tunai, server meminta rekeningnya (`PILIH_REKENING_REFUND`) → isian rekening
 *  tampil, lalu Lengkapi dikirim lagi. */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import { RefreshCw } from "lucide-react";
import { formatCurrency } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";

export const penyelesaianTertunda = (ret) => (ret.settlements || []).find((e) => e.status !== "done") || null;

export default function ReturnSettlementResume({ ret, canComplete, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [tunai, setTunai] = useState(null);         // {cashType}: menunggu rekening kas/bank dipilih
  const [rekening, setRekening] = useState("");
  const [rekeningState, setRekeningState] = useState("");
  const e = penyelesaianTertunda(ret);
  if (!e) return null;
  const lengkapi = async () => {
    setBusy(true); setMsg("");
    try {
      await axios.post(`${API}/sales-returns/${ret.id}/roll-settlement/${e.id}/complete`, tunai ? { refund_account_id: rekening } : {});
      setTunai(null);
      if (onChanged) await onChanged();
    } catch (err) {
      const d = err?.response?.data?.detail;
      if (d?.code === "PILIH_REKENING_REFUND") { setRekening(""); setTunai({ cashType: d.cash_type || "" }); }
      setMsg(apiErrorText(err, "Gagal melengkapi. Coba lagi."));
    } finally { setBusy(false); }
  };
  const rolls = e.plan?.rolls || [];
  return (
    <section className="mb-3 rounded-md bg-kn-warning-soft p-3" data-testid="return-settlement-resume">
      <p className="text-fs-14 font-semibold">Penyelesaian P{e.seq} belum tuntas</p>
      <p className="mt-0.5 text-fs-13 text-kn-text-2">
        {rolls.map((r) => `${r.roll_no} (${r.outcome_label})`).join(", ")}{e.plan?.gross_amount ? ` · ${formatCurrency(e.plan.gross_amount)}` : ""}.
        {" "}Prosesnya terhenti di tengah. {canComplete ? "Lengkapi" : "Minta Finance melengkapinya"} dulu sebelum memutus roll lain; yang sudah
        tercatat tidak diulang.
      </p>
      {canComplete && tunai && (
        <CashAccountField entityId={ret.entity_id} cashType={tunai.cashType} value={rekening} onChange={setRekening} onState={setRekeningState}
          label="Rekening pengembalian dana" testId="roll-settlement-refund-bank-account" className="mt-2 w-full max-w-md" />
      )}
      {msg && <p className="mt-2 text-fs-13 text-kn-danger-text" data-testid="roll-settlement-error">{msg}</p>}
      {canComplete && (
        <button type="button" className="primary-button mt-2 min-h-[44px] w-full justify-center sm:w-auto" data-testid={`roll-settlement-complete-${e.seq}`}
          disabled={busy || (!!tunai && cashAccountBlocked(rekeningState, rekening))} onClick={lengkapi}>
          <RefreshCw size={14} /> Lengkapi penyelesaian P{e.seq}
        </button>
      )}
    </section>
  );
}
