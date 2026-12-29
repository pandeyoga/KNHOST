/**
 * AmendmentCenterView — FASE G-1 · Koreksi & Amandemen: satu daftar untuk seluruh koreksi angka dokumen keuangan (menunggu
 * persetujuan, diterapkan, ditolak), beserta dampak rupiah, pengusul, dan pemutusnya.
 *
 * Jumlah per status dan total dampak dari `GET /amendments/stats/summary`, bukan hitungan ulang di browser. Status = saringan
 * (`amd-status-filters`); klik baris membuka rincian dan keputusannya di jendela. Label alasan dan ambang diatur di Pengaturan.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Settings2, Tag } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EntityBadge from "../../../components/EntityBadge";
import FocusNotice from "../../../components/FocusNotice";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { useAppNav } from "../../../context/AppNavContext";
import axios, { API } from "../../../services/apiClient";
import FilterSelect from "../../../components/FilterSelect";
import { formatCurrency } from "../../../utils/formatters";
import { openConfig } from "../../settings/config/configDeepLink";
import AmendmentDetailPanel from "./AmendmentDetailPanel";
import { amendmentStats, errText, listAmendments, methodMeta, statusMeta } from "./amendmentApi";
import { can } from "../../../config/roles";

const STATUS_TABS = [
  { key: "", label: "Semua status" },
  { key: "pending_approval", label: "Menunggu persetujuan" },
  { key: "applied", label: "Diterapkan" },
  { key: "auto_applied", label: "Diterapkan otomatis" },
  { key: "rejected", label: "Ditolak" },
  { key: "withdrawn", label: "Ditarik pengusul" },
];

function when(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" }); }
  catch { return iso; }
}

const KOLOM = [
  { key: "number", header: "Nomor", render: (a) => <><b>{a.number}</b> <EntityBadge entityId={a.entity_id} /></> },
  { key: "doc_number", header: "Dokumen", render: (a) => <>{a.doc_number}<span className="block text-fs-12 font-normal text-kn-text-2">{methodMeta(a.method).label}</span></> },
  { key: "reason_label", header: "Alasan", mobile: "subtitle", wrap: true },
  { key: "proposed_by", header: "Pengusul", render: (a) => <>{a.proposed_by || "—"}<span className="block text-fs-12 font-normal text-kn-text-2">{when(a.proposed_at)}</span></> },
  { key: "dampak", header: "Dampak", align: "right", mobile: "amount", render: (a) => {
    const delta = Number(a.impact?.delta || 0);
    if (Math.abs(delta) < 0.005) return <span className="text-kn-text-2">{formatCurrency(0)}</span>;
    return <b className={delta < 0 ? "text-kn-danger-text" : "text-kn-success-text"}>{delta < 0 ? "− " : "+ "}{formatCurrency(Math.abs(delta))}</b>;
  } },
  { key: "status", header: "Status", mobile: "badge", render: (a) => <StatusBadge status={a.status} tone={statusMeta(a.status).tone} label={statusMeta(a.status).label} /> },
];

export default function AmendmentCenterView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [stats, setStats] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);

  const canSeeReasons = can(currentUser?.permissions, "finance_amendment", "propose");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const [list, st] = await Promise.all([
        listAmendments({ ...params, ...(status ? { status } : {}) }),
        amendmentStats(params).catch(() => ({})),
      ]);
      setRows(list);
      setStats(st || {});
      setError("");
    } catch (e) {
      setError(errText(e, "Gagal memuat daftar amandemen."));
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, status]);

  useEffect(() => { load(); }, [load]);

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    if (!term) return rows;
    return rows.filter((r) => [r.number, r.doc_number, r.reason_label, r.proposed_by]
      .some((v) => (v || "").toLowerCase().includes(term)));
  }, [rows, q]);

  // PK-44 (IA-04) — tautan dokumen: amandemen → rinciannya; nota kredit/debit → amandemen asalnya. Nota yang lahir
  // dari retur atau batal pesanan khusus tidak punya amandemen → dibuka di retur / pesanannya (asal tetap sama).
  const nav = useAppNav();
  const fokus = useFocusDoc(focusDoc, ["doc_amendment", "credit_note"], async (id, fd) => {
    if (fd.focus_type === "doc_amendment") {
      await axios.get(`${API}/amendments/${id}`);
      setQ(""); setStatus(""); setSelected(id);
      return true;
    }
    const cn = (await axios.get(`${API}/credit-notes/${id}`)).data || {};
    if (cn.amendment_id) { setQ(""); setStatus(""); setSelected(cn.amendment_id); return true; }
    const ke = cn.return_id ? { view: "returns", focus_type: "sales_return", focus_id: cn.return_id, number: cn.return_number }
      : cn.order_id ? { view: "orders", focus_type: "sales_order", focus_id: cn.order_id, number: cn.order_number } : null;
    if (!ke) return false;
    nav.openDocument({ ...ke, origin: fd.origin });
    return true;
  }, onClearFocus);

  const terpilih = rows.find((r) => r.id === selected);
  return (
    <div data-testid="amendment-center-view">
      <FocusNotice {...fokus} testId="amd-focus-notice" />
      <ListToolbar testId="amd-bilah" actions={(
        <>
          {canSeeReasons && <a className="secondary-button" href="?view=amendment-reasons" data-testid="amd-reasons-link"><Tag size={15} aria-hidden="true" /> Label alasan</a>}
          <Button icon={Settings2} testId="amd-open-policy-config" onClick={() => openConfig({ group: "amandemen" })}>Ambang dan aturan</Button>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="amd-center-refresh" onClick={load} />
        </>
      )} count={loading && !rows.length ? null : (
        <>{filtered.length} koreksi, dampak yang sudah diterapkan <b data-testid="amd-kpi-impact">{formatCurrency(stats.impact_total || 0)}</b></>
      )}>
        <SearchInput testId="amd-search" value={q} onChange={setQ} placeholder="Cari nomor, dokumen, alasan, atau pengusul" />
        <FilterSelect testId="amd-status-filters" ariaLabel="Status koreksi" value={status || "all"} onChange={(k) => { setStatus(k === "all" ? "" : k); setSelected(null); }}
          options={STATUS_TABS.map((f) => ({ key: f.key || "all", label: f.label, count: Number((f.key ? stats[f.key] : stats.total) ?? 0) }))} />
      </ListToolbar>

      <ResponsiveTable testId="amd-list" what="koreksi" columns={KOLOM} rows={filtered} rowTestId={(a) => `amd-row-${a.id}`} onRowClick={(a) => setSelected(a.id)} activeKey={selected || undefined}
        loading={loading} error={error} onRetry={load} filtered={Boolean(status || q.trim())} onReset={() => { setStatus(""); setQ(""); }}
        empty="Belum ada koreksi. Koreksi diajukan dari rincian Pesanan Penjualan." />

      <DetailPopup open={!!selected} onClose={() => setSelected(null)} testId="amd-detail" title={terpilih?.number || "Rincian koreksi"}>
        {selected && <AmendmentDetailPanel amdId={selected} currentUser={currentUser} onDecided={load} />}
      </DetailPopup>
    </div>
  );
}
