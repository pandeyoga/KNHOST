/**
 * Permintaan Internal (PIN), satu layar untuk komputer dan HP:
 *  - Sales/Admin Sales: mengajukan barang dari PT lain dan memantau statusnya.
 *  - Yang berwenang (`meta.can_decide`): memilih PT sumber lalu menjadikannya transaksi antar-PT, atau menolak.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import QtyDual from "../../components/QtyDual";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { actorLabel } from "../../utils/actorLabel";
import { notifySuccess } from "../../utils/feedback";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import InternalRequestCreateModal from "./InternalRequestCreateModal";
import PermintaanInternalRincian, { PinStatus } from "./PermintaanInternalRincian";
import { apiText, getInternalRequest, listInternalRequests, PIN_STATUS_LABEL, pinMeta } from "./internalRequestsApi";

const teksBaris = (r) => [r.number, r.reason, r.source_entity_name, r.interco_number_buyer, r.interco_number_seller, r.requested_by, r.source_order_number,
  ...(r.items || []).map((it) => `${it.sku || ""} ${it.product_name || ""}`)].join(" ");
const barangTeks = (r) => (r.items || []).map((it) => `${it.product_name} ${formatQty(it.quantity)} ${it.unit || ""}`.trim()).join("; ");
const KOLOM_UNDUH = [
  { header: "Nomor", get: (r) => r.number }, { header: "Barang", get: barangTeks }, { header: "Dibutuhkan", get: (r) => r.needed_date || "" },
  { header: "Alasan", get: (r) => r.reason || "" }, { header: "PT sumber", get: (r) => r.source_entity_name || "" },
  { header: "Perkiraan nilai", get: (r) => r.est_value }, { header: "Status", get: (r) => PIN_STATUS_LABEL[r.status] || r.status }];

export default function InternalRequestsView({ currentUser, selectedEntity = "all", focusDoc, onClearFocus, focusId = "" }) {
  const [items, setItems] = useState([]);
  const [summary, setSummary] = useState({});
  const [meta, setMeta] = useState({ can_decide: false, can_pick_source: false });
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const daftar = useDaftarLokal(items, teksBaris, { reset: `${status}|${selectedEntity}` });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      // Jumlah per status dihitung TANPA penyaring status; daftar tetap per status.
      const [res, all] = await Promise.all([
        listInternalRequests(status ? { ...params, status } : params), status ? listInternalRequests(params) : null]);
      setItems(res.items || (Array.isArray(res) ? res : []));
      setSummary((all || res).summary || {});
      setError("");
    } catch (e) { setError(apiText(e, "Permintaan internal gagal dimuat.")); } finally { setLoading(false); }
  }, [status, selectedEntity]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { pinMeta().then((m) => m && setMeta(m)).catch(() => {}); }, []);

  const openDetail = useCallback(async (id) => {
    try { setDetail(await getInternalRequest(id)); } catch (e) { setError(apiText(e, "Rincian permintaan gagal dimuat.")); }
  }, []);
  // Tautan dari Meja Admin Sales, notifikasi, atau HP → langsung membuka permintaannya.
  useEffect(() => {
    const id = focusId || (focusDoc?.focus_type === "internal_request" && focusDoc.focus_id) || "";
    if (!id) return;
    setStatus(""); openDetail(id);
    if (!focusId) onClearFocus?.();
  }, [focusId, focusDoc?.focus_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const per = summary.by_status || {};
  const semua = Object.values(per).reduce((s, n) => s + (Number(n) || 0), 0);
  const pilihan = [{ key: "", label: "Semua status", count: summary.by_status ? semua : undefined },
    ...Object.entries(PIN_STATUS_LABEL).map(([key, label]) => ({ key, label, count: summary.by_status ? per[key] || 0 : undefined }))];
  const kolom = useMemo(() => [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => <span className="whitespace-nowrap">{r.number}</span> },
    { key: "barang", header: "Barang", mobile: "title", lebar: 230, render: (r) => `${r.items?.[0]?.product_name || "Tanpa barang"}${r.items?.length > 1 ? ` dan ${r.items.length - 1} lainnya` : ""}` },
    { key: "jumlah", header: "Jumlah", align: "right", render: (r) => (r.items?.length === 1
      ? <QtyDual rolls={r.items[0].qty_rolls} measure={r.items[0].quantity} unit={r.items[0].unit} /> : `${r.items?.length || 0} barang`) },
    { key: "needed_date", header: "Dibutuhkan", render: (r) => (r.needed_date ? formatDate(r.needed_date) : "Tidak ditentukan") },
    { key: "reason", header: "Alasan", lebar: 190, mobileWrap: true, render: (r) => (<>
      <span className="block truncate max-sm:whitespace-normal">{[r.reason, r.source_order_number && `untuk ${r.source_order_number}`].filter(Boolean).join(", ") || "—"}</span>
      <span className="block text-fs-12 text-kn-text-2">oleh {actorLabel(r.requested_by)}</span></>) },
    { key: "sumber", header: "PT sumber", render: (r) => (r.interco_number_buyer
      ? <span data-testid={`pin-ic-${r.id}`}>{r.interco_number_buyer}</span> : r.source_entity_name || "Belum ditentukan") },
    { key: "est_value", header: "Perkiraan", align: "right", mobile: "amount", render: (r) => formatCurrency(r.est_value) },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <PinStatus status={r.status} /> },
  ], []);

  return (
    <div data-testid="internal-requests-view" className="grid grid-cols-1 gap-3">
      <ListToolbar testId="pin-bilah"
        count={loading && !items.length ? "" : `${daftar.shown.length.toLocaleString("id-ID")} permintaan${Number(summary.open_value) > 0 ? `, menunggu senilai ${formatCurrency(summary.open_value)}` : ""}`}
        actions={<Button jenis="utama" icon={Plus} testId="pin-create-btn" onClick={() => setShowCreate(true)}>Buat permintaan</Button>}>
        <SearchInput testId="pin-search" value={daftar.q} onChange={daftar.setQ} placeholder="Cari nomor, barang, atau alasan" />
        <FilterSelect testId="pin-status" ariaLabel="Status permintaan" value={status} onChange={setStatus} options={pilihan} />
      </ListToolbar>
      {items.length > 0 && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="pin-error" />}
      <ResponsiveTable testId="pin-table" rows={daftar.pageRows} columns={kolom} rowTestId={(r) => `pin-row-${r.id}`} onRowClick={(r) => openDetail(r.id)}
        loading={loading && !items.length} error={items.length ? null : error || null} onRetry={load} what="permintaan internal"
        filtered={Boolean(daftar.q || status)} onReset={() => { daftar.setQ(""); setStatus(""); }}
        empty="Belum ada permintaan internal. Barang yang ada di PT lain bisa diminta dari sini atau dari Papan Stok."
        footer={<PaginationBar {...daftar.pager} label="permintaan" testId="pin-pager"
          exportConfig={{ columns: KOLOM_UNDUH, rows: daftar.pageRows, fetchAll: async () => daftar.shown, filename: "permintaan-internal" }} />} />
      {detail && (
        <PermintaanInternalRincian key={detail.id} req={detail} canDecide={!!meta.can_decide} currentUser={currentUser} onClose={() => setDetail(null)}
          onChanged={(msg, fresh) => { notifySuccess(msg); if (fresh) setDetail(fresh); load(); }} />)}
      {showCreate && (
        <InternalRequestCreateModal open onClose={() => setShowCreate(false)}
          onCreated={(doc) => { setShowCreate(false); notifySuccess(`${doc?.number || "Permintaan"} diajukan, menunggu ditindak.`); load(); }} />)}
    </div>
  );
}
