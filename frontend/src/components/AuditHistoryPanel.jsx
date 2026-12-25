import { useEffect, useMemo, useState } from "react";
import { History, ShieldCheck, ShieldAlert, ShieldQuestion, RefreshCw } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { auditActionInfo, auditFieldLabel } from "../config/auditLabels";
import { roleLabel } from "../config/roles";
import { apiErrorText } from "../utils/apiError";
import { IconButton } from "./Button";
import EmptyState from "./EmptyState";
import ErrorNotice from "./ErrorNotice";
import ResponsiveTable from "./ResponsiveTable";

const ACTION_LABELS = {
  created: "Dibuat", updated: "Diubah", deleted: "Dihapus", deactivated: "Dinonaktifkan",
  reassigned: "Dipindah sales", address_added: "Alamat ditambah", voided: "Dibatalkan",
};
const SOURCE_SUFFIX = Object.keys(ACTION_LABELS);

function actionLabel(action = "") {
  const key = SOURCE_SUFFIX.find((s) => action.endsWith(`_${s}`) || action === s);
  return key ? ACTION_LABELS[key] : action.replace(/_/g, " ");
}

// Audit UI tahap 2 (verifikasi) — "Sumber: bank_account_created" & peran "· admin" dulu tampil mentah.
function sourceLabel(key = "") {
  const info = auditActionInfo(key);
  return info.known ? info.label : actionLabel(key);
}

function fmtTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("id-ID", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" }) + " WIB";
  } catch { return iso; }
}

function fmtValue(v) {
  if (v === null || v === undefined || v === "") return <span className="text-kn-text-2 italic">kosong</span>;
  if (typeof v === "boolean") return v ? "Ya" : "Tidak";
  if (typeof v === "object") {
    const s = JSON.stringify(v);
    return <span className="font-mono text-fs-12" title={s}>{s.length > 80 ? `${s.slice(0, 80)}…` : s}</span>;
  }
  return String(v);
}

const INTEGRITY = {
  ok: { icon: ShieldCheck, label: "Sidik isi cocok", cls: "text-kn-success-text bg-kn-success-soft" },
  mismatch: { icon: ShieldAlert, label: "Sidik isi TIDAK cocok, catatan berubah", cls: "text-kn-danger-text bg-kn-danger-soft" },
  unsigned: { icon: ShieldQuestion, label: "Catatan lama tanpa sidik", cls: "text-kn-text-2 bg-kn-neutral-soft" },
};

