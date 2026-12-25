/**
 * Persetujuan izin kredit (KN_17 §5.2 / S37; CR-T3 — lingkup, sisa, masa berlaku, alasan).
 *
 * G7-L4 — satu bilah (cari + status) dan satu baris per izin; memutus dari jendela "Tinjau" yang menampilkan isi izin dan
 * keadaan kredit pelanggannya dulu.
 */
import { useEffect, useState } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import ConfirmModal from "../../components/ConfirmModal";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import OkNotice from "../../components/OkNotice";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { fmtDate } from "./crmUtils";
import { can } from "../../config/roles";
import { docStatusLabel } from "../../utils/docStatus";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { apiErrorText } from "../../utils/apiError";
import { Angka, useHalaman } from "../finance/tabelUang";
import CustomerExposureBox from "./CustomerExposureBox";
import { scopeLabel } from "./creditOverrideUi";

/** Izin disetujui yang lewat masa berlaku = Kedaluwarsa. */
const keadaan = (r) => (r.status === "approved" && r.expired ? "expired" : r.status);
const NADA_IZIN = { pending: { tone: "warning", icon: "clock" }, approved: { tone: "success", icon: "check" },
  rejected: { tone: "danger", icon: "x" }, cancelled: { tone: "neutral", icon: "ban" }, expired: { tone: "neutral", icon: "ban" } };
const IzinStatus = ({ row, testId }) => (
  <StatusBadge status={keadaan(row)} {...NADA_IZIN[keadaan(row)]} label={docStatusLabel(keadaan(row))} testId={testId} />
);
const PILIHAN = [
  { key: "pending", label: "Menunggu" }, { key: "approved", label: "Disetujui" }, { key: "rejected", label: "Ditolak" },
  { key: "all", label: "Semua status" },
];
const ptName = (r) => r?.entity_name || "PT pesanan";
const berlaku = (r) => (r.status !== "approved" ? "" : r.valid_until ? fmtDate(r.valid_until) : "Tanpa batas");
const Butir = ({ label, children }) => (
  <div><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14 text-kn-text">{children}</div></div>
);

