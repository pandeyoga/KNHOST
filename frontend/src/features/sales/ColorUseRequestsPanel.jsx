/** ColorUseRequestsPanel — antrean izin pakai warna eksklusif; manager (color.approve) menyetujui/menolak/mencabut. */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { askReason } from "../../services/confirmService";

export default function ColorUseRequestsPanel({ canApprove, reloadKey, onChanged }) {
  const [rows, setRows] = useState([]);
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState("");

  const load = () => axios.get(`${API}/color-library/use-requests`).then((r) => setRows(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  useEffect(() => { load(); }, [reloadKey]);

  // Menyetujui boleh tanpa catatan; menolak dan mencabut wajib beralasan (aturan server).
  const putuskan = async (row, action) => {
    const warna = `${row.color_code} ${row.color_name}`;
    const tanya = {
      approve: { title: `Izinkan ${row.target_label} memakai warna ${warna}?`, message: `Warna ini milik ${row.owner_customer_name}.`, confirmLabel: "Setujui", reasonLabel: "Catatan, boleh dikosongkan", reasonRequired: false },
      reject: { title: `Tolak izin warna ${warna}?`, confirmLabel: "Tolak", danger: true, reasonMinLength: 3 },
      revoke: { title: `Cabut izin warna ${warna}?`, confirmLabel: "Cabut izin", danger: true, reasonMinLength: 3 },
    }[action];
    const note = await askReason({ ...tanya, testId: "color-use-request-putusan" });
    if (note === null) return;
    setError("");
    try {
      await axios.post(`${API}/color-library/use-requests/${row.id}/${action}`, { note });
      load(); onChanged?.();
    } catch (e) { setError(e.response?.data?.detail || "Gagal memproses permintaan."); }
  };

  const pending = rows.filter((r) => r.status === "pending");
  const shown = showAll ? rows : pending;
  if (!rows.length) return null;
  return (
    <section className="space-y-2" data-testid="color-use-requests-panel">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-fs-16 font-semibold">Izin pakai warna eksklusif <span className="text-fs-14 font-normal text-kn-text-2" data-testid="color-use-requests-pending-count">{pending.length} menunggu</span></h3>
        <Button kecil jenis="teks" testId="color-use-requests-toggle" onClick={() => setShowAll((v) => !v)}>{showAll ? "Hanya yang menunggu" : `Lihat semua (${rows.length})`}</Button>
      </header>
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="color-use-requests-error" />
      <ResponsiveTable testId="color-use-requests" what="permintaan izin" empty="Tidak ada permintaan yang menunggu." rows={shown} rowTestId={(r) => `color-use-request-${r.id}`} columns={KOLOM}
        actions={canApprove ? (r) => {
          if (r.status === "pending") return (
            <span className="inline-flex flex-wrap gap-2">
              <Button kecil testId={`color-use-request-reject-${r.id}`} onClick={() => putuskan(r, "reject")}>Tolak</Button>
              <Button kecil jenis="utama" testId={`color-use-request-approve-${r.id}`} onClick={() => putuskan(r, "approve")}>Setujui</Button>
            </span>
          );
          return r.status === "approved" ? <Button kecil testId={`color-use-request-revoke-${r.id}`} onClick={() => putuskan(r, "revoke")}>Cabut izin</Button> : null;
        } : undefined} />
    </section>
  );
}

const TONE = { pending: "warning", approved: "success", rejected: "danger", revoked: "neutral" };
const KOLOM = [
  { key: "color_code", header: "Warna", render: (r) => (
    <span className="inline-flex items-center gap-2"><span className="h-6 w-6 shrink-0 rounded border border-kn-divider" style={{ backgroundColor: r.hex }} aria-hidden="true" />{r.color_code} {r.color_name}</span>
  ) },
  { key: "owner_customer_name", header: "Milik", mobile: "subtitle", wrap: true },
  { key: "target_label", header: "Dipakai untuk", wrap: true },
  { key: "reason", header: "Alasan", wrap: true, mobileWrap: true, render: (r) => (
    <>{r.reason}{r.context ? `, ${r.context}` : ""}<span className="block text-fs-12 text-kn-text-2">{r.requested_by}{r.decision_note ? `, catatan: ${r.decision_note}` : ""}</span></>
  ) },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={TONE[r.status] || "neutral"} label={r.status_label} testId={`color-use-request-status-${r.id}`} /> },
];
