import { useState } from "react";
import { Printer } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import DecimalInput from "../../components/DecimalInput";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { printSampleLabel } from "../../utils/rollLabels";
import { teksBaku } from "../../utils/decimalInput";

const Label = ({ teks, children }) => <label className="block"><span className="mb-1 block text-fs-13 font-semibold">{teks}</span>{children}</label>;

/** §3-C — potong contoh dari roll induk: roll saran, atau roll lain yang dipindai/diketik (wajib beralasan); panjang sebenarnya dicatat. */
export default function SampleCutPanel({ task, onCut }) {
  const [code, setCode] = useState("");
  const [length, setLength] = useState(teksBaku(task.quantity ?? ""));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState(null);
  const cut = async (useSuggested) => {
    setBusy(true); setErr("");
    try {
      const body = useSuggested ? { roll_id: task.suggested_roll_id, actual_length: Number(length) || undefined }
        : { epc: code.trim(), actual_length: Number(length) || undefined, reason };
      const { data } = await axios.post(`${API}/outbound/tasks/${task.id}/cut-sample`, body);
      setDone(data.cut);
      notifySuccess("Contoh dipotong", `${data.cut.child_roll_no}, ${formatQty(data.cut.length)} ${data.cut.unit}, dari ${data.cut.cut_roll_no}. Serahkan ke Admin Cutting sebelum dikirim.`);
      onCut?.(data.task);
    } catch (e) { setErr(apiErrorText(e, "Potong belum tercatat.")); }
    finally { setBusy(false); }
  };
  if (done) {
    return (
      <div data-testid={`sample-cut-done-${task.id}`} className="grid gap-2 text-fs-14">
        <p>Roll <b>{done.child_roll_no}</b> {formatQty(done.length)} {done.unit} dipotong dari {done.cut_roll_no}. Sisa roll asal {formatQty(done.parent_remaining)} {done.unit}.</p>
        <div><Button icon={Printer} onClick={() => printSampleLabel(done)} testId={`sample-cut-print-${task.id}`}>Cetak label potongan</Button></div>
      </div>
    );
  }
  return (
    <div data-testid={`sample-cut-panel-${task.id}`} className="grid gap-3 border-t border-kn-divider pt-3 text-fs-14">
      <p>Potong <b data-testid={`sample-cut-jenis-${task.id}`}>{task.sample_potong?.teks || `${formatQty(task.quantity)} ${task.unit}`}</b> {task.product_name || ""} untuk {task.customer_name}. Roll saran: <b data-testid={`sample-cut-suggested-${task.id}`}>{task.suggested_roll_no || "tidak ada"}</b>.</p>
      <div className="flex flex-wrap items-end gap-3">
        <Label teks={`Panjang sebenarnya (${task.unit})`}>
          <DecimalInput data-testid={`sample-cut-length-${task.id}`} min="0" value={length} onChange={(v) => setLength(v)} className="field !w-40" />
        </Label>
        {task.suggested_roll_id && (
          <Button jenis="utama" sibuk={busy} testId={`sample-cut-use-suggested-${task.id}`} onClick={() => cut(true)}>Potong roll {task.suggested_roll_no}</Button>
        )}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Label teks="Atau roll lain"><input data-testid={`sample-cut-code-${task.id}`} value={code} onChange={(e) => setCode(e.target.value)} placeholder="Pindai tag atau ketik nomor roll" className="field sm:!w-60" /></Label>
        <Label teks={task.suggested_roll_id ? "Alasan (wajib)" : "Alasan"}><input data-testid={`sample-cut-reason-${task.id}`} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Contoh: roll saran tidak ditemukan" className="field sm:!w-60" /></Label>
        <Button disabled={busy || !code.trim()} testId={`sample-cut-other-${task.id}`} onClick={() => cut(false)}>Potong roll ini</Button>
      </div>
      <ErrorNotice message={err} testId={`sample-cut-error-${task.id}`} />
    </div>
  );
}
