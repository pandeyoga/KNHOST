import { useCallback, useEffect, useState } from "react";
import { Scissors } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import { canCurrent } from "../../config/roles";
import CutlossSplitPanel from "./CutlossSplitPanel";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { Panel } from "../../components/DetailParts";
import MoneyInput from "../../components/MoneyInput";
import DecimalInput from "../../components/DecimalInput";

// 23 Okt — formatter baku (dulu toLocaleString tanpa batas desimal → "Rp 20.998,967").
const rp = (v) => formatCurrency(v);
const TERMINAL = ["refund_settled", "credit_settled", "nego_settled", "settled", "rejected", "cancelled"];

// UAT 23 Okt — roll dipilih dari roll klaim retur (dulu teks bebas: nomor roll yang diketik terkirim sebagai id roll,
// sehingga "Pecah roll" selalu gagal "Roll tidak ada di gudang").
const rollOpts = (ret, pid) => {
  const it = (ret.items || []).find((x) => x.product_id === pid) || {};
  return (it.roll_ids || []).map((id) => ({ value: id, label: (it.roll_nos || {})[id] || id }));
};
const onlyRoll = (ret, pid) => { const r = rollOpts(ret, pid); return r.length === 1 ? r[0].value : ""; };

function CutlossForm({ ret, onDone }) {
  const opts = (ret.items || []).map((it) => ({ value: it.product_id, label: it.product_name || it.product_id }));
  const [f, setF] = useState({ product_id: opts[0]?.value || "", defect_yard: "", roll_id: onlyRoll(ret, opts[0]?.value), note: "",
    defect_from: "", defect_to: "", treatment: "" });
  const rolls = rollOpts(ret, f.product_id);
  const [err, setErr] = useState("");
  const submit = async () => {
    setErr("");
    const pos = f.defect_from !== "" && f.defect_to !== "" ? { defect_from: Number(f.defect_from), defect_to: Number(f.defect_to) } : { defect_from: null, defect_to: null };
    try { await axios.post(`${API}/sales-returns/${ret.id}/cutloss`, { ...f, ...pos, defect_yard: Number(f.defect_yard) || 0 }); setF({ ...f, defect_yard: "", note: "", defect_from: "", defect_to: "" }); onDone(); }
    catch (e) { setErr(apiErrorText(e)); }
  };
  return (
    <div className="space-y-3 rounded-md bg-kn-neutral-soft p-3 text-fs-13" data-testid="cutloss-record-form">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <label className="block"><span className="field-label">Barang</span>
          <KNSelect data-testid="cutloss-product" className="field w-full" value={f.product_id} options={opts} searchable={false}
            onValueChange={(v) => setF({ ...f, product_id: v, roll_id: onlyRoll(ret, v) })} /></label>
        <label className="block"><span className="field-label">Jumlah cacat (yard)</span>
          <DecimalInput data-testid="cutloss-defect-yard" min={0} className="field w-full" value={f.defect_yard} onChange={(v) => setF({ ...f, defect_yard: v })} /></label>
        <label className="block"><span className="field-label">Roll (wajib bila roll dipecah)</span>
          <KNSelect data-testid="cutloss-roll" className="field w-full" value={f.roll_id} searchable={false} onValueChange={(v) => setF({ ...f, roll_id: v })}
            options={[{ value: "", label: "Kain tetap di pelanggan" }, ...rolls]} /></label>
        <div><span className="field-label">Posisi cacat, yard awal sampai akhir (opsional)</span>
          <span className="flex gap-2"><DecimalInput data-testid="cutloss-defect-from" aria-label="Cacat dari yard" min={0} className="field w-full" placeholder="dari" value={f.defect_from} onChange={(v) => setF({ ...f, defect_from: v })} />
            <DecimalInput data-testid="cutloss-defect-to" aria-label="Cacat sampai yard" min={0} className="field w-full" placeholder="sampai" value={f.defect_to} onChange={(v) => setF({ ...f, defect_to: v })} /></span></div>
        <fieldset data-testid="cutloss-treatment"><legend className="field-label">Potongan cacat</legend>
          <span className="flex min-h-touch flex-wrap items-center gap-4">{[["bs", "Masuk stok BS"], ["dispose", "Dibuang"]].map(([v, l]) => (
            <label key={v} className="flex items-center gap-1.5"><input type="radio" name="cutloss-treatment" data-testid={`cutloss-treatment-${v}`} checked={f.treatment === v} onChange={() => setF({ ...f, treatment: v })} />{l}</label>))}</span></fieldset>
        <label className="block"><span className="field-label">Catatan QC (opsional)</span>
          <input data-testid="cutloss-note" className="field w-full" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
      </div>
      <ErrorNotice message={err} testId="cutloss-record-error" />
      <Button testId="cutloss-record-submit" onClick={submit}>Catat jumlah cacat</Button>
    </div>
  );
}