function IntegrityBadge({ status, testId }) {
  const m = INTEGRITY[status] || INTEGRITY.unsigned;
  const Icon = m.icon;
  return (
    <span data-testid={testId} title={m.label} className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-fs-12 font-bold ${m.cls}`}>
      <Icon size={11} />{status === "ok" ? "Utuh" : status === "mismatch" ? "Berubah" : "Tanpa sidik"}
    </span>
  );
}

function DiffTable({ diff, testId }) {
  if (!diff?.length) return <p className="text-fs-12 text-kn-text-2" data-testid={`${testId}-nodiff`}>Nilai sebelum dan sesudahnya tidak terekam.</p>;
  return (
    <ResponsiveTable testId={`${testId}-diff`} mode="table" rows={diff} rowKey="field" rowTestId={(d) => `${testId}-field-${d.field}`}
      columns={[
        { key: "field", header: "Isian", wrap: true, render: (d) => <>{auditFieldLabel(d.field)}{d.masked && <span className="ml-1 text-kn-warning-text" data-testid={`${testId}-masked-${d.field}`}>(disamarkan)</span>}</> },
        { key: "from", header: "Sebelumnya", wrap: true, render: (d) => <span className="text-kn-text-2" data-testid={`${testId}-from-${d.field}`}>{fmtValue(d.from)}</span> },
        { key: "to", header: "Menjadi", wrap: true, render: (d) => <span className="font-semibold" data-testid={`${testId}-to-${d.field}`}>{fmtValue(d.to)}</span> },
      ]} />
  );
}

function HistoryRow({ row, testId, showLayer }) {
  return (
    <li className="relative pl-5 pb-4 last:pb-0" data-testid={testId}>
      <span className="absolute left-[5px] top-1.5 h-2 w-2 rounded-full bg-kn-action" />
      <span className="absolute left-[8px] top-4 bottom-0 w-px bg-kn-neutral-soft" />
      <div className="flex flex-wrap items-center gap-1.5 text-fs-12">
        <b className="text-kn-text" data-testid={`${testId}-action`}>{actionLabel(row.action)}</b>
        <span className="text-kn-text-2">oleh <b data-testid={`${testId}-actor`}>{row.actor || "Sistem"}</b>{row.role ? `, ${roleLabel(row.role)}` : ""}</span>
        <span className="text-kn-text-2" data-testid={`${testId}-time`}>{fmtTime(row.timestamp)}</span>
        <IntegrityBadge status={row.integrity} testId={`${testId}-integrity`} />
      </div>
      <div className="mt-0.5 flex flex-wrap gap-2 text-fs-12 text-kn-text-2">
        <span>Sumber: <span data-testid={`${testId}-source`} title={row.source || row.action}>{sourceLabel(row.source || row.action)}</span></span>
        <span>Badan usaha: <span data-testid={`${testId}-scope`}>{row.scope_entity_name}</span></span>
        {showLayer && <span data-testid={`${testId}-layer`}>Lapisan: {row.layer_entity_id ? `khusus ${row.layer_entity_name}` : "semua PT"}</span>}
        {row.reason && <span>Alasan: {row.reason}</span>}
      </div>
      <div className="mt-1.5"><DiffTable diff={row.diff} testId={testId} /></div>
    </li>
  );
}

/** Tab "Riwayat Perubahan" (P14): jejak audit satu sumber daya dengan nilai lama → baru. */
export default function AuditHistoryPanel({ entityType, entityId, testIdPrefix = "audit-history", showLayer = false }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [onlyChanges, setOnlyChanges] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/audit-logs/resource`, { params: { entity_type: entityType, entity_id: entityId } });
      setData(r.data); setError("");
    } catch (e) {
      setError(e.response?.status === 403 ? "Anda tidak memiliki izin melihat jejak audit." : apiErrorText(e, "Riwayat perubahan gagal dimuat."));
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [entityType, entityId]); // eslint-disable-line

  const rows = useMemo(() => (data?.items || []).filter((r) => !onlyChanges || (r.diff || []).length > 0), [data, onlyChanges]);

  return (
    <div data-testid={testIdPrefix}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <History size={14} className="text-kn-action" />
        <span className="text-fs-12 text-kn-text-2" data-testid={`${testIdPrefix}-count`}>{data ? `${data.total} catatan` : "…"}</span>
        <label className="ml-auto inline-flex items-center gap-1 text-fs-12 text-kn-neutral">
          <input type="checkbox" data-testid={`${testIdPrefix}-only-changes`} checked={onlyChanges} onChange={(e) => setOnlyChanges(e.target.checked)} />
          Hanya yang mengubah nilai
        </label>
        <IconButton icon={RefreshCw} label="Muat ulang" testId={`${testIdPrefix}-refresh`} disabled={loading} onClick={load} />
      </div>
      <ErrorNotice message={error} onRetry={load} testId={`${testIdPrefix}-error`} />
      {!error && loading && !data && <EmptyState kind="loading" what="riwayat" compact testId={`${testIdPrefix}-loading`} />}
      {!error && data && rows.length === 0 && <EmptyState kind="empty" compact title="Belum ada perubahan tercatat." testId={`${testIdPrefix}-empty`} />}
      {!error && rows.length > 0 && (
        <ul className="max-h-[440px] overflow-y-auto pr-1" data-testid={`${testIdPrefix}-list`}>
          {rows.map((r) => <HistoryRow key={r.id} row={r} testId={`${testIdPrefix}-row-${r.id}`} showLayer={showLayer} />)}
        </ul>
      )}
      {data?.truncated && <p className="mt-2 text-fs-12 text-kn-warning-text" data-testid={`${testIdPrefix}-truncated`}>Menampilkan {data.items.length} dari {data.total} catatan terbaru.</p>}
    </div>
  );
}
