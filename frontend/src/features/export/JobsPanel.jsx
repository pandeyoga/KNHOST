/** JobsPanel — berkas yang diminta pengguna: statusnya, unduh saat siap, dan ulangi. Berkas disimpan 24 jam. */
import { useCallback, useEffect, useState } from "react";
import { Download, RotateCcw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { formatDateTime } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { errText, pilihanBawaan } from "./exportTeks";

const STATUS = { queued: ["Antre", "neutral"], running: ["Diproses", "warning"], done: ["Siap", "success"], failed: ["Gagal", "danger"], expired: ["Kedaluwarsa", "neutral"] };
const angka = (v) => (v || 0).toLocaleString("id-ID");

async function readBlobError(e) {
  const blob = e.response?.data;
  if (blob instanceof Blob) {
    try { return JSON.parse(await blob.text()).detail?.message || "Unduh gagal"; } catch { return "Unduh gagal"; }
  }
  return errText(e);
}

const CSV = [{ key: "dataset_label", header: "Data" }, { key: "format", header: "Berkas" }, { header: "Status", get: (j) => STATUS[j.status]?.[0] || j.status },
  { key: "total_rows", header: "Baris", type: "num" }, { key: "date_text", header: "Periode" }, { key: "filter_text", header: "Saringan" }, { header: "Dibuat", get: (j) => formatDateTime(j.created_at) }];

export default function JobsPanel({ refreshKey }) {
  const [jobs, setJobs] = useState(null);
  const [gagal, setGagal] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => axios.get(`${API}/export-center/jobs`).then((r) => { setJobs(r.data.items || []); setGagal(""); }).catch((e) => setGagal(errText(e))), []);
  useEffect(() => { load(); }, [load, refreshKey]);
  useEffect(() => {
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);
  useEffect(() => {
    if (!(jobs || []).some((j) => ["queued", "running"].includes(j.status))) return undefined;
    const t = setTimeout(load, 2000);
    return () => clearTimeout(t);
  }, [jobs, load]);
  const d = useDaftarLokal(jobs || [], null, {});

  const download = async (j) => {
    setError("");
    try {
      const r = await axios.get(`${API}/export-center/jobs/${j.id}/download`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = j.file_name; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(await readBlobError(e)); }
  };
  const retry = async (j) => {
    setError("");
    try { await axios.post(`${API}/export-center/jobs/${j.id}/retry`); load(); } catch (e) { setError(errText(e)); }
  };

  return (
    <div data-testid="export-jobs-panel">
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="export-jobs-error" />
      <ResponsiveTable testId="export-jobs" rows={d.pageRows} rowKey="id" what="berkas" loading={!jobs && !gagal} error={gagal} onRetry={load}
        rowTestId={(j) => `export-job-${j.id}`} empty="Belum ada berkas. Berkas yang Anda buat tersimpan 24 jam dan hanya bisa diunduh oleh Anda."
        columns={[
          { key: "dataset_label", header: "Data", mobile: "title", render: (j) => <span className="font-semibold">{j.dataset_label}</span> },
          { key: "format", header: "Berkas", render: (j) => `${j.format === "csv" ? "CSV" : "Excel"}${j.partitions?.length > 1 ? `, ${j.partitions.length} lembar` : ""}` },
          { key: "status", header: "Status", mobile: "badge", render: (j) => {
            const [label, tone] = STATUS[j.status] || [j.status, "neutral"];
            return <StatusBadge tone={tone} label={label} title={j.error || undefined} testId={`export-job-status-${j.id}`} />;
          } },
          { key: "total_rows", header: "Baris", align: "right", render: (j) => (["done", "expired"].includes(j.status) ? angka(j.total_rows) : `${angka(j.written_rows)} dari ${angka(j.total_rows)}`) },
          { key: "date_text", header: "Periode", render: (j) => pilihanBawaan(j.date_text) },
          { key: "filter_text", header: "Saringan atau keterangan", render: (j) => j.error || pilihanBawaan(j.filter_text), lebar: 300 },
          { key: "created_at", header: "Dibuat", mobile: "subtitle", render: (j) => formatDateTime(j.created_at) },
        ]}
        actions={(j) => <>
          {j.status === "done" && <Button kecil icon={Download} testId={`export-job-download-${j.id}`} onClick={() => download(j)}>Unduh</Button>}
          {["failed", "expired", "done"].includes(j.status) && <Button jenis="teks" kecil icon={RotateCcw} title="Buat ulang dengan hak akses saat ini" testId={`export-job-retry-${j.id}`} onClick={() => retry(j)}>Ulangi</Button>}
        </>}
        footer={(jobs || []).length > 0 && <PaginationBar {...d.pager} label="berkas" testId="export-jobs-pager"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "berkas-export" }} />} />
    </div>
  );
}