function DecideForm({ ret, pv, onDone }) {
  const photos = (ret.attachments || []).filter((a) => !a.is_deleted && /^(image|video)\//.test(a.content_type || ""));
  const [disc, setDisc] = useState({});
  const [ev, setEv] = useState([]);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const cutPids = [...new Set(pv.cutloss.map((c) => c.product_id))];
  // Nominal disarankan = harga transaksi × qty cacat; berhenti mengikuti qty begitu Finance mengetik nominal sendiri.
  const setQty = (it, qty) => setDisc((d) => {
    const cur = d[it.product_id] || {};
    const price = Number(it.unit_price_est) || 0;
    const amount = cur.manual || !price ? cur.amount : (Number(qty) > 0 ? String(Math.round(Number(qty) * price)) : "");
    return { ...d, [it.product_id]: { ...cur, qty, amount } };
  });
  const submit = async () => {
    setErr("");
    const lines = [...cutPids.map((pid) => ({ kind: "cutloss", product_id: pid })),
      ...Object.entries(disc).filter(([, v]) => Number(v.qty) > 0 || Number(v.amount) > 0)
        .map(([pid, v]) => ({ kind: "discount", product_id: pid, qty: Number(v.qty), amount: Number(v.amount), evidence_ids: ev }))];
    try { await axios.post(`${API}/sales-returns/${ret.id}/compensation`, { lines, note }); onDone(); }
    catch (e) { setErr(apiErrorText(e)); }
  };
  return (
    <div className="space-y-3 border-t border-kn-divider pt-3 text-fs-13" data-testid="compensation-decide-form">
      {(ret.items || []).map((it) => (
        <div key={it.product_id} className="grid grid-cols-1 items-end gap-3 sm:grid-cols-3">
          <span><b>{it.product_name || it.product_id}</b>
            {/* Cek UI UAT v3 (S14) — dulu harga transaksi tak terlihat: Finance menghitung nominal diskon manual. */}
            {Number(it.unit_price_est) > 0 && <span className="block text-fs-12 text-kn-text-2" data-testid={`discount-price-${it.product_id}`}>harga transaksi {rp(it.unit_price_est)}/{it.unit}</span>}</span>
          <label className="block"><span className="field-label">Jumlah cacat yang didiskon ({it.unit})</span>
            <DecimalInput data-testid={`discount-qty-${it.product_id}`} className="field w-full" value={disc[it.product_id]?.qty || ""}
                   onChange={(v) => setQty(it, v)} /></label>
          <label className="block"><span className="field-label">Nominal diskon (Rp)</span>
            <MoneyInput testId={`discount-amount-${it.product_id}`} showPreview={false} className="field w-full" value={disc[it.product_id]?.amount || ""}
                   onChange={(v) => setDisc({ ...disc, [it.product_id]: { ...disc[it.product_id], amount: v, manual: true } })} /></label>
        </div>
      ))}
      {photos.length > 0 && (
        <fieldset><legend className="field-label">Bukti foto atau video</legend>
          <span className="flex flex-wrap gap-x-4">
            {photos.map((a) => (
              <label key={a.id} className="inline-flex min-h-touch items-center gap-1.5">
                <input type="checkbox" data-testid={`compensation-evidence-${a.id}`} checked={ev.includes(a.id)}
                       onChange={() => setEv(ev.includes(a.id) ? ev.filter((i) => i !== a.id) : [...ev, a.id])} /> {a.filename}
              </label>))}
          </span>
        </fieldset>
      )}
      <label className="block"><span className="field-label">Catatan keputusan Finance (wajib)</span>
        <input data-testid="compensation-note" className="field w-full" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <ErrorNotice message={err} testId="compensation-decide-error" />
      <Button jenis="utama" testId="compensation-decide-submit" onClick={submit}>Putuskan nilai</Button>
    </div>
  );
}

// LN-092 — cutloss (qty cacat dari QC) & diskon nominal; nilai diputus Finance, selesai sebagai Nego.
export default function ReturnCompensationPanel({ ret, canApprove, onChanged }) {
  const [pv, setPv] = useState(null);
  const [msg, setMsg] = useState("");
  const [payout, setPayout] = useState("store_credit");
  const load = useCallback(() => axios.get(`${API}/sales-returns/${ret.id}/compensation`).then((r) => setPv(r.data)).catch(() => setPv(null)), [ret.id]);
  useEffect(() => { load(); }, [load, ret.updated_at]);
  if (!pv) return null;
  const terminal = TERMINAL.includes(ret.status);
  const comp = pv.compensation || {};
  const decided = comp.status === "decided";
  const refresh = () => { load(); onChanged?.(); };
  const photoOnly = decided && comp.lines.every((x) => x.kind === "discount" && x.evidence_ids?.length) && ret.status === "approved";
  const settle = async () => {
    setMsg("");
    try { await axios.post(`${API}/sales-returns/${ret.id}/settle`, { outcome: "nego", decision_note: comp.note, payout }); refresh(); }
    catch (e) { setMsg(apiErrorText(e)); }
  };
  const revoke = async () => { setMsg(""); try { await axios.delete(`${API}/sales-returns/${ret.id}/compensation`); refresh(); } catch (e) { setMsg(apiErrorText(e)); } };
  const KOLOM = [
    { key: "produk", header: "Barang", mobile: "title", wrap: true, render: (c) => c.product_name },
    { key: "roll", header: "Roll", mobile: "subtitle", render: (c) => c.roll_id || "—" },
    { key: "cacat", header: "Cacat (yard)", align: "right", render: (c) => formatQty(c.defect_yard) },
    { key: "qty", header: "Dikompensasi", align: "right", render: (c) => `${formatQty(c.qty)} ${c.unit_base}${c.converted ? " (dikonversi)" : ""}` },
    { key: "harga", header: "Harga neto", align: "right", render: (c) => rp(c.unit_price) },
    { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (c) => <b>{rp(c.amount)}</b> },
    { key: "oleh", header: "Dicatat oleh", render: (c) => c.recorded_by || "—" },
    { key: "potongan", header: "Potongan roll", wrap: true, mobileWrap: true, render: (c) => <CutlossSplitPanel ret={ret} c={c} onDone={refresh} /> },
  ];
  return (
    <Panel icon={Scissors} title="Potongan cacat dan diskon" testId="return-compensation-panel">
      <div className="space-y-3 text-fs-13">
        <p className="text-kn-text-2">{pv.basis}</p>
        {pv.cutloss.length > 0 && <ResponsiveTable testId="cutloss-table" columns={KOLOM} rows={pv.cutloss} rowKey="id" rowTestId={(c) => `cutloss-row-${c.id}`} what="potongan" cardFields={6} />}
        {!terminal && !decided && canCurrent("sales_return", "record_cutloss") && <CutlossForm ret={ret} onDone={refresh} />}
        {decided ? (
          <div className="space-y-2 rounded-md bg-kn-neutral-soft p-3" data-testid="compensation-decided">
            <p><b>Diputus Finance: {rp(comp.total)}</b> <span className="text-kn-text-2">oleh {comp.decided_by}</span></p>
            <ul>{comp.lines.map((x, i) => <li key={i}>{x.kind === "cutloss" ? "Potongan cacat" : "Diskon"} {x.product_name}, {formatQty(x.qty)} {x.unit}: {rp(x.amount)}</li>)}</ul>
            <p className="text-kn-text-2">{comp.note}</p>
            {!terminal && (
              <div className="flex flex-wrap items-end gap-2">
                {photoOnly && canApprove && (
                  <label className="block w-56"><span className="field-label">Untuk pelanggan</span>
                    <KNSelect data-testid="compensation-payout" className="field w-full" value={payout} onValueChange={setPayout} searchable={false}
                      options={[{ value: "store_credit", label: "Jadi saldo" }, { value: "refund", label: "Refund tunai" }, { value: "", label: "Kurangi piutang pesanan asal" }]} /></label>)}
                {photoOnly && canApprove && <Button jenis="utama" testId="compensation-settle-photo" onClick={settle}>Selesaikan diskon tanpa barang kembali</Button>}
                {canCurrent("sales_return", "decide_compensation") && <Button testId="compensation-revoke" onClick={revoke}>Batalkan keputusan</Button>}
              </div>
            )}
            {!terminal && !photoOnly && <p className="text-kn-text-2">Sesudah QC, tekan Selesaikan lalu pilih Nego.</p>}
          </div>
        ) : (!terminal && canCurrent("sales_return", "decide_compensation") && <DecideForm ret={ret} pv={pv} onDone={refresh} />)}
        <ErrorNotice message={msg} testId="compensation-msg" />
      </div>
    </Panel>
  );
}
