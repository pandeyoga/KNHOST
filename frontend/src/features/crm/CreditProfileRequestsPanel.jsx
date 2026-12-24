/**
 * CreditProfileRequestsPanel (CR-T1) — antrean "Pengajuan perubahan kredit" di Keuangan › Piutang › Kredit & Plafon,
 * di bawah panel izin lewat batas kredit. Menampilkan pengajuan `diajukan` PT aktif (mode "Semua PT": semua PT yang
 * ditugaskan) dengan tombol yang sama seperti kartu pelanggan: Setujui / Tolak (`credit_profile.approve`), Batalkan
 * (pengaju). Pengaju sendiri saat aturan dua orang → tombol mati + alasan tertulis. CR-T5 memindahkan antrean ini.
 * Sumber: `GET /api/credit-profile-requests?status=diajukan` (50 terbaru; jumlah total ditulis).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { can } from "../../config/roles";
import { formatDate } from "../../utils/formatters";
import { useHalaman } from "../finance/tabelUang";
import CustomerExposureBox from "./CustomerExposureBox";
import { ChangeLines, useCreditRequestActions } from "./creditProfileUi";

const PAGE_SIZE = 50;
const entityLabel = (e) => e?.short_name || e?.legal_name || "PT";

export default function CreditProfileRequestsPanel({ currentUser }) {
  const perms = currentUser?.permissions;
  const canView = can(perms, "credit_profile", "view");
  const canApprove = can(perms, "credit_profile", "approve");
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [cari, setCari] = useState("");
  const [buka, setBuka] = useState(null);
  const kata = cari.trim().toLowerCase();
  const tampil = kata ? rows.filter((r) => `${r.customer_name} ${r.number} ${r.requested_by} ${r.reason} ${entityLabel(r.entity)}`
    .toLowerCase().includes(kata)) : rows;
  const h = useHalaman(tampil);

  const load = useCallback(async () => {
    if (!canView) return;
    setLoading(true);
    try {
      const r = await axios.get(`${API}/credit-profile-requests`, { params: { status: "diajukan", page: 1, page_size: PAGE_SIZE } });
      setRows(r.data?.items || []);
      setTotal(Number(r.data?.total || 0));
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Pengajuan perubahan kredit belum bisa dimuat."));
    } finally {
      setLoading(false);
    }
  }, [canView]);
  useEffect(() => { load(); }, [load]);
  const actions = useCreditRequestActions({ onDone: (m) => { setBuka(null); setNotice(m); load(); },
    onError: (m) => { setBuka(null); setError(m); load(); } });

  if (!canView) return null;
  const ctx = buka ? { customerName: buka.customer_name, entityName: entityLabel(buka.entity) } : null;
  const mati = buka && (Boolean(buka.blocked_reason) || actions.busyId === buka.id);
  return (
    <div className="mt-3" data-testid="credit-requests-panel">
      {notice && (
        <div className="notice-bar success mb-2" data-testid="credit-requests-notice" role="status">
          <span>{notice}</span><button type="button" className="icon-button" aria-label="Tutup" onClick={() => setNotice("")}>×</button>
        </div>
      )}
      <h2 className="mb-2 flex flex-wrap items-center gap-2 text-fs-16 font-semibold">Pengajuan perubahan kredit
        <StatusBadge status="pending" label={`${total} menunggu`} testId="credit-requests-count" />
      </h2>
      {!canApprove && total > 0 && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="credit-requests-readonly">
          Pengajuan ini berlaku setelah diputus pemegang akses memutus pengajuan kredit.
        </p>
      )}
      <ListToolbar testId="credit-requests-toolbar" count={loading ? "" : `${tampil.length} pengajuan`}>
        <SearchInput value={cari} onChange={setCari} testId="credit-requests-search" placeholder="Cari pelanggan, nomor, atau pengaju" />
      </ListToolbar>
      <ResponsiveTable testId="credit-requests-table" rows={h.pageRows} rowTestId={(r) => `credit-request-row-${r.id}`}
        loading={loading && !rows.length} error={error} onRetry={load} what="pengajuan perubahan kredit" onRowClick={setBuka}
        activeKey={buka?.id} filtered={!!kata} onReset={() => setCari("")} cardFields={1}
        empty={kata ? "Tidak ada pengajuan yang cocok." : "Tidak ada pengajuan perubahan kredit yang menunggu keputusan."}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 240, render: (r) => <b className="font-semibold">{r.customer_name}</b> },
          { key: "number", header: "Nomor", priority: 3 },
          { key: "entity", header: "PT", priority: 2, render: (r) => entityLabel(r.entity) },
          { key: "changes", header: "Perubahan", render: (r) => `${(r.changes || []).length} isian` },
          { key: "reason", header: "Alasan", mobile: "subtitle", lebar: 260 },
          { key: "requested_by", header: "Pengaju", priority: 1 },
          { key: "created_at", header: "Diajukan", mobile: "amount", render: (r) => formatDate(r.created_at) },
        ]}
        actions={canApprove || rows.some((r) => r.can_cancel) ? (r) => (canApprove || r.can_cancel
          ? <Button kecil testId={`credit-request-review-${r.id}`} onClick={() => setBuka(r)}>Tinjau</Button> : null) : undefined}
        footer={tampil.length > 0 ? <PaginationBar {...h.bar} testId="credit-requests-pager" label="pengajuan" exportConfig={{ columns: [
          { key: "customer_name", header: "Pelanggan" }, { key: "number", header: "Nomor" }, { header: "PT", get: (r) => entityLabel(r.entity) },
          { header: "Perubahan (isian)", get: (r) => (r.changes || []).length, type: "int" }, { key: "reason", header: "Alasan" },
          { key: "requested_by", header: "Pengaju" }, { key: "created_at", header: "Diajukan", type: "date" },
        ], ...h.unduh, filename: "pengajuan-profil-kredit" }} /> : null} />
      {total > rows.length && rows.length > 0 && (
        <p className="mt-2 text-fs-13 text-kn-text-2" data-testid="credit-requests-more">
          Menampilkan {rows.length} dari {total} pengajuan (terbaru dulu). Putuskan yang tampil untuk melihat sisanya.
        </p>
      )}

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={buka.customer_name} testId="credit-request-detail"
          subtitle={`${buka.number} · ${entityLabel(buka.entity)}`}
          footer={canApprove || buka.can_cancel ? (<>
            <Button testId={`credit-request-cancel-${buka.id}`} disabled={actions.busyId === buka.id} onClick={() => actions.cancel(buka, ctx)}>Batalkan</Button>
            {canApprove && <Button testId={`credit-request-reject-${buka.id}`} disabled={mati} onClick={() => actions.reject(buka, ctx)}>Tolak</Button>}
            {canApprove && <Button jenis="utama" testId={`credit-request-approve-${buka.id}`} disabled={mati} onClick={() => actions.approve(buka, ctx)}>Setujui</Button>}
          </>) : null}>
          <div className="grid gap-4">
            <div>
              <p className="mb-1 text-fs-12 text-kn-text-2">Perubahan (lama → baru)</p>
              <ChangeLines req={buka} />
            </div>
            <div><p className="text-fs-12 text-kn-text-2">Alasan</p><p className="text-fs-14">{buka.reason}</p></div>
            <div><p className="text-fs-12 text-kn-text-2">Diajukan</p><p className="text-fs-14">{buka.requested_by} · {formatDate(buka.created_at)}</p></div>
            {canApprove && buka.blocked_reason && (
              <p className="notice-bar warning text-fs-13" data-testid={`credit-request-blocked-${buka.id}`}>
                Anda yang mengajukan, jadi rekan lain yang memutus.</p>
            )}
            {!canApprove && !buka.can_cancel && <p className="text-fs-13 text-kn-text-2">Menunggu pemutus.</p>}
            {buka.customer_id && <CustomerExposureBox customerId={buka.customer_id} selectedEntity={buka.entity_id || buka.entity?.id} />}
          </div>
        </DetailPopup>
      )}
    </div>
  );
}
