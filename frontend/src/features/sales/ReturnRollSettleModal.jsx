/** UAT 23 Okt (permintaan pemilik) — Selesaikan retur PER ROLL: outcome campuran & boleh bertahap.
 *  Tiap roll: Pengembalian Dana / Saldo pelanggan / Tukar Barang (roll kembali ke stok, qty aktual QC) · Cutloss (qty cacat
 *  catatan MD; potongan baik kembali ke pelanggan) · Diskon (nominal Finance) · Tolak klaim. Roll yang belum siap dibiarkan
 *  "Belum diputus" dan diputus di penyelesaian berikutnya. Nilai, pembagian dana & jurnal dihitung server
 *  (`/roll-settlement/preview` — fungsi yang sama dengan penyimpanan). */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { CheckCircle2, Loader2, Info, Layers } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { SettleValuePanel } from "./ReturnSettleModal";
import CashAccountField from "../../components/CashAccountField";   // PK-20 — rekening kas refund tunai
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { can } from "../../config/roles";
import { isQc2 } from "./returns/qc2Labels";   // RQC-T12

const NEGO = ["cutloss", "discount"];
const qty = (v, unit) => (v ? `${formatQty(v)} ${unit || ""}` : "—");

export default function ReturnRollSettleModal({ ret, currentUser, open, onClose, onDone }) {
  // RQC-T12 — retur qc2: Finance (`sales_return.post`) yang menyimpan; tanpa izin dialog hanya bisa dibaca.
  const readOnly = isQc2(ret) && !can(currentUser?.permissions, "sales_return", "post");
  const intent = useIntentKey("retur-roll");
  const [state, setState] = useState(null);
  const [loadErr, setLoadErr] = useState("");
  const [dec, setDec] = useState({});
  const [payout, setPayout] = useState("store_credit");
  const [cashAccounts, setCashAccounts] = useState([]);
  const [refundAccount, setRefundAccount] = useState("");
  const [refundAccountId, setRefundAccountId] = useState("");   // PK-20
  const [decisionNote, setDecisionNote] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [pv, setPv] = useState(null);
  const [pvErr, setPvErr] = useState("");
  const [pvBusy, setPvBusy] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    setState(null); setLoadErr(""); setDec({}); setErr(""); setPv(null);
    (async () => {
      try {
        const [r, acc] = await Promise.all([
          axios.get(`${API}/sales-returns/${ret.id}/roll-settlement`),
          axios.get(`${API}/gl/cash-accounts`).catch(() => ({ data: [] })),
        ]);
        if (!alive) return;
        setState(r.data);
        setCashAccounts(Array.isArray(acc.data) ? acc.data : []);
      } catch (e) { if (alive) setLoadErr(apiErrorText(e, "Data roll retur gagal dimuat.")); }
    })();
    return () => { alive = false; };
  }, [open, ret.id]);

  const chosen = Object.entries(dec).filter(([, v]) => v).map(([roll_id, outcome]) => ({ roll_id, outcome }));
  const hasNego = chosen.some((d) => NEGO.includes(d.outcome));
  const hasRefund = chosen.some((d) => d.outcome === "refund") || (hasNego && payout === "refund");
  const pvKey = JSON.stringify([chosen, hasNego ? payout : "", hasRefund ? refundAccount : ""]);
  useEffect(() => {
    const [rolls, po, acc] = JSON.parse(pvKey);
    if (!open || !rolls.length) { setPv(null); setPvErr(""); setPvBusy(false); return undefined; }
    let alive = true;
    setPvBusy(true);
    const t = setTimeout(async () => {
      try {
        const r = await axios.post(`${API}/sales-returns/${ret.id}/roll-settlement/preview`, { rolls, payout: po, refund_account_code: acc });
        if (alive) { setPv(r.data); setPvErr(""); }
      } catch (e) {
        if (alive) { setPv(null); setPvErr(apiErrorText(e, "Nilai penyelesaian belum bisa dihitung.")); }
      } finally { if (alive) setPvBusy(false); }
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [open, ret.id, pvKey]);

  if (!open) return null;
  const rows = state?.rows || [];
  const pvRoll = Object.fromEntries((pv?.rolls || []).map((r) => [r.roll_id, r]));
  const openRows = rows.filter((r) => !r.settled?.outcome);

  async function confirm() {
    if (busy || readOnly) return;   // klik ganda / tanpa izin
    setBusy(true); setErr("");
    try {
      const body = {
        rolls: chosen, payout: hasNego ? payout : "", refund_account_code: hasRefund ? refundAccount : "",
        ...(hasRefund && refundAccountId ? { refund_account_id: refundAccountId } : {}),
        decision_note: decisionNote, notes,
      };
      await intent.send(body, (k) => moneyPost(`${API}/sales-returns/${ret.id}/roll-settlement`, body, k));
      if (onDone) await onDone();
      onClose();
    } catch (e) {
      setErr(apiErrorText(e, "Penyelesaian gagal disimpan."));
    } finally { setBusy(false); }
  }

  // Fase 4 · R4 (L-03) — FormModal baku (dulu `.modal-overlay`/`.modal-card` 1040 px tanpa Esc/klik latar & tanpa
  // rupa HP): kepala & kaki tetap, badan bergulir; tabel roll bergulir DI DALAM pop-up; galat di kaki pop-up.
  return (
    <FormModal open={open} onClose={onClose} busy={busy} size="xl" icon={Layers} testId="roll-settle-modal"
      title={`Selesaikan Retur ${ret.number} — per roll`}
      subtitle="Pilih outcome tiap roll. Roll yang belum siap biarkan “Belum diputus” — diputus di penyelesaian berikutnya."
      footer={(
        <>
          {err && <p role="alert" className="mb-2 rounded-md bg-kn-danger-soft px-2.5 py-1.5 text-fs-12 text-kn-danger-text" data-testid="roll-settle-error">{err}</p>}
          <div className="flex flex-wrap items-center justify-end gap-2">
            <button type="button" className="secondary-button" onClick={onClose} disabled={busy}>Batal</button>
            {readOnly && <span className="mr-auto text-fs-12 text-kn-text-2" data-testid="roll-settle-readonly">Hanya Finance (izin posting retur) yang dapat menyimpan penyelesaian.</span>}
            {!readOnly && <button type="button" data-testid="roll-settle-confirm" className="primary-button" disabled={busy || !chosen.length || !!pv?.blocked || pvBusy || !pv}
              onClick={confirm}>
              {busy ? <Loader2 size={13} className="spin" /> : <CheckCircle2 size={13} />} Simpan penyelesaian ({chosen.length} roll)
            </button>}
          </div>
        </>
      )}>
      {loadErr && <p className="rounded-md bg-kn-danger-soft px-2.5 py-1.5 text-fs-12 text-kn-danger-text" data-testid="roll-settle-load-error">{loadErr}</p>}
      {!state && !loadErr && <p className="text-fs-12 text-kn-text-2"><Loader2 size={13} className="spin mr-1 inline" />Memuat roll…</p>}

      {state && (
        <div className="section-card overflow-x-auto" style={{ margin: 0 }}>
          <table className="data-table" data-testid="roll-settle-table">
            <thead>
              <tr><th>Roll</th><th>Barang</th><th>QC aktual</th><th>Outcome</th>
                <th className="text-right">Ke stok</th><th className="text-right">Dipotong</th>
                <th className="text-right">Kembali ke pelanggan</th><th className="text-right">Nilai (DPP)</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const done = r.settled?.outcome;
                const p = done ? r.settled : pvRoll[r.roll_id];
                const off = (r.options || []).filter((o) => !o.ok);
                return (
                  <tr key={r.roll_id} data-testid={`roll-settle-row-${r.roll_no}`} className={done ? "opacity-70" : ""}>
                    <td className="font-mono text-fs-12 font-semibold">{r.roll_no}</td>
                    <td className="text-fs-12">{r.product_name}</td>
                    <td className="text-fs-12 tabular-nums">{qty(r.actual_qty, r.unit)}{r.grade ? ` · ${r.grade}` : ""}</td>
                    <td style={{ minWidth: 190 }}>
                      {done ? (
                        <span className="text-fs-12 font-semibold text-kn-success-text" data-testid={`roll-settle-done-${r.roll_no}`}>
                          <CheckCircle2 size={12} className="mr-1 inline" />P{r.settled.seq} · {r.settled.outcome_label}
                        </span>
                      ) : (
                        <>
                          <KNSelect data-testid={`roll-settle-outcome-${r.roll_no}`} searchable={false} value={dec[r.roll_id] || ""}
                            onValueChange={(v) => setDec((d) => ({ ...d, [r.roll_id]: v }))}
                            options={[{ value: "", label: "Belum diputus" }, ...(r.options || []).filter((o) => o.ok).map((o) => ({ value: o.value, label: o.label }))]} />
                          {off.length > 0 && (
                            <p className="mt-0.5 text-fs-12 leading-snug text-kn-text-2" title={off.map((o) => `${o.label}: ${o.why}`).join("\n")}>
                              <Info size={10} className="mr-0.5 inline" />Belum bisa: {off.map((o) => o.label).join(", ")}
                            </p>
                          )}
                        </>
                      )}
                    </td>
                    <td className="text-right text-fs-12 tabular-nums">{p ? qty(p.qty_stock, r.unit) : "—"}</td>
                    <td className="text-right text-fs-12 tabular-nums">{p ? qty(p.qty_cut, r.unit) : "—"}{p?.qty_cut && r.cut_treatment ? ` (${r.cut_treatment === "bs" ? "BS" : "dibuang"})` : ""}</td>
                    <td className="text-right text-fs-12 tabular-nums">{p ? qty(p.qty_back, r.unit) : "—"}</td>
                    <td className="text-right text-fs-12 tabular-nums">{p ? formatCurrency(p.credit_amount) : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!openRows.length && <p className="p-2 text-fs-12 text-kn-success-text">Semua roll sudah diputus.</p>}
        </div>
      )}

      {hasNego && (
        <div className="mt-3 flex flex-wrap items-center gap-4 text-xs" data-testid="roll-settle-payout">
          <span className="font-semibold">Kompensasi cutloss/diskon:</span>
          {[["store_credit", "Jadi saldo"], ["refund", "Refund tunai"], ["", "Kurangi piutang SO asal saja"]].map(([v, l]) => (
            <label key={v || "ar"} className="inline-flex items-center gap-1">
              <input type="radio" name="roll-payout" data-testid={`roll-settle-payout-${v || "ar"}`} checked={payout === v} onChange={() => setPayout(v)} /> {l}
            </label>))}
        </div>
      )}
      {hasRefund && (
        <div className="mt-3 w-full max-w-md text-xs" data-testid="roll-settle-refund-account">
          <span className="field-label">Akun Kas/Bank pengembalian dana</span>
          <KNSelect className="field w-full" value={refundAccount} onValueChange={setRefundAccount} searchable={false}
            options={[{ value: "", label: "Default — 1-1100 Kas Besar / Bank" }, ...cashAccounts.map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` }))]} />
          <CashAccountField entityId={ret.entity_id} cashType={refundAccount === "1-1110" ? "kas_kecil" : "kas_besar"}
            value={refundAccountId} onChange={setRefundAccountId} label="Rekening pengembalian dana"
            testId="roll-settle-refund-bank-account" className="mt-2" />
        </div>
      )}

      <SettleValuePanel pv={pv} err={pvErr} busy={pvBusy} />

      <input data-testid="roll-settle-decision-note" className="field mt-3 w-full"
        placeholder="Bukti keputusan (mis. ACC Pak Budi via WA 12/10)" value={decisionNote} onChange={(e) => setDecisionNote(e.target.value)} />
      <textarea className="textarea mt-3" rows={2} placeholder="Catatan penyelesaian (opsional)..." value={notes} onChange={(e) => setNotes(e.target.value)} />
    </FormModal>
  );
}
