import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import DecimalInput from "../../components/DecimalInput";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime, formatQty } from "../../utils/formatters";
import ListLimitNote, { metaFromHeaders } from "../wms/ListLimitNote";
import { parseDecimal } from "../../utils/decimalInput";   // FIX-7 (B3b LST-01)

/**
 * Keputusan Eskalasi — tugas gudang (masuk dan keluar) yang jumlahnya tidak cocok dan menunggu keputusan: satu baris per
 * tugas dengan selisih dan umurnya, klik baris = rincian, "Putuskan" = jendela keputusan.
 */
const masuk = (t) => t.task_type === "inbound";
const nomor = (t) => (masuk(t) ? t.po_number : t.order_number) || "Tanpa nomor";
const diminta = (t) => Number((masuk(t) ? t.expected_qty : t.quantity) || 0);
const nyata = (t) => Number((masuk(t) ? t.received_qty : t.picked_qty) || 0);
const selisih = (t) => {
  const d = diminta(t) - nyata(t);
  return d === 0 ? "Pas" : `${d > 0 ? "Kurang" : "Lebih"} ${formatQty(Math.abs(d))} ${t.unit || ""}`.trim();
};
const terhenti = (t) => t.escalation?.status === "resolving";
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
  // FASE P5 — galat penyelesaian tampil DI DALAM pop-up penyelesaian. Kalau ditaruh di
  // bilah halaman, ia tertutup pop-up itu sendiri → manajer hanya melihat tombol yang
  // "tidak jalan" padahal backend menolak dengan alasan yang jelas.
  const [resolveError, setResolveError] = useState("");
  const [resolveData, setResolveData] = useState({
    adjusted_qty: null,
    resolution_notes: ""
  });

  const [listMeta, setListMeta] = useState(null);
  useEffect(() => { fetchEscalatedTasks(); }, []);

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

  const handleResolve = async () => {
    if (!selectedTask) return;

    if (!resolveData.resolution_notes.trim()) {
      setResolveError("Tulis dulu catatan penyelesaiannya, supaya gudang dan pemeriksa tahu mengapa jumlahnya disesuaikan.");
      return;
    }
    setResolveError("");

    try {
      const endpoint = selectedTask.task_type === "inbound"
        ? `${API}/inbound/tasks/${selectedTask.id}/resolve-escalation`
        : `${API}/outbound/tasks/${selectedTask.id}/resolve-escalation`;
      
      await axios.post(endpoint, null, {
        params: {
          adjusted_qty: resolveData.adjusted_qty,
          resolution_notes: resolveData.resolution_notes
        }
      });
      
      notifySuccess("Eskalasi diselesaikan", "Tugas dilanjutkan kembali oleh gudang.");
      setSelectedTask(null);
      setResolveData({ adjusted_qty: null, resolution_notes: "" });
      fetchEscalatedTasks();
    } catch (error) {
      setResolveError(apiErrorText(error, "Gagal menyelesaikan eskalasi."));
    }
  };

  const handleReopen = async (task) => {
    try {
      const { data } = await axios.post(`${API}/outbound/tasks/${task.id}/reopen-escalation`);
      if (data?.escalation?.status === "resolved") notifySuccess("Putusan dituntaskan", "Putusan sebelumnya sudah berlaku, jadi sisanya diselesaikan sekarang.");
      else notifySuccess("Bisa diputus lagi", "Putusan sebelumnya belum mengubah apa pun. Kendalanya menunggu keputusan lagi.");
      fetchEscalatedTasks();
    } catch (err) {
      setError(apiErrorText(err, "Gagal membuka kembali eskalasi."));
    }
  };

  const closeResolve = () => {
    setSelectedTask(null);
    setResolveError("");
    setResolveData({ adjusted_qty: null, resolution_notes: "" });
  };

  const kata = cari.trim().toLowerCase();
  const baris = escalatedTasks.filter((t) => (filterType === "all" || t.task_type === filterType)
    && (!kata || [nomor(t), t.sku, t.product_name, t.customer_name, t.supplier_name, t.warehouse_name].some((v) => String(v || "").toLowerCase().includes(kata))));
  const putuskan = (t) => { setBuka(null); setResolveError(""); setSelectedTask(t); };
  const tombol = (t, kecil = true) => (terhenti(t)
    ? <Button kecil={kecil} testId={`reopen-task-${t.id}`} onClick={() => { setBuka(null); handleReopen(t); }}>Teruskan atau buka lagi</Button>
    : <Button kecil={kecil} jenis={kecil ? "biasa" : "utama"} testId={`resolve-task-${t.id}`} onClick={() => putuskan(t)}>Putuskan</Button>);
  const status = (t) => (terhenti(t)
    ? <StatusBadge tone="warning" icon="pause" label="Terhenti di tengah" testId={`escalation-status-${t.id}`} />
    : <StatusBadge tone="danger" icon="alert" label="Menunggu keputusan" testId={`escalation-status-${t.id}`} />);
  const sudahKirim = selectedTask && !masuk(selectedTask) ? Number(selectedTask.shipped_qty || 0) : 0;

  return (
    <div data-testid="escalation-dashboard">
      <ListToolbar testId="escalation-header" count={loading ? "Memuat…" : `${formatQty(baris.length)} tugas`}
        actions={(
          <ExportMenu dataset="wms_tasks" label="eskalasi-gudang" scope="work" testId="escalation-export"
            filters={[["status", "eq", "escalated"], filterType !== "all" && ["flow_type", "eq", filterType]]}
            sort={[{ key: "created_at", dir: "desc" }]} />
        )}>
        <SearchInput value={cari} onChange={setCari} testId="escalation-cari" placeholder="Cari nomor, barang, atau gudang" />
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

      <FormModal open={Boolean(selectedTask)} onClose={closeResolve} size="md"
        title={selectedTask ? `Putuskan ${nomor(selectedTask)}` : "Putuskan"} testId="escalation-resolve-modal" onSubmit={handleResolve} error={resolveError}
        submitTestId="escalation-resolve-submit" submitLabel="Simpan dan lanjutkan tugas">
        {selectedTask && (
          <div className="grid gap-4">
            <RingkasTugas t={selectedTask} />
            {/* FIX-3b (K-B2b-01, STM-OUT-1) — tugas yang sudah terkirim sebagian: hanya "tutup sisa"; roll di Surat
                Jalan tidak pernah dilepas kembali ke stok. */}
            {sudahKirim > 0 && (
              <div data-testid="esc-close-remainder" className="flex flex-wrap items-center justify-between gap-2 text-fs-13 text-kn-warning-text">
                <span>Sudah terkirim sebagian, jadi jumlahnya hanya bisa disamakan dengan yang sudah diambil.</span>
                <Button kecil testId="esc-close-remainder-btn"
                  onClick={() => setResolveData({ ...resolveData, adjusted_qty: Math.max(nyata(selectedTask), sudahKirim) })}>
                  Tutup sisa ({formatQty(Math.max(nyata(selectedTask), sudahKirim))})
                </Button>
              </div>
            )}
            <label className="block">
              <span className="mb-1 block text-fs-13 font-semibold">Jumlah baru ({selectedTask.unit}), kosongkan bila tidak berubah</span>
              <DecimalInput data-testid="esc-adjusted-qty" className="field w-full" value={resolveData.adjusted_qty || ""}
                onChange={(v) => setResolveData({ ...resolveData, adjusted_qty: v ? parseDecimal(v) : null })}
                placeholder={`Sekarang ${formatQty(diminta(selectedTask))}`} />
            </label>
            <label className="block">
              <span className="mb-1 block text-fs-13 font-semibold">Catatan penyelesaian (wajib)</span>
              <textarea data-testid="esc-resolution-notes" value={resolveData.resolution_notes} rows="3" className="textarea w-full"
                onChange={(e) => setResolveData({ ...resolveData, resolution_notes: e.target.value })}
                placeholder="Contoh: pemasok memang kurang kirim 10 m, jumlah disamakan dengan yang diterima" />
            </label>
          </div>
        )}
      </FormModal>
    </div>
  );
}