export default function CreditOverridesPanel({ currentUser }) {
  // CR-T3 — daftar dibaca pemegang `credit_override.view` (setara `customer.view` lama); memutus `credit_override.approve`.
  const perms = currentUser?.permissions;
  const canDecide = can(perms, "credit_override", "approve");
  const canView = can(perms, "credit_override", "view");
  const lihatKredit = can(perms, "customer", "view") || can(perms, "credit_profile", "view");
  const [rows, setRows] = useState([]);
  const [cari, setCari] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("pending");
  const [buka, setBuka] = useState(null);
  const [confirm, setConfirm] = useState(null); // {row, decision}
  const intent = useIntentKey("putus-izin-kredit");
  const kata = cari.trim().toLowerCase();
  const tampil = kata ? rows.filter((r) => [r.customer_name, r.requested_by, r.reason_label, r.reason, r.order_number, r.decided_by]
    .filter(Boolean).join(" ").toLowerCase().includes(kata)) : rows;
  const h = useHalaman(tampil);

  useEffect(() => { if (canView) load(); else setLoading(false); }, [tab, canView]); // eslint-disable-line

  async function load() {
    setLoading(true);
    try {
      const params = tab !== "all" ? { status: tab } : {};
      const r = await axios.get(`${API}/credit-overrides`, { params });
      setRows(Array.isArray(r.data) ? r.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat izin kredit."));
    } finally { setLoading(false); }
  }

  async function decide(row, decision, reason) {
    const body = { decision, reason };
    try {
      await intent.send(body, (k) => moneyPost(`${API}/credit-overrides/${row.id}/decision`, body, k));
      setConfirm(null); setBuka(null);
      setNotice(`Izin kredit ${row.customer_name} ${decision === "approve" ? "disetujui" : "ditolak"}.`);
      load();
      return { ok: true };
    } catch (e) {
      const error = apiErrorText(e, "Gagal memproses keputusan.");
      if (e?.response?.status === 409) {   // G2-C — sudah diputus lewat pesanannya atau orang lain: daftar terbaru tampil bersama pesannya
        setConfirm(null); setBuka(null);
        await load();
        setError(error);
      }
      return { ok: false, error };   // P1-D — galat lain tampil di dalam jendelanya, alasannya tetap
    }
  }
  const cRow = confirm?.row;

  // CR-T3 — daftar izin kredit dijaga `credit_override.view`; pembaca pelanggan tanpa izin itu tidak memanggil endpointnya.
  if (!canView) {
    return <EmptyState kind="forbidden" what="izin kredit" testId="credit-overrides-no-access" />;
  }
  return (
    <div data-testid="credit-overrides-panel">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="override-notice" />
      <h2 className="mb-2 text-fs-16 font-semibold" data-testid="overrides-title">Izin kredit</h2>
      <ListToolbar testId="overrides-toolbar" count={loading ? "" : `${tampil.length} izin`}
        actions={<IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="overrides-refresh" onClick={load} />}>
        <SearchInput value={cari} onChange={setCari} testId="overrides-search" placeholder="Cari pelanggan, pemohon, atau alasan" />
        <FilterSelect testId="override-status-filter" ariaLabel="Status izin kredit" value={tab} onChange={setTab} options={PILIHAN} />
      </ListToolbar>
      <ResponsiveTable testId="overrides-table" rows={h.pageRows} rowTestId={(r) => `override-row-${r.id}`} loading={loading}
        error={error} onRetry={load} what="izin kredit" onRowClick={setBuka} activeKey={buka?.id} cardFields={2}
        filtered={!!kata} onReset={() => setCari("")}
        empty={kata ? "Tidak ada izin kredit yang cocok." : `Tidak ada izin kredit${tab !== "all" ? ` berstatus ${PILIHAN.find((t) => t.key === tab).label.toLowerCase()}` : ""}.`}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 220, render: (r) => <b className="font-semibold">{r.customer_name}</b> },
          { key: "scope", header: "Lingkup", priority: 2, render: (r) => (
            <span data-testid={`override-scope-${r.id}`}>{scopeLabel(r)}{r.order_number ? ` · ${r.order_number}` : ""}</span>) },
          { key: "reason_label", header: "Alasan", mobile: "subtitle", lebar: 220,
            render: (r) => <span title={r.reason || undefined}>{r.reason_label || r.reason}</span> },
          { key: "requested_by", header: "Pemohon", priority: 3 },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <IzinStatus row={r} testId={`override-status-${r.id}`} /> },
          { key: "valid_until", header: "Berlaku sampai", priority: 4, render: (r) => <span data-testid={`override-valid-${r.id}`}>{berlaku(r) || "–"}</span> },
          { key: "remaining_amount", header: "Sisa (Rp)", align: "right", priority: 1,
            render: (r) => (r.status === "approved" ? <Angka v={r.remaining_amount} testId={`override-remaining-${r.id}`} /> : "–") },
          { key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (r) => <Angka v={r.amount} tebal /> },
        ]}
        actions={canDecide ? (r) => (r.status === "pending"
          ? <Button kecil testId={`override-review-${r.id}`} onClick={() => setBuka(r)}>Tinjau</Button> : null) : undefined}
        footer={tampil.length > 0 ? (
          <PaginationBar {...h.bar} testId="overrides-pager" label="izin" exportConfig={{ columns: [
            { key: "customer_name", header: "Pelanggan" }, { key: "entity_name", header: "PT" }, { key: "scope", header: "Lingkup", get: scopeLabel },
            { key: "order_number", header: "Pesanan" }, { key: "reason_label", header: "Alasan" }, { key: "requested_by", header: "Pemohon" },
            { key: "status", header: "Status", get: (r) => docStatusLabel(keadaan(r)) }, { key: "amount", header: "Nominal", type: "num" },
            { key: "remaining_amount", header: "Sisa", type: "num" }, { key: "valid_until", header: "Berlaku sampai", get: berlaku },
          ], ...h.unduh, filename: "izin-kredit" }} />
        ) : null} />

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={buka.customer_name} subtitle={`Izin kredit · ${ptName(buka)}`} testId="override-detail"
          badges={<IzinStatus row={buka} />}
          footer={buka.status === "pending" && canDecide ? (<>
            <Button testId={`override-reject-${buka.id}`} onClick={() => setConfirm({ row: buka, decision: "reject" })}>Tolak</Button>
            <Button jenis="utama" testId={`override-approve-${buka.id}`} onClick={() => setConfirm({ row: buka, decision: "approve" })}>Setujui</Button>
          </>) : null}>
          <div className="grid gap-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <Butir label="Nominal"><b className="tabular-nums">{formatCurrency(buka.amount)}</b></Butir>
              <Butir label="Lingkup">{scopeLabel(buka)}{buka.order_number ? ` · ${buka.order_number}` : ""}</Butir>
              {buka.status === "approved" && <Butir label="Sisa">{formatCurrency(buka.remaining_amount)}</Butir>}
              {buka.status === "approved" && <Butir label="Berlaku sampai">{berlaku(buka)}</Butir>}
              <Butir label="Pemohon">{buka.requested_by} · {fmtDate(buka.created_at)}</Butir>
              {buka.status !== "pending" && <Butir label="Diputus oleh">{buka.decided_by || "—"}</Butir>}
            </div>
            <Butir label="Alasan">{buka.reason_label || "—"}{buka.reason && buka.reason !== buka.reason_label ? `: ${buka.reason}` : ""}</Butir>
            {buka.status === "pending" && !canDecide && <p className="text-fs-13 text-kn-text-2">Menunggu pemutus izin kredit.</p>}
            {lihatKredit && buka.customer_id && <CustomerExposureBox customerId={buka.customer_id} selectedEntity={buka.entity_id} />}
          </div>
        </DetailPopup>
      )}

      <ConfirmModal
        open={!!confirm}
        title={confirm?.decision === "approve" ? "Setujui izin kredit" : "Tolak izin kredit"}
        message={cRow ? `${confirm.decision === "approve" ? "Setujui" : "Tolak"} izin kredit ${cRow.customer_name} di ${ptName(cRow)} sebesar ${formatCurrency(cRow.amount)} (lingkup ${scopeLabel(cRow).toLowerCase()})?` : ""}
        confirmLabel={confirm?.decision === "approve" ? "Setujui" : "Tolak"}
        danger={confirm?.decision === "reject"}
        withReason
        reasonLabel="Catatan keputusan"
        onConfirm={(reason) => decide(confirm.row, confirm.decision, reason)}
        onCancel={() => setConfirm(null)}
        testId="override-decision-confirm"
      />
    </div>
  );
}
