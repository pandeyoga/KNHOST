import { useState } from "react";
import { Undo2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { diffMoney, formatCurrency, formatQty, sumMoney, formatDecimal } from "../../../utils/formatters";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";

/** P05 DEC-13 + L00 — order batal: bahan tetap di mitra sampai retur (seluruh/sebagian roll) dicatat. */
export function MakloonReturnHistory({ step }) {
  const returns = step.material_returns || [];
  if (!returns.length) return null;
  return (
    <ul className="mt-1 text-fs-12 text-kn-neutral" data-testid={`mko-return-history-${step.seq}`}>
      {returns.map((r, i) => <li key={i}>Retur {i + 1}: {formatQty(r.qty)} {step.input_unit} · {r.rolls} roll{(r.split || []).length ? ` (${r.split.length} dipecah)` : ""} · {formatCurrency(r.value)} — {r.reason}</li>)}
    </ul>
  );
}

export default function MakloonReturnMaterial({ mkoId, step, canAct, canLoss, canTol, onDone, onError }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [rolls, setRolls] = useState([]);
  const [picked, setPicked] = useState({});
  const [part, setPart] = useState({});   // L04 — qty kembali per roll (kosong = seluruh roll)
  const [tol, setTol] = useState(null);
  const [ctol, setCtol] = useState(null);
  const [tolEdit, setTolEdit] = useState("");
  const returns = step.material_returns || [];
  const valueLeft = diffMoney(step.material_value, sumMoney([...returns,
    ...(step.material_losses || []).filter((x) => x.status === "posted")].map((x) => x.value)));

  async function openForm() {
    setOpen(true);
    try {
      const { data } = await axios.get(`${API}/makloon-orders/${mkoId}/steps/${step.seq}/partner-rolls`);
      setRolls(data.rolls || []);
      setTol(data.tolerance_pct ?? null);
      setCtol(data.contract_tolerance_pct ?? null);
      setTolEdit((cur) => (cur === "" ? teksBaku(data.tolerance_pct ?? "") : cur));
      setPicked(Object.fromEntries((data.rolls || []).map((r) => [r.id, true])));
    } catch (e) { onError?.(e.response?.data?.detail || "Gagal memuat roll di mitra."); }
  }

  const ids = Object.keys(picked).filter((k) => picked[k]);
  const num = (x) => (String(x ?? "").trim() === "" ? NaN : parseDecimal(x));
  const partQty = (r) => { const v = num(part[r.id]); return v > 0 && v < Number(r.length_remaining || 0) ? v : null; };
  const qty = rolls.filter((r) => picked[r.id]).reduce((a, r) => a + (partQty(r) ?? Number(r.length_remaining || 0)), 0);
  const splitCount = rolls.filter((r) => picked[r.id] && partQty(r) != null).length;
  const badPart = rolls.filter((r) => picked[r.id] && String(part[r.id] ?? "").trim() !== "" && partQty(r) == null
    && num(part[r.id]) !== Number(r.length_remaining || 0));

  async function saveTol(value) {
    setBusy(true);
    try {
      const n = String(value).trim() === "" ? NaN : parseDecimal(value);
      if (Number.isNaN(n) || n < 0 || n > 100) { onError?.("Toleransi harus angka 0–100%."); return; }
      await axios.post(`${API}/makloon-orders/${mkoId}/steps/${step.seq}/tolerance`, { tolerance_pct: n, reason: reason.trim() || "Penyesuaian toleransi susut" });
      setTol(n);
      await onDone?.();
    } catch (e) { onError?.(e.response?.data?.detail || "Gagal mengubah toleransi."); }
    finally { setBusy(false); }
  }

  async function submit(kind = "return") {
    setBusy(true);
    try {
      const sel = rolls.filter((r) => picked[r.id]);
      const body = { reason: reason.trim(), roll_ids: sel.filter((r) => partQty(r) == null).map((r) => r.id), partial: sel.filter((r) => partQty(r) != null).map((r) => ({ roll_id: r.id, qty: partQty(r) })) };
      await axios.post(`${API}/makloon-orders/${mkoId}/steps/${step.seq}/${kind === "loss" ? "material-loss" : "return-material"}`, body);
      setOpen(false); setReason(""); await onDone?.();
    } catch (e) { onError?.(e.response?.data?.detail || (kind === "loss" ? "Gagal mencatat susut." : "Gagal mencatat retur bahan.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="mt-2 rounded-lg border border-kn-divider bg-kn-warning-soft p-2.5 text-fs-12" data-testid={`mko-await-return-${step.seq}`}>
      <p className="text-kn-warning-text">
        Order dibatalkan, tetapi bahan <b>{formatQty(step.subcon_qty)} {step.input_unit}</b> ({formatCurrency(valueLeft)}) masih di
        {" "}{step.makloon_name || "mitra"}. WIP tetap tercatat sampai retur bahan dicatat.
      </p>
      <MakloonReturnHistory step={step} />
      {(canAct || canLoss) && !open && (
        <button data-testid={`mko-return-open-${step.seq}`} onClick={openForm} className="secondary-button mt-2 !py-1.5 text-fs-12">
          <Undo2 size={12} /> Catat Retur / Susut Bahan
        </button>
      )}
      {(canAct || canLoss) && open && (
        <div className="mt-2 space-y-2">
          <div className="max-h-40 overflow-auto rounded border border-kn-divider bg-white p-1.5" data-testid={`mko-return-rolls-${step.seq}`}>
            {rolls.map((r) => (
              <label key={r.id} className="flex items-center gap-2 py-0.5">
                <input type="checkbox" checked={!!picked[r.id]} data-testid={`mko-return-roll-${r.id}`}
                  onChange={(e) => setPicked({ ...picked, [r.id]: e.target.checked })} />
                <span className="flex-1">{r.roll_no || r.id}{r.lot ? ` · LOT ${r.lot}` : ""} — {formatQty(r.length_remaining)} {r.unit || step.input_unit}</span>
                {canAct && picked[r.id] && <DecimalInput className="field !w-20 !py-0.5 text-fs-12" placeholder="semua" value={part[r.id] ?? ""}
                  title="Isi bila hanya sebagian panjang roll yang kembali (roll dipecah)" data-testid={`mko-return-partial-${r.id}`}
                  onChange={(v) => setPart({ ...part, [r.id]: v })} />}
              </label>
            ))}
            {!rolls.length && <p className="text-kn-text-2">Memuat roll…</p>}
          </div>
          <p data-testid={`mko-return-summary-${step.seq}`}>Dipilih {ids.length}/{rolls.length} roll · {formatQty(qty)} {step.input_unit}. Roll yang tidak dipilih tetap tercatat di mitra.{badPart.length > 0 && <b className="block text-kn-danger-text" data-testid={`mko-return-partial-error-${step.seq}`}> Qty sebagian tidak valid untuk {badPart.map((r) => r.roll_no || r.id).join(", ")} — isi angka &gt; 0 dan lebih kecil dari panjang roll, atau kosongkan untuk seluruh roll.</b>}{splitCount > 0 && ` ${splitCount} roll diproses sebagian: dipecah jadi roll baru (retur → masuk gudang; susut → dicatat hilang), sisanya tetap di mitra.`}</p>
          {canLoss && <p className="text-kn-text-2" data-testid={`mko-loss-tolerance-${step.seq}`}>Toleransi susut wajar (kontrak mitra × proses): <b>{tol ?? "—"}%</b> dari bahan dikirim → dibebankan perusahaan. Kelebihannya butuh persetujuan lalu diklaim ke mitra.</p>}
          {canLoss && canTol && (
            <div className="flex flex-wrap items-center gap-1.5" data-testid={`mko-tol-editor-${step.seq}`}>
              <span>Ubah toleransi langkah ini:</span>
              <DecimalInput className="field !w-16 !py-0.5 text-fs-12" value={tolEdit} data-testid={`mko-tol-input-${step.seq}`} onChange={setTolEdit} />
              <span>%</span>
              <button type="button" disabled={busy || (tolEdit !== "" && parseDecimal(tolEdit) === tol)} className="secondary-button !py-0.5 text-fs-12" data-testid={`mko-tol-save-${step.seq}`} onClick={() => saveTol(tolEdit)}>Simpan</button>
              {ctol != null && ctol !== tol && (
                <button type="button" disabled={busy} className="secondary-button !py-0.5 text-fs-12" data-testid={`mko-tol-contract-${step.seq}`} onClick={() => { setTolEdit(teksBaku(ctol)); saveTol(ctol); }}>Pakai kontrak sekarang ({formatDecimal(ctol)}%)</button>
              )}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <input data-testid={`mko-return-reason-${step.seq}`} className="field !py-1.5 text-fs-12 min-w-[220px] flex-1"
              placeholder="Keterangan retur (mis. no. SJ retur mitra)" value={reason} onChange={(e) => setReason(e.target.value)} />
            {canAct && <button data-testid={`mko-return-submit-${step.seq}`} disabled={busy || reason.trim().length < 5 || !ids.length || badPart.length > 0} onClick={() => submit("return")}
              className="primary-button !py-1.5 text-fs-12">{busy ? "Menyimpan…" : "Simpan Retur"}</button>}
            {canLoss && <button data-testid={`mko-loss-submit-${step.seq}`} disabled={busy || reason.trim().length < 5 || !ids.length || badPart.length > 0} onClick={() => submit("loss")}
              className="secondary-button !py-1.5 text-fs-12 !text-kn-danger-text">Catat Susut / Hilang</button>}
            <button data-testid={`mko-return-cancel-${step.seq}`} onClick={() => setOpen(false)} className="secondary-button !py-1.5 text-fs-12">Batal</button>
          </div>
        </div>
      )}
    </div>
  );
}
