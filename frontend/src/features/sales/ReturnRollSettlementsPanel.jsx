/** UAT 23 Okt — riwayat PENYELESAIAN PER ROLL: tiap penyelesaian (P1, P2, …) dengan Nota Kredit, outcome & qty per roll,
 *  pembagian dana. Penyelesaian yang terhenti → [Lengkapi]; roll Diskon/Tolak klaim yang sempat diterima gudang →
 *  [Buat SJ kirim balik]. G6-C — "Lengkapi" menilai ulang sisa tagihan; bila kini ada uang yang harus dikembalikan tunai,
 *  server meminta rekeningnya (`PILIH_REKENING_REFUND`) → isian rekening tampil, lalu Lengkapi dikirim lagi. */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Layers, Truck, RefreshCw } from "lucide-react";
import { Panel } from "../../components/DetailParts";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { fmtDateTime } from "./ReturnShared";
import { isQc2 } from "./returns/qc2Labels";
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";

export default function ReturnRollSettlementsPanel({ ret, canApprove, canShip, onChanged }) {
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [tunai, setTunai] = useState(null);         // {id, cashType}: penyelesaian yang menunggu rekening kas/bank
  const [rekening, setRekening] = useState("");
  const [rekeningState, setRekeningState] = useState("");
  const events = ret.settlements || [];
  if (!events.length) return null;
  const rollNo = Object.fromEntries(events.flatMap((e) => (e.plan?.rolls || []).map((r) => [r.roll_id, r])));
  // RQC-FIX I2 — retur qc2: roll Diskon yang dipegang KN kembali lewat "Kembalikan ke pelanggan" (Meja Gudang), bukan SJ.
  const back = isQc2(ret) ? []
    : Object.entries(ret.roll_outcomes || {}).filter(([, o]) => o.back_pending).map(([id]) => id);
  const run = async (key, fn) => {
    setBusy(key); setMsg("");
    try { await fn(); if (onChanged) await onChanged(); } catch (e) { setMsg(apiErrorText(e, "Gagal.")); } finally { setBusy(""); }
  };
  const lengkapi = (id) => run(id, async () => {
    const isi = tunai?.id === id ? { refund_account_id: rekening } : {};
    try {
      await axios.post(`${API}/sales-returns/${ret.id}/roll-settlement/${id}/complete`, isi);
      setTunai(null);
    } catch (e) {
      const d = e?.response?.data?.detail;
      if (d?.code === "PILIH_REKENING_REFUND") { setRekening(""); setTunai({ id, cashType: d.cash_type || "" }); }
      throw e;
    }
  });
  return (
    <Panel icon={Layers} title={`Penyelesaian per roll · ${events.length}`} testId="return-roll-settlements">
      <div className="space-y-2.5 text-fs-12">
        {events.map((e) => (
          <div key={e.id} className="rounded-lg border border-kn-divider p-2.5" data-testid={`roll-settlement-${e.seq}`}>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold">P{e.seq} · {e.status === "done" ? (e.credit_note_number || "tanpa Nota Kredit") : "Belum tuntas"}</span>
              <span className="text-fs-12 text-kn-text-2">{fmtDateTime(e.at)} · {e.by}{e.decision_note ? ` · ${e.decision_note}` : ""}</span>
            </div>
            <ul className="mt-1 space-y-0.5">
              {(e.plan?.rolls || []).map((r) => (
                <li key={r.roll_id} className="flex flex-wrap justify-between gap-2">
                  <span><b className="font-mono">{r.roll_no}</b> · {r.outcome_label}
                    {r.qty_stock ? ` · ke stok ${formatQty(r.qty_stock)} ${r.unit}` : ""}
                    {r.qty_cut ? ` · dipotong ${formatQty(r.qty_cut)} ${r.unit}` : ""}
                    {r.qty_back ? ` · kembali ke pelanggan ${formatQty(r.qty_back)} ${r.unit}` : ""}</span>
                  <span className="tabular-nums">{formatCurrency(r.credit_amount)}</span>
                </li>))}
            </ul>
            {(e.plan?.split || []).length > 0 && (
              <p className="mt-1 text-fs-12 text-kn-text">
                Nota Kredit {formatCurrency(e.plan.gross_amount)} → {e.plan.split.map((x) => `${x.label} ${formatCurrency(x.amount)}`).join(" · ")}
              </p>
            )}
            {tunai?.id === e.id && (
              <CashAccountField entityId={ret.entity_id} cashType={tunai.cashType} value={rekening} onChange={setRekening} onState={setRekeningState}
                label="Rekening pengembalian dana" testId="roll-settlement-refund-bank-account" className="mt-2 w-full max-w-md" />
            )}
            {e.status !== "done" && canApprove && (
              <button type="button" className="secondary-button mt-1.5 text-xs" data-testid={`roll-settlement-complete-${e.seq}`}
                disabled={!!busy || (tunai?.id === e.id && cashAccountBlocked(rekeningState, rekening))} onClick={() => lengkapi(e.id)}>
                <RefreshCw size={12} /> Lengkapi penyelesaian P{e.seq}
              </button>
            )}
          </div>
        ))}
        {back.length > 0 && (
          <div className="rounded-lg border border-kn-warning-text bg-kn-warning-soft p-2.5" data-testid="roll-settlement-back">
            <p>Roll menunggu dikirim balik ke pelanggan: {back.map((id) => `${rollNo[id]?.roll_no || id} (${rollNo[id]?.outcome_label || ""})`).join(", ")}</p>
            {canShip && (
              <button type="button" className="primary-button mt-1.5 text-xs" data-testid="roll-settlement-back-btn" disabled={!!busy}
                onClick={() => run("back", () => axios.post(`${API}/sales-returns/${ret.id}/roll-settlement/back-shipment`, { roll_ids: back }))}>
                <Truck size={12} /> Buat SJ kirim balik
              </button>
            )}
          </div>
        )}
        {msg && <p className="text-kn-danger-text" data-testid="roll-settlement-error">{msg}</p>}
      </div>
    </Panel>
  );
}
