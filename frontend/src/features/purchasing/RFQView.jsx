/**
 * RFQ / Penawaran — minta harga ke beberapa pemasok, bandingkan, pilih pemenang, jadi PO.
 * Yang siap diputuskan (semua sudah menawar, atau batas waktunya lewat dan sudah ada penawaran) di atas; urutan dari server.
 */
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatDateShort } from "../../utils/formatters";
import { can } from "../../config/roles";
import { WRITE_BLOCK_HINT } from "../../utils/writeScope";
import { domainLabels } from "../../utils/statusVocab";
import useFocusDoc from "../../hooks/useFocusDoc";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import { usePtBelumDipilih } from "../../components/EntityGatedButton";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FocusNotice from "../../components/FocusNotice";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import RFQCreateModal from "./RFQCreateModal";
import RFQDetailPanel from "./RFQDetailPanel";
import { Samping, cakupan, useDaftarBerstatus } from "./daftarBagian";

const LABEL = domainLabels("rfq");
const statusTampil = (r) => (r.siap_diputuskan ? "siap" : r.status);
const asal = (r) => (r.source === "pr" ? r.pr_number : "Manual");
const poHasil = (r) => (r.award?.po_numbers || []).join(", ");

const KOLOM = [
  { key: "rfq_number", header: "Nomor", mobile: "subtitle", render: (r) => <span className="font-bold text-kn-action">{r.rfq_number}</span> },
  { key: "title", header: "Judul", mobile: "title", lebar: 250 },
  { key: "asal", header: "Asal", mobile: "hidden", render: asal },
  { key: "warehouse_name", header: "Gudang", mobile: "hidden", lebar: 160 },
  { key: "items", header: "Barang", align: "right", mobile: "hidden", render: (r) => `${(r.items || []).length} barang` },
  { key: "quotes", header: "Penawaran", align: "right", mobile: "subtitle",
    render: (r) => `${r.quoted_count ?? 0} dari ${r.supplier_count ?? 0} pemasok` },
  { key: "due_date", header: "Batas waktu", align: "right", mobile: "subtitle",
    render: (r) => (r.due_date ? <>{formatDateShort(r.due_date)}{r.lewat_batas && <Samping perlu>lewat</Samping>}</> : "—") },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <><StatusBadge status={statusTampil(r)} domain="rfq" testId={`rfq-status-${r.id}`} /><Samping>{poHasil(r)}</Samping></> },
];
const CSV = [
  { key: "rfq_number", header: "Nomor" }, { key: "title", header: "Judul" }, { header: "Asal", get: asal },
  { key: "warehouse_name", header: "Gudang" }, { header: "Barang", type: "int", get: (r) => (r.items || []).length },
  { key: "quoted_count", header: "Pemasok menawar", type: "int" }, { key: "supplier_count", header: "Pemasok diundang", type: "int" },
  { key: "due_date", header: "Batas waktu", type: "date" }, { header: "Status", get: (r) => LABEL[statusTampil(r)] }, { header: "PO", get: poHasil },
];

export default function RFQView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [detailId, setDetailId] = useState(null);
  const params = useMemo(() => cakupan(selectedEntity), [selectedEntity]);
  const h = useDaftarBerstatus("/rfqs", { params, status, search });

  const canCreate = can(currentUser?.permissions, "rfq", "create");
  const writable = !usePtBelumDipilih(selectedEntity || "all");
  const fokus = useFocusDoc(focusDoc, "rfq", async (id) => {   // PK-44 — tautan dokumen
    await axios.get(`${API}/rfqs/${id}`);
    setDetailId(id);
  }, onClearFocus);

  const semua = ["draft", "open", "awarded", "cancelled"].reduce((n, s) => n + h.jumlah(s), 0);
  const disaring = Boolean(status || search);
  const kartu = (k, label) => ({ label, value: h.jumlah(k), testId: `rfq-angka-${k}`, active: status === k, onClick: () => setStatus(status === k ? "" : k) });

  return (
    <div data-testid="rfq-view" className="view-container">
      <PageHeader title="RFQ / Penawaran" testId="rfq-header"
        help="Minta harga ke beberapa pemasok sekaligus, bandingkan, lalu pilih pemenangnya. PO dibuat dari harga pemenang." />
      <MetricRow testId="rfq-angka" items={[
        kartu("siap", "Siap diputuskan"), kartu("open", "Berjalan"), kartu("draft", "Draf"), kartu("awarded", "Pemenang dipilih")]} />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="rfq-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="rfq-error" />
      <FocusNotice {...fokus} testId="rfq-focus-notice" />
      <ListToolbar testId="rfq-bilah" count={`${h.total} RFQ`}
          actions={canCreate && (
            <Button jenis="utama" icon={Plus} testId="rfq-create-button" disabled={!writable} title={writable ? undefined : WRITE_BLOCK_HINT}
              onClick={() => setShowCreate(true)}>Buat RFQ</Button>)}>
          <SearchInput value={search} onChange={setSearch} placeholder="Cari nomor, judul, permintaan, atau pemasok" testId="rfq-search" />
          <FilterSelect testId="rfq-status" ariaLabel="Status RFQ" value={status} onChange={setStatus}
            options={[{ key: "", label: "Semua status", count: semua }, ...["siap", "open", "draft", "awarded", "cancelled"]
              .map((k) => ({ key: k, label: LABEL[k], count: h.jumlah(k) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="rfq-list" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh}
        rowTestId={(r) => `rfq-row-${r.id}`} onRowClick={(r) => setDetailId(r.id)} activeKey={detailId} what="RFQ"
        filtered={disaring} onReset={() => { setStatus(""); setSearch(""); }}
        empty={disaring ? "Tidak ada RFQ yang cocok." : (
          <EmptyState testId="rfq-empty" title="Belum ada RFQ." text="Buat RFQ dari permintaan yang disetujui, atau langsung, untuk membandingkan harga pemasok."
            actionLabel={canCreate && writable ? "Buat RFQ" : undefined} onAction={canCreate && writable ? () => setShowCreate(true) : undefined} />)}
        footer={<PaginationBar {...propHalaman(h)} label="RFQ" testId="rfq-pager"
          exportConfig={{ filename: "rfq", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      <RFQCreateModal open={showCreate} selectedEntity={selectedEntity} onClose={() => setShowCreate(false)} onError={setGalat}
        onCreated={(rfq) => { setShowCreate(false); setNotice(`${rfq.rfq_number} dibuat.`); h.refresh(); setDetailId(rfq.id); }} />
      {detailId && (
        <RFQDetailPanel rfqId={detailId} currentUser={currentUser} onClose={() => setDetailId(null)}
          onChanged={(msg) => { if (msg) setNotice(msg); h.refresh(); }} />
      )}
    </div>
  );
}
