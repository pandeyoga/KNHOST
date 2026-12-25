/**
 * OrderFeedbackPanel — masukan/keluhan pelanggan per pesanan: daftar + catat baru + tindak lanjut
 * (status · penanggung jawab · tenggat · penyelesaian). API: /api/customer-feedback.
 */
import { useCallback, useEffect, useState } from "react";
import { MessageSquareWarning, Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak, Pesan } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import FeedbackFormModal from "./FeedbackFormModal";
import { formatDate, todayWib } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";

const NADA = { open: "warning", in_progress: "info", resolved: "success", closed: "neutral" };
const SEV_TONE = { tinggi: "text-kn-danger-text", sedang: "text-kn-warning-text", rendah: "text-kn-text-2" };

export default function OrderFeedbackPanel({ order, canEdit = true }) {
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState(null);
  const [modal, setModal] = useState(null); // {mode:"create"} | {mode:"update", row}
  const [err, setErr] = useState("");
  const today = todayWib();

  const load = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/customer-feedback`, { params: { order_id: order.id } });
      setRows(r.data.items || []); setErr("");
    } catch (e) { setErr(apiErrorText(e, "Masukan pelanggan gagal dimuat.")); }
  }, [order.id]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    axios.get(`${API}/customer-feedback/meta`).then((r) => setMeta(r.data)).catch(() => setMeta(null));
  }, []);

  const label = (kind, v) => (meta?.[kind] || []).find((x) => x.value === v)?.label || v;
  const openCount = rows.filter((r) => ["open", "in_progress"].includes(r.status)).length;

  return (
    <Kotak tepi testId="order-feedback-panel" ikon={MessageSquareWarning} judul="Masukan pelanggan"
      kanan={(
        <span className="flex flex-wrap items-center gap-2">
          <span data-testid="order-feedback-count" className={`text-fs-12 ${openCount ? "text-kn-warning-text" : "text-kn-text-2"}`}>
            {openCount} terbuka dari {rows.length}
          </span>
          {canEdit && <Button kecil icon={Plus} testId="order-feedback-add" onClick={() => setModal({ mode: "create" })}>Catat masukan</Button>}
        </span>
      )}>
      <ErrorNotice message={err} onRetry={load} testId="order-feedback-error" />
      {rows.length === 0 && !err && <Pesan testId="order-feedback-empty">Belum ada masukan atau keluhan untuk pesanan ini.</Pesan>}
      {rows.map((r) => {
        const late = ["open", "in_progress"].includes(r.status) && r.due_date && r.due_date < today;
        return (
          <button key={r.id} type="button" data-testid={`order-feedback-row-${r.id}`}
            onClick={() => canEdit && setModal({ mode: "update", row: r })}
            className="block w-full border-b border-kn-divider px-3.5 py-2 text-left text-fs-13 last:border-0 hover:bg-kn-neutral-soft">
            <span className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate"><b className="text-kn-action">{r.number}</b> {r.title}</span>
              <StatusBadge status={r.status} tone={NADA[r.status] || "neutral"} label={label("statuses", r.status)} testId={`order-feedback-status-${r.id}`} />
            </span>
            <span className="block text-fs-12 text-kn-text-2">
              {label("categories", r.category)} · <span className={SEV_TONE[r.severity] || ""}>tingkat {String(label("severities", r.severity) || "").toLowerCase()}</span>
              {" · "}<span data-testid={`order-feedback-assignee-${r.id}`}>{r.assignee_name || "belum ada penanggung jawab"}</span>
              {r.due_date && <span className={late ? "text-kn-danger-text" : ""}> · tenggat {formatDate(r.due_date)}{late ? ", lewat" : ""}</span>}
            </span>
          </button>
        );
      })}
      {modal && (
        <FeedbackFormModal order={order} meta={meta} row={modal.row}
          onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />
      )}
    </Kotak>
  );
}
