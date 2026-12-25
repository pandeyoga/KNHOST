/** UAT 23 Okt (permintaan pemilik) — Selesaikan retur PER ROLL: outcome campuran & boleh bertahap.
 *  Tiap roll: Pengembalian Dana / Saldo pelanggan / Tukar Barang (roll kembali ke stok, qty aktual QC) · Cutloss (qty cacat
 *  catatan MD; potongan baik kembali ke pelanggan) · Diskon (nominal Finance) · Tolak klaim. Roll yang belum siap dibiarkan
 *  "Belum diputus" dan diputus di penyelesaian berikutnya. Nilai, pembagian dana & jurnal dihitung server
 *  (`/roll-settlement/preview` — fungsi yang sama dengan penyimpanan). */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Layers } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { PilihanKompensasi, SettleValuePanel } from "./ReturnSettleModal";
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

  const hasil = (r) => (r.settled?.outcome ? r.settled : pvRoll[r.roll_id]);
  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (r) => <span><b>{r.roll_no}</b><span className="block text-fs-12 font-normal text-kn-text-2">{r.product_name}</span></span> },
    { key: "qc", header: "Hasil QC", align: "right", render: (r) => `${qty(r.actual_qty, r.unit)}${r.grade ? `, grade ${r.grade}` : ""}` },
    { key: "outcome", header: "Penyelesaian", wrap: true, mobileWrap: true, priority: 1, render: (r) => {
      if (r.settled?.outcome) return <span className="text-kn-success-text" data-testid={`roll-settle-done-${r.roll_no}`}>P{r.settled.seq} · {r.settled.outcome_label}</span>;
      const off = (r.options || []).filter((o) => !o.ok);
      return (
        <div className="min-w-[190px]">
          <KNSelect data-testid={`roll-settle-outcome-${r.roll_no}`} className="field w-full" aria-label={`Penyelesaian roll ${r.roll_no}`} searchable={false} value={dec[r.roll_id] || ""}
            onValueChange={(v) => setDec((d) => ({ ...d, [r.roll_id]: v }))}
            options={[{ value: "", label: "Belum diputus" }, ...(r.options || []).filter((o) => o.ok).map((o) => ({ value: o.value, label: o.label }))]} />
          {off.length > 0 && <p className="mt-0.5 text-fs-12 text-kn-text-2" title={off.map((o) => `${o.label}: ${o.why}`).join("\n")}>Belum bisa: {off.map((o) => o.label).join(", ")}</p>}
        </div>
      );
    } },
    { key: "stok", header: "Ke stok", align: "right", render: (r) => { const p = hasil(r); return p ? qty(p.qty_stock, r.unit) : "—"; } },
    { key: "potong", header: "Dipotong", align: "right", render: (r) => { const p = hasil(r); return p ? `${qty(p.qty_cut, r.unit)}${p.qty_cut && r.cut_treatment ? ` (${r.cut_treatment === "bs" ? "BS" : "dibuang"})` : ""}` : "—"; } },
    { key: "kembali", header: "Kembali ke pelanggan", align: "right", render: (r) => { const p = hasil(r); return p ? qty(p.qty_back, r.unit) : "—"; } },
    { key: "nilai", header: "Nilai (DPP)", align: "right", mobile: "amount", render: (r) => { const p = hasil(r); return p ? formatCurrency(p.credit_amount) : "—"; } },
  ];
  return (
    <FormModal open={open} onClose={onClose} busy={busy} size="xl" icon={Layers} testId="roll-settle-modal"
      title={`Selesaikan retur ${ret.number} per roll`}
      subtitle="Pilih penyelesaian tiap roll. Roll yang belum siap biarkan “Belum diputus”; bisa diselesaikan nanti."
      footer={({ tutup }) => (
        <>
          <ErrorNotice message={err} testId="roll-settle-error" />
          {readOnly && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="roll-settle-readonly">Hanya Finance (izin posting retur) yang dapat menyimpan penyelesaian.</p>}
          <div className="kn-modal-actions">
            <Button onClick={tutup} disabled={busy}>Batal</Button>
            {!readOnly && <Button jenis="utama" testId="roll-settle-confirm" sibuk={busy} disabled={!chosen.length || !!pv?.blocked || pvBusy || !pv}
              onClick={confirm}>Simpan penyelesaian ({chosen.length} roll)</Button>}
          </div>
        </>
      )}>
      <ErrorNotice message={loadErr} testId="roll-settle-load-error" />
      {!loadErr && <ResponsiveTable testId="roll-settle-table" columns={KOLOM} rows={rows} rowKey="roll_id" rowTestId={(r) => `roll-settle-row-${r.roll_no}`}
        rowClassName={(r) => (r.settled?.outcome ? "opacity-70" : "")} what="roll" loading={!state} cardFields={6} />}
      {state && !openRows.length && <p className="mt-2 text-fs-13 text-kn-success-text">Semua roll sudah diputus.</p>}

      <div className="mt-3 space-y-3">
        {hasNego && <PilihanKompensasi testId="roll-settle-payout" itemTestId="roll-settle-payout" value={payout} onChange={setPayout} />}
        {hasRefund && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="roll-settle-refund-account">
            <div>
              <span className="field-label">Akun kas atau bank pengembalian dana</span>
              <KNSelect className="field w-full" value={refundAccount} onValueChange={setRefundAccount} searchable={false} aria-label="Akun kas atau bank pengembalian dana"
                options={[{ value: "", label: "Bawaan (1-1100 Kas Besar / Bank)" }, ...cashAccounts.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))]} />
            </div>
            <CashAccountField entityId={ret.entity_id} cashType={refundAccount === "1-1110" ? "kas_kecil" : "kas_besar"}
              value={refundAccountId} onChange={setRefundAccountId} label="Rekening pengembalian dana"
              testId="roll-settle-refund-bank-account" />
          </div>
        )}
      </div>

      <SettleValuePanel pv={pv} err={pvErr} busy={pvBusy} />

      <div className="mt-3 space-y-3">
        <label className="block"><span className="field-label">Bukti keputusan (opsional)</span>
          <input data-testid="roll-settle-decision-note" className="field w-full" placeholder="Contoh: disetujui Pak Budi lewat WA 12/10" value={decisionNote} onChange={(e) => setDecisionNote(e.target.value)} /></label>
        <label className="block"><span className="field-label">Catatan penyelesaian (opsional)</span>
          <textarea className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      </div>
    </FormModal>
  );
}
