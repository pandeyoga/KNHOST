import { Panel } from "../../components/DetailParts";
import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import ReturnCameraButton from "./ReturnCameraButton";
import { formatDateTime } from "../../utils/formatters";

const KINDS = [
  { value: "window", label: "Di luar batas waktu retur" },
  { value: "discount_no_goods", label: "Diskon tanpa barang kembali (QC exception)" },
];
const STATUS = { pending: ["Menunggu keputusan", "warning"], approved: ["Disetujui", "success"], rejected: ["Ditolak", "danger"] };
const errText = (e) => e.response?.data?.detail?.message || e.response?.data?.detail || e.message;

function RequestForm({ ret, onDone, onPhoto }) {
  const photos = (ret.attachments || []).filter((a) => !a.is_deleted && (a.content_type || "").startsWith("image/"));
  const [f, setF] = useState({ kind: "window", reason: "", attachment_ids: [] });
  const [err, setErr] = useState("");
  const toggle = (id) => setF((x) => ({ ...x, attachment_ids: x.attachment_ids.includes(id) ? x.attachment_ids.filter((i) => i !== id) : [...x.attachment_ids, id] }));
  const captured = (att) => { setF((x) => ({ ...x, attachment_ids: [...x.attachment_ids, att.id] })); onPhoto?.(); };
  const submit = async () => {
    setErr("");
    try { await axios.post(`${API}/sales-returns/${ret.id}/exceptions`, f); setF({ kind: f.kind, reason: "", attachment_ids: [] }); onDone(); }
    catch (e) { setErr(errText(e)); }
  };
  return (
    <div className="space-y-2" data-testid="return-exception-form">
      <div className="w-80"><KNSelect data-testid="return-exception-kind" value={f.kind} options={KINDS} searchable={false} onValueChange={(v) => setF({ ...f, kind: v })} /></div>
      <textarea data-testid="return-exception-reason" className="field w-full text-fs-13" rows={2} value={f.reason}
                placeholder="Alasan pengecualian (paling sedikit 10 huruf)" onChange={(e) => setF({ ...f, reason: e.target.value })} />
      <div className="text-fs-12">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <p className="font-semibold">Foto bukti:</p>
          <ReturnCameraButton returnId={ret.id} onUploaded={captured} testId="return-exception-camera" />
        </div>
        {!photos.length && <p className="text-kn-text-2" data-testid="return-exception-no-photo">Belum ada foto. Ambil foto langsung dari kamera, atau unggah di bagian Lampiran retur.</p>}
        <div className="flex flex-wrap gap-3">
          {photos.map((a) => (
            <label key={a.id} className="inline-flex items-center gap-1">
              <input type="checkbox" data-testid={`return-exception-photo-${a.id}`} checked={f.attachment_ids.includes(a.id)} onChange={() => toggle(a.id)} /> {a.filename}
            </label>
          ))}
        </div>
      </div>
      <Button jenis="utama" testId="return-exception-submit" onClick={submit}>Ajukan pengecualian</Button>
      {err && <p className="text-fs-12 text-kn-danger-text" data-testid="return-exception-error">{err}</p>}
    </div>
  );
}

function ExceptionRow({ ret, x, canApprove, onDone }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [label, tone] = STATUS[x.status] || [x.status, "neutral"];
  const decide = async (approve) => {
    setErr("");
    try { await axios.post(`${API}/sales-returns/${ret.id}/exceptions/${x.id}/decide`, { approve, note }); onDone(); }
    catch (e) { setErr(errText(e)); }
  };
  return (
    <div className="py-2 text-fs-12 space-y-1" data-testid={`return-exception-${x.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b>{x.label}</b>
        <StatusBadge status={x.status} tone={tone} label={label} testId={`return-exception-status-${x.id}`} />
        <span className="text-kn-text-2">oleh {x.requested_by} · {formatDateTime(x.requested_at)} · {x.attachment_ids.length} foto</span>
      </div>
      <p>{x.reason}</p>
      {x.decided_by && <p className="text-kn-text-2">Diputuskan {x.decided_by}{x.decision_note ? `: ${x.decision_note}` : ""}</p>}
      {x.status === "pending" && canApprove && (
        <div className="flex flex-wrap items-center gap-2">
          <input data-testid={`return-exception-note-${x.id}`} className="field text-fs-12 w-64" placeholder="Catatan keputusan" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button jenis="utama" testId={`return-exception-approve-${x.id}`} onClick={() => decide(true)}>Setujui</Button>
          <Button jenis="bahaya" testId={`return-exception-reject-${x.id}`} onClick={() => decide(false)}>Tolak</Button>
        </div>
      )}
      {err && <p className="text-kn-danger-text">{err}</p>}
    </div>
  );
}

export default function ReturnExceptionsPanel({ ret, canApprove, onChanged }) {
  const [open, setOpen] = useState(false);
  const list = ret.exceptions || [];
  const flags = ret.condition_flags || {};
  const terminal = ["rejected", "cancelled", "refund_settled", "credit_settled", "nego_settled", "settled"].includes(ret.status);
  return (
    <Panel icon={ShieldAlert} title="Pengecualian retur" testId="return-exceptions-panel"
      right={!terminal && <button type="button" data-testid="return-exception-toggle" onClick={() => setOpen(!open)} className="link-button text-fs-12 font-semibold">{open ? "Tutup" : "Ajukan pengecualian"}</button>}>
      {(flags.hangtag_missing || flags.cut_by_customer) && (
        <p className="mb-1.5 text-fs-12 text-kn-warning-text" data-testid="return-condition-flags-view">
          Kondisi: {[flags.hangtag_missing && "hangtag hilang", flags.cut_by_customer && "kain dipotong", flags.replacement_proof && "ada bukti pengganti"].filter(Boolean).join(", ")} · Finance memutus saat penyelesaian
        </p>
      )}
      {open && <RequestForm ret={ret} onPhoto={() => onChanged?.()} onDone={() => { setOpen(false); onChanged?.(); }} />}
      <div className="divide-y divide-kn-divider">
        {list.map((x) => <ExceptionRow key={x.id} ret={ret} x={x} canApprove={canApprove} onDone={() => onChanged?.()} />)}
      </div>
      {!list.length && !open && <p className="text-fs-12 text-kn-text-2">Belum ada pengecualian. Retur yang lewat batas mendapatkannya saat disetujui; diskon tanpa barang kembali diajukan di sini.</p>}
    </Panel>
  );
}