/** Isi rincian satu tugas: barang, jumlah, alasan, dan penyelesaian yang terhenti. Dipakai jendela rincian dan jendela keputusan. */
function RingkasTugas({ t }) {
  const isi = [["Barang", `${t.product_name}${t.sku ? ` (${t.sku})` : ""}`], masuk(t) ? ["Pemasok", t.supplier_name] : ["Pelanggan", t.customer_name],
    ["Diminta", `${formatQty(diminta(t))} ${t.unit}`], [masuk(t) ? "Diterima" : "Diambil", `${formatQty(nyata(t))} ${t.unit}`],
    !masuk(t) && Number(t.shipped_qty || 0) > 0 && ["Terkirim", <span data-testid="esc-shipped-info">{formatQty(t.shipped_qty)} {t.unit}</span>],
    ["Selisih", <span className="text-kn-danger-text">{selisih(t)}</span>]].filter((x) => x && x[1]);
  return (
    <div className="grid gap-3 text-fs-14">
      <dl className="grid gap-1">
        {isi.map(([l, v]) => <div key={l} className="flex justify-between gap-4"><dt className="text-kn-text-2">{l}</dt><dd className="text-right font-semibold">{v}</dd></div>)}
      </dl>
      {t.escalation && (
        <div className="border-t border-kn-divider pt-3">
          <p>{t.escalation.reason}</p>
          <p className="mt-1 text-fs-13 text-kn-text-2">Dilaporkan {t.escalation.escalated_by || "gudang"}, {formatDateTime(t.escalation.escalated_at)}</p>
        </div>
      )}
      {terhenti(t) && (
        <p data-testid={`escalation-hanging-${t.id}`} className="text-kn-warning-text">
          Diputus {t.escalation.resolving_at ? formatDateTime(t.escalation.resolving_at) : "sebelumnya"} tetapi belum selesai. Biasanya
          diteruskan sendiri dalam 10 menit. Tombol di bawah meneruskannya sekarang, atau membukanya lagi bila belum ada yang berubah.
        </p>
      )}
    </div>
  );
}
