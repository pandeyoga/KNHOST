/**
 * JatuhTempoModal (PP-22, PG-1353) — ganti jatuh tempo tagihan yang salah atau disepakati mundur, dengan alasan. Tagihannya tidak perlu
 * dibatalkan; jurnalnya tidak berubah. Yang sudah dijadwalkan kontrabon ditolak server dan diganti di kontrabonnya.
 */
import { useState } from "react";
import { CalendarClock } from "lucide-react";
import { API } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch } from "../../utils/moneyRequest";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";

export default function JatuhTempoModal({ bill, onClose, onSaved }) {
  const [tanggal, setTanggal] = useState(String(bill.due_date || "").slice(0, 10));
  const [alasan, setAlasan] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const kunci = useIntentKey("jatuh-tempo");
  const simpan = async () => {
    setBusy(true); setErr("");
    try {
      const isi = { due_date: tanggal, reason: alasan.trim() };
      const r = await kunci.send({ id: bill.id, ...isi }, (k) => moneyPatch(`${API}/vendor-bills/${bill.id}/jatuh-tempo`, isi, k));
      onSaved?.(r.data);
    } catch (e) { setErr(apiErrorText(e, "Jatuh tempo belum bisa diganti.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} title="Ganti jatuh tempo" icon={CalendarClock} size="sm" testId="vb-due-modal" busy={busy} error={err} onDismissError={() => setErr("")}
      subtitle={`${bill.bill_number} · sekarang ${bill.due_date ? formatDate(bill.due_date) : "belum diisi"}`}
      onSubmit={simpan} submitLabel="Simpan" submitTestId="vb-due-save"
      submitDisabled={!tanggal || tanggal === String(bill.due_date || "").slice(0, 10) || alasan.trim().length < 5}>
      <div className="grid gap-3">
        <div>
          <label className="field-label">Jatuh tempo baru</label>
          <KNDatePicker data-testid="vb-due-date" value={tanggal} onChange={setTanggal} clearable={false} />
        </div>
        <label className="grid gap-1">
          <span className="field-label">Alasan</span>
          <input data-testid="vb-due-reason" className="field" value={alasan} onChange={(e) => setAlasan(e.target.value)} placeholder="Mis. pemasok setuju mundur 14 hari" />
        </label>
      </div>
    </FormModal>
  );
}
