/** ScannedRollRow — satu roll hasil scan label: alias supplier + dua satuan + konfirmasi aktual + bin. */
import { useState } from "react";
import { Check, MapPin, Trash2, AlertTriangle, PenLine, Radio, Printer } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty, formatDecimal } from "../../../utils/formatters";
import { reprintRollLabel } from "../../../utils/rollLabels";
import useDomainEnums from "../../../hooks/useDomainEnums";
import KNSelect from "../../../components/KNSelect";
import DecimalInput from "../../../components/DecimalInput";
import { batalkanTerima } from "../../../services/hitungLantai";

const num = (v) => (v === "" || v === null || v === undefined ? "" : String(v));

export default function ScannedRollRow({ roll, taskUnit, bins = [], tolerance, readOnly, highlight, onChanged, onRemoved, productName = "" }) {
  const [len, setLen] = useState(num(roll.length_initial));
  const [wt, setWt] = useState(num(roll.weight_kg || ""));
  const [grade, setGrade] = useState(roll.grade || "A");
  const { items: enumItems } = useDomainEnums();
  const [bin, setBin] = useState(roll.bin_code || "");
  const [epc, setEpc] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [capFull, setCapFull] = useState(false);
  const [ovReason, setOvReason] = useState("");
  const v = roll.label_variance;

  const tagRfid = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/inbound/rolls/${roll.id}/tag`, { epc: epc.trim() });
      onChanged?.({ roll: r.data.roll });
      setEpc("");
    } catch (e) { setErr(apiErrorText(e, "Tag RFID gagal.")); }
    finally { setBusy(false); }
  };

  const confirm = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/inbound/rolls/${roll.id}/confirm-measure`, {
        actual_length: len === "" ? null : Number(len),
        actual_weight_kg: wt === "" ? null : Number(wt),
        grade,
      });
      onChanged?.(r.data);
    } catch (e) { setErr(apiErrorText(e, "Konfirmasi gagal.")); }
    finally { setBusy(false); }
  };

  const putaway = async () => {
    if (!bin.trim()) return;
    setBusy(true); setErr("");
    try {
      const body = { bin_code: bin.trim(), ...(capFull && ovReason.trim() ? { override_reason: ovReason.trim() } : {}) };
      const r = await axios.post(`${API}/inbound/rolls/${roll.id}/putaway`, body);
      setCapFull(false); setOvReason("");
      onChanged?.({ roll: r.data.roll });
    } catch (e) {
      setCapFull(e.response?.data?.detail?.code === "BIN_CAPACITY_FULL");
      setErr(apiErrorText(e, "Bin tidak dikenal."));
    }
    finally { setBusy(false); }
  };

  const undo = async () => {
    setBusy(true); setErr("");
    try {
      const r = await batalkanTerima(roll.id);
      onRemoved?.(roll.id, r.data.task);
    } catch (e) { setErr(apiErrorText(e, "Tidak bisa dibatalkan.")); }
    finally { setBusy(false); }
  };

  return (
    <div data-testid={`scanned-roll-${roll.id}`}
      className={`px-2.5 py-2 text-fs-12 ${highlight ? "bg-kn-success-soft" : v?.flagged ? "bg-kn-danger-soft" : "bg-white"}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-bold text-kn-action" data-testid={`scanned-roll-no-${roll.id}`}>{roll.roll_no}</span>
        <span className="text-kn-text-2">← supplier <b className="font-mono text-kn-text">{roll.supplier_roll_no}</b></span>
        {roll.supplier_lot && (
          <span data-testid={`scanned-roll-lot-${roll.id}`}
            className="rounded bg-kn-special-soft px-1.5 py-0.5 font-mono text-fs-12 font-semibold text-kn-special-text">lot {roll.supplier_lot}</span>
        )}
        {roll.supplier_color_code && (
          <span className="rounded bg-kn-warning-soft px-1.5 py-0.5 font-mono text-fs-12 text-kn-warning-text">warna {roll.supplier_color_code}</span>
        )}
        {roll.manual_override && (
          <span title={roll.manual_override.reason} className="inline-flex items-center gap-0.5 rounded bg-kn-warning-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-warning-text">
            <PenLine size={9} /> manual
          </span>
        )}
        {roll.measure_confirmed && !v?.flagged && (
          <span className="inline-flex items-center gap-0.5 rounded bg-kn-success-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-success-text"><Check size={9} /> dikonfirmasi</span>
        )}
        {v?.flagged && (
          <span data-testid={`scanned-roll-variance-${roll.id}`} title={v.message}
            className="inline-flex items-center gap-0.5 rounded bg-kn-danger-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-danger-text">
            <AlertTriangle size={9} /> selisih label vs aktual → QC
          </span>
        )}
        {roll.bin_code && (
          <span className="inline-flex items-center gap-0.5 rounded bg-kn-action-soft px-1.5 py-0.5 font-mono text-fs-12 font-semibold text-kn-special-text"><MapPin size={9} /> {roll.bin_code}</span>
        )}
        {roll.rfid_epc ? (
          <span data-testid={`scanned-roll-epc-${roll.id}`} title="EPC RFID tertaut"
            className="ml-auto inline-flex items-center gap-0.5 rounded bg-kn-success-soft px-1.5 py-0.5 font-mono text-fs-12 font-semibold text-kn-success-text"><Radio size={9} /> {roll.rfid_epc}</span>
        ) : (
          <span data-testid={`scanned-roll-notag-${roll.id}`} className="ml-auto rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 text-kn-text-2">tanpa tag RFID</span>
        )}
        <button type="button" onClick={() => reprintRollLabel({ ...roll, length: roll.length_initial }, productName)}
          data-testid={`scanned-roll-print-${roll.id}`} title="Cetak label KN roll ini"
          className="secondary-button btn-sm"><Printer size={9} /> Label</button>
      </div>
      <p className="mt-0.5 text-fs-12 text-kn-text-2">
        <span className="font-semibold text-kn-action">{roll.supplier_sku || "-"}</span>
        {roll.supplier_item_name ? ` — ${roll.supplier_item_name}` : ""}
        <span className="ml-2">label: <b>{formatQty(roll.declared_length_label ?? roll.declared_length)} {roll.declared_length_unit || roll.unit}</b>
          {" "}≈ {formatQty(roll.length_m)} m ≈ {formatQty(roll.length_yd)} yd{roll.declared_weight_kg ? ` · ${formatQty(roll.declared_weight_kg)} kg` : ""}</span>
      </p>

      {!readOnly && roll.status === "receiving" && (
        <div className="mt-1.5 grid grid-cols-[1fr_1fr_1fr_auto_1fr_auto_auto] items-end gap-1.5">
          <label className="block">
            <span className="text-fs-12 font-semibold text-kn-text-2">Aktual ({roll.unit})</span>
            <DecimalInput value={len} onChange={(v) => setLen(v)}
              data-testid={`scanned-roll-length-${roll.id}`}
              className="field w-full" />
          </label>
          <label className="block">
            <span className="text-fs-12 font-semibold text-kn-text-2">Aktual kg</span>
            <DecimalInput value={wt} onChange={(v) => setWt(v)}
              data-testid={`scanned-roll-weight-${roll.id}`} placeholder="timbang"
              className="field w-full" />
          </label>
          <label className="block">
            <span className="text-fs-12 font-semibold text-kn-text-2">Grade</span>
            <KNSelect value={grade} onValueChange={setGrade} data-testid={`scanned-roll-grade-${roll.id}`}
              className="field w-full"
              options={enumItems("grade").map((g) => ({ value: g.value, label: g.value }))} />
          </label>
          <button type="button" onClick={confirm} disabled={busy} data-testid={`scanned-roll-confirm-${roll.id}`}
            className="primary-button btn-sm">
            {roll.measure_confirmed ? "Koreksi" : "Konfirmasi"}
          </button>
          <label className="block">
            <span className="text-fs-12 font-semibold text-kn-text-2">Scan bin</span>
            <input list={`bins-${roll.id}`} value={bin} onChange={(e) => setBin(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); putaway(); } }}
              data-testid={`scanned-roll-bin-${roll.id}`} placeholder="A1-01"
              className="field w-full font-mono" />
            <datalist id={`bins-${roll.id}`}>{bins.map((b) => <option key={b.id} value={b.code}>{b.path || `${b.zone} / ${b.rack}`}</option>)}</datalist>
          </label>
          <button type="button" onClick={putaway} disabled={busy || !bin.trim()} data-testid={`scanned-roll-putaway-${roll.id}`}
            className="primary-button btn-sm"><MapPin size={11} /></button>
          <button type="button" onClick={undo} disabled={busy} title="Batalkan scan ini" data-testid={`scanned-roll-undo-${roll.id}`}
            className="danger-button btn-sm"><Trash2 size={11} /></button>
        </div>
      )}
      {!readOnly && capFull && (
        <div className="mt-1.5 flex items-center gap-1.5" data-testid={`scanned-roll-override-${roll.id}`}>
          <input value={ovReason} onChange={(e) => setOvReason(e.target.value)} placeholder="Alasan pengecualian kapasitas (khusus supervisor gudang)"
            data-testid={`scanned-roll-override-reason-${roll.id}`}
            className="field flex-1" />
          <button type="button" onClick={putaway} disabled={busy || ovReason.trim().length < 5}
            data-testid={`scanned-roll-override-submit-${roll.id}`}
            className="primary-button btn-sm">Tetap tempatkan</button>
        </div>
      )}
      {!readOnly && roll.status === "receiving" && !roll.rfid_epc && (
        <div className="mt-1.5 flex items-center gap-1.5">
          <input value={epc} onChange={(e) => setEpc(e.target.value.toUpperCase())}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); tagRfid(); } }}
            data-testid={`scanned-roll-epc-input-${roll.id}`} placeholder="EPC dari handheld (kosongkan = EPC sistem)"
            className="field flex-1 font-mono" />
          <button type="button" onClick={tagRfid} disabled={busy} data-testid={`scanned-roll-tag-${roll.id}`}
            className="primary-button btn-sm">
            <Radio size={11} /> Tag RFID
          </button>
        </div>
      )}
      {v && (
        <p className={`mt-1 text-fs-12 ${v.flagged ? "text-kn-danger-text" : "text-kn-success-text"}`}>
          {v.length_pct != null ? `panjang ${formatQty(v.length_declared)} → ${formatQty(v.length_actual)} (${formatDecimal(v.length_pct)}%)` : ""}
          {v.weight_pct != null && v.weight_declared > 0 ? ` · berat ${formatQty(v.weight_declared)} → ${formatQty(v.weight_actual)} kg (${formatDecimal(v.weight_pct)}%)` : ""}
          {" "}· toleransi {formatDecimal(v.tolerance_pct ?? tolerance)}%
        </p>
      )}
      {err && <p data-testid={`scanned-roll-error-${roll.id}`} className="mt-1 text-fs-12 font-semibold text-kn-danger-text">{err}</p>}
    </div>
  );
}
