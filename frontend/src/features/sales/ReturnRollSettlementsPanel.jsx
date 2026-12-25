/** UAT 23 Okt — riwayat PENYELESAIAN PER ROLL: tiap penyelesaian (P1, P2, …) dengan Nota Kredit, outcome & qty per roll,
 *  pembagian dana. Roll Diskon/Tolak klaim yang sempat diterima gudang → [Buat SJ kirim balik]. Penyelesaian yang terhenti
 *  dilengkapi dari layar utama retur (`ReturnSettlementResume`), bukan dari tab ini. */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Layers } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Panel } from "../../components/DetailParts";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { fmtDateTime } from "./ReturnShared";
import { isQc2 } from "./returns/qc2Labels";

export default function ReturnRollSettlementsPanel({ ret, canShip, onChanged }) {
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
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
  return (
    <Panel icon={Layers} title={`Penyelesaian per roll (${events.length})`} testId="return-roll-settlements">
      <div className="space-y-3 text-fs-13">
        <div className="divide-y divide-kn-divider">
          {events.map((e) => (
            <div key={e.id} className="py-2 first:pt-0 last:pb-0" data-testid={`roll-settlement-${e.seq}`}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <b>P{e.seq} · {e.status === "done" ? (e.credit_note_number || "tanpa nota kredit") : "Belum tuntas"}</b>
                <span className="text-fs-12 text-kn-text-2">{fmtDateTime(e.at)}, {e.by}{e.decision_note ? `. ${e.decision_note}` : ""}</span>
              </div>
              <ul className="mt-1 space-y-0.5">
                {(e.plan?.rolls || []).map((r) => (
                  <li key={r.roll_id} className="flex flex-wrap justify-between gap-x-3">
                    <span>{[`${r.roll_no}: ${r.outcome === "store_credit" ? "Saldo pelanggan" : r.outcome_label}`, r.qty_stock && `${formatQty(r.qty_stock)} ${r.unit} ke stok`, r.qty_cut && `${formatQty(r.qty_cut)} ${r.unit} dipotong`,
                      r.qty_back && `${formatQty(r.qty_back)} ${r.unit} kembali ke pelanggan`].filter(Boolean).join(", ")}</span>
                    <span className="tabular-nums">{formatCurrency(r.credit_amount)}</span>
                  </li>))}
              </ul>
              {(e.plan?.split || []).length > 0 && (
                <p className="mt-1 text-kn-text-2">
                  Nota kredit {formatCurrency(e.plan.gross_amount)}: {e.plan.split.map((x) => `${x.label} ${formatCurrency(x.amount)}`).join(", ")}
                </p>
              )}
            </div>
          ))}
        </div>
        {back.length > 0 && (
          <div className="notice-bar warning" data-testid="roll-settlement-back">
            <div className="space-y-2">
              <p>Roll menunggu dikirim balik ke pelanggan: {back.map((id) => `${rollNo[id]?.roll_no || id} (${rollNo[id]?.outcome_label || ""})`).join(", ")}</p>
              {canShip && (
                <Button kecil testId="roll-settlement-back-btn" sibuk={!!busy}
                  onClick={() => run("back", () => axios.post(`${API}/sales-returns/${ret.id}/roll-settlement/back-shipment`, { roll_ids: back }))}>Buat surat jalan kirim balik</Button>
              )}
            </div>
          </div>
        )}
        <ErrorNotice message={msg} testId="roll-settlement-error" />
      </div>
    </Panel>
  );
}
