import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { useEntityScope } from "../../context/EntityScopeContext";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import ListLimitNote, { metaFromHeaders } from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import JendelaKendala, { RingkasTugas, diminta, masuk, nomorTugas as nomor, nyata, selisih, terhenti, teruskanTerhenti } from "./JendelaKendala";

/**
 * Keputusan Eskalasi — tugas gudang (masuk dan keluar) yang jumlahnya tidak cocok dan menunggu keputusan: satu baris per
 * tugas dengan selisih dan umurnya, klik baris = rincian, "Putuskan" = jendela keputusan.
 */
const umurHari = (iso) => {
  const ms = Date.now() - new Date(iso || "").getTime();
  if (!Number.isFinite(ms)) return "";
  const hari = Math.floor(ms / 86400000);
  return hari > 0 ? `${formatQty(hari)} hari` : "Hari ini";
};
const JENIS = { inbound: "Barang masuk", outbound: "Barang keluar" };

export default function ManagerEscalationDashboard() {
  const [escalatedTasks, setEscalatedTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState(null);
  const [error, setError] = useState("");
  const [selectedTask, setSelectedTask] = useState(null);   // tugas yang sedang diputus
  const [buka, setBuka] = useState(null);                   // tugas yang rinciannya dibuka
  const [filterType, setFilterType] = useState("all");
  const [cari, setCari] = useState("");
  const [listMeta, setListMeta] = useState(null);
  const { saringPt } = useEntityScope() || {};
  useEffect(() => { fetchEscalatedTasks(); }, [saringPt]);   // eslint-disable-line react-hooks/exhaustive-deps

  const fetchEscalatedTasks = async () => {
    setLoading(true);
    try {
      // Fetch both inbound and outbound escalated tasks
      // FIX-7 (B3b LST-01) — batas 500 per arah (dulu 200 diam-diam) + jumlah sungguhan dari header server.
      const [inboundRes, outboundRes] = await Promise.all([
        axios.get(`${API}/inbound/tasks`, { params: { status: "escalated", limit: 500 } }),
        axios.get(`${API}/outbound/tasks`, { params: { status: "escalated", limit: 500 } })
      ]);
      const mi = metaFromHeaders(inboundRes, (inboundRes.data || []).length);
      const mo = metaFromHeaders(outboundRes, (outboundRes.data || []).length);
      setListMeta(mi && mo ? { total: mi.total + mo.total, truncated: mi.truncated || mo.truncated,
        shown: mi.shown + mo.shown, skip: 0 } : null);
      
      const inbound = inboundRes.data.map(t => ({ ...t, task_type: "inbound" }));
      const outbound = outboundRes.data.map(t => ({ ...t, task_type: "outbound" }));
      
      // Yang paling lama menunggu di atas.
      setEscalatedTasks([...inbound, ...outbound]
        .sort((a, b) => String(a.escalation?.escalated_at || "").localeCompare(String(b.escalation?.escalated_at || ""))));
      setError("");
      setLoadErr(null);
    } catch (e) {
      setLoadErr(e);
    } finally {
      setLoading(false);
    }
  };

  const handleReopen = async (task) => {
    try {
      await teruskanTerhenti(task);
      fetchEscalatedTasks();
    } catch (err) {
      setError(apiErrorText(err, "Gagal membuka kembali eskalasi."));
    }
  };

  const kata = cari.trim().toLowerCase();
  const baris = escalatedTasks.filter((t) => (filterType === "all" || t.task_type === filterType)
    && (!kata || [nomor(t), t.sku, t.product_name, t.customer_name, t.supplier_name, t.warehouse_name].some((v) => String(v || "").toLowerCase().includes(kata))));
  const putuskan = (t) => { setBuka(null); setSelectedTask(t); };
  const tombol = (t, kecil = true) => (terhenti(t)
    ? <Button kecil={kecil} testId={`reopen-task-${t.id}`} onClick={() => { setBuka(null); handleReopen(t); }}>Teruskan atau buka lagi</Button>
    : <Button kecil={kecil} jenis={kecil ? "biasa" : "utama"} testId={`resolve-task-${t.id}`} onClick={() => putuskan(t)}>Putuskan</Button>);
  const status = (t) => (terhenti(t)
    ? <StatusBadge tone="warning" icon="pause" label="Terhenti di tengah" testId={`escalation-status-${t.id}`} />
    : <StatusBadge tone="danger" icon="alert" label="Menunggu keputusan" testId={`escalation-status-${t.id}`} />);

  return (
    <div data-testid="escalation-dashboard">
      <ListToolbar testId="escalation-header" count={loading ? "Memuat…" : `${formatQty(baris.length)} tugas`}
        actions={(
          <ExportMenu dataset="wms_tasks" label="eskalasi-gudang" scope="work" testId="escalation-export"
            filters={[["status", "eq", "escalated"], filterType !== "all" && ["flow_type", "eq", filterType]]}
            sort={[{ key: "created_at", dir: "desc" }]} />
        )}>
        <SearchInput value={cari} onChange={setCari} testId="escalation-cari" placeholder="Cari nomor, barang, atau gudang" />
        <SaringanPt />
        <FilterSelect testId="filter-type" value={filterType} onChange={(v) => setFilterType(v || "all")} ariaLabel="Jenis tugas"
          options={[{ key: "all", label: "Masuk dan keluar", count: escalatedTasks.length },
            ...Object.entries(JENIS).map(([key, label]) => ({ key, label, count: escalatedTasks.filter((t) => t.task_type === key).length }))]} />
      </ListToolbar>
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="escalation-error" />
      <ListLimitNote meta={listMeta} noun="tugas eskalasi" hint="tuntaskan yang lama atau unduh daftar lengkap." testId="escalation-limit" />

      <ResponsiveTable testId="escalation" rows={baris} rowKey="id" rowTestId={(t) => `escalated-task-${t.id}`} what="tugas"
        loading={loading} error={loadErr} onRetry={fetchEscalatedTasks} filtered={Boolean(kata) || filterType !== "all"}
        onReset={() => { setCari(""); setFilterType("all"); }} empty="Tidak ada tugas yang menunggu keputusan."
        onRowClick={setBuka} activeKey={buka?.id} actions={(t) => tombol(t)}
        columns={[
          { key: "nomor", header: "Nomor", mobile: "subtitle", render: (t) => <b className="text-kn-action">{nomor(t)}</b> },
          { key: "product_name", header: "Barang", mobile: "title", lebar: 145, render: (t) => <span title={`${t.product_name} (${t.sku || ""})`}>{t.product_name}</span> },
          { key: "task_type", header: "Jenis", priority: 4, render: (t) => JENIS[t.task_type] },
          { key: "diminta", header: "Diminta", align: "right", priority: 2, render: (t) => formatQty(diminta(t)) },
          { key: "nyata", header: "Nyatanya", align: "right", priority: 3, render: (t) => formatQty(nyata(t)) },
          { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (t) => <b className="text-kn-danger-text">{selisih(t)}</b> },
          { key: "warehouse_name", header: "Gudang", lebar: 105, mobile: "hidden" },
          { key: "umur", header: "Umur", align: "right", priority: 1, render: (t) => umurHari(t.escalation?.escalated_at) },
          { key: "status", header: "Status", mobile: "badge", render: status },
        ]} />

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={nomor(buka)} subtitle={`${JENIS[buka.task_type]} · ${buka.warehouse_name || "gudang tanpa nama"}`}
          badges={status(buka)} testId="escalation-rinci" maxWidth="max-w-xl" footer={tombol(buka, false)}>
          <RingkasTugas t={buka} />
        </DetailPopup>
      )}

      {selectedTask && <JendelaKendala key={selectedTask.id} task={selectedTask} onClose={() => setSelectedTask(null)} onSelesai={() => { setSelectedTask(null); fetchEscalatedTasks(); }} />}
    </div>
  );
}
