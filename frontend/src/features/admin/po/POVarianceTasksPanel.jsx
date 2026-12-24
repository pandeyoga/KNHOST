/**
 * W2-REQ-06 — barang yang datang kurang dari PO: pilih tunggu sisanya, samakan PO, atau tutup sisanya (alasan wajib).
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { askReason } from "../../../services/confirmService";
import { formatQty } from "../../../utils/formatters";
import { Bagian } from "../../purchasing/daftarBagian";

const PILIHAN = [
  ["wait", "Tunggu sisanya", "PO tetap terbuka sampai sisanya datang."],
  ["amend", "Samakan PO", "Jumlah di PO diubah menjadi yang diterima lewat revisi PO."],
  ["short_close", "Tutup sisanya", "Sisanya tidak ditunggu lagi."],
];

export const POVarianceTasksPanel = ({ po, onAmend, onChanged }) => {
  const [tasks, setTasks] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = () => axios.get(`${API}/po-variance-tasks`, { params: { status: "", po_id: po.id } })
    .then((r) => setTasks(r.data || [])).catch(() => setTasks([]));
  useEffect(() => { load(); }, [po.id]); // eslint-disable-line

  const decide = async (t, [decision, label, akibat]) => {
    const reason = await askReason({ title: `${label}, ${t.product_name || "barang ini"}?`, message: akibat,
      reasonLabel: "Alasan", reasonRequired: true, confirmLabel: label });
    if (reason === null) return;
    setBusy(true); setError("");
    try {
      await axios.post(`${API}/po-variance-tasks/${t.id}/decide`, { decision, reason });
      await load(); onChanged?.();
      if (decision === "amend") onAmend?.(po);
    } catch (e) { setError(apiErrorText(e, "Keputusan belum tersimpan. Coba lagi.")); } finally { setBusy(false); }
  };
  if (!tasks.length) return null;
  return (
    <Bagian judul="Barang yang datang kurang" testId="po-variance-panel">
      <ul className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
        {tasks.map((t) => (
          <li key={t.id} className="py-2" data-testid={`po-variance-task-${t.id}`}>
            <p><b>{t.product_name || "Barang"}</b> kurang <b className="text-kn-warning-text">{formatQty(t.short_qty)} {t.unit}</b></p>
            <p className="text-fs-12 text-kn-text-2">Dipesan {formatQty(t.ordered_qty)}, diterima {formatQty(t.received_qty)}{t.assignee_name ? `, diputuskan ${t.assignee_name}` : ""}</p>
            {t.finance_notified && <p className="text-fs-12 text-kn-text-2">PO ini sudah punya uang muka, tagihan, atau pembayaran. Keuangan sudah diberi tahu.</p>}
            {t.status === "open" ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {PILIHAN.map((p) => <Button key={p[0]} kecil testId={`po-variance-decide-${p[0]}-${t.id}`} disabled={busy} onClick={() => decide(t, p)}>{p[1]}</Button>)}
              </div>
            ) : (
              <p className="mt-1" data-testid={`po-variance-status-${t.id}`}>
                {(PILIHAN.find((p) => p[0] === t.decision) || [])[1] || t.decision_label}{t.status === "pending_amendment" ? ", menunggu revisi PO" : ""}
                <span className="block text-fs-12 text-kn-text-2">{[t.reason, t.decided_by].filter(Boolean).join(", ")}</span>
              </p>
            )}
          </li>
        ))}
      </ul>
      {error && <ErrorNotice message={error} testId="po-variance-error" />}
    </Bagian>
  );
};
