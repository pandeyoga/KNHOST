/**
 * Permintaan Pembelian (PR) — kebutuhan barang → persetujuan → PO. Sumber: manual, saran beli, pesanan khusus.
 * Daftar berhalaman dari server; klik baris membuka jendela rincian. Baris yang bisa digabung bisa dicentang: bilah gabung
 * dan saran kelompoknya baru muncul sesudah ada yang dicentang (dulu panel saran selalu menutupi daftar).
 */
import { useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDateShort } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { actorLabel } from "../../utils/actorLabel";
import { can } from "../../config/roles";
import useFocusDoc from "../../hooks/useFocusDoc";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FocusNotice from "../../components/FocusNotice";
import LineFilter from "../../components/LineFilter";   // FASE L
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringHp from "../../components/SaringHp";
import StatusBadge from "../../components/StatusBadge";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import { domainLabels } from "../../utils/statusVocab";
import { MergeModal, MergeSuggestions, canMerge } from "./PrMergePanel";
import PrCreateModal from "./PrCreateModal";
import DetailPanel from "./PurchaseRequisitionDetailPanel";
import { CentangBaris, Samping, cakupan, useDaftarBerstatus } from "./daftarBagian";
import { SOURCE_LABEL } from "./prConstants";

const STATUS = Object.entries(domainLabels("purchase_requisition"));
const sumber = (pr) => SOURCE_LABEL[pr.source] || String(pr.source || "—").replace(/_/g, " ");
const CSV = [
  { key: "number", header: "Nomor" }, { header: "Barang", get: (r) => (r.items || []).map((i) => i.product_name).join("; ") },
  { key: "warehouse_name", header: "Gudang" }, { header: "Sumber", get: sumber }, { key: "created_by", header: "Peminta" },
  { key: "needed_by_date", header: "Dibutuhkan", type: "date" }, { key: "total_est_amount", header: "Perkiraan", type: "money" },
  { header: "Status", get: (r) => domainLabels("purchase_requisition")[r.status] || r.status }, { key: "po_number", header: "Nomor PO" },
];

export default function PurchaseRequisitions({ currentUser, selectedEntity = "all", focusDoc, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [line, setLine] = useState("");
  const [toast, setToast] = useState("");
  const [galat, setGalat] = useState("");
  const [rinci, setRinci] = useState(null);
  const [buat, setBuat] = useState(false);
  const [picked, setPicked] = useState({});    // id → PR (disimpan utuh: pilihan bisa lintas halaman)
  const [merge, setMerge] = useState(null);    // { prs, supplier, label }
  const [mergeKey, setMergeKey] = useState(0);
  const [products, setProducts] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const canApprove = can(currentUser?.permissions, "purchase_requisition", "approve");
  const canPo = can(currentUser?.permissions, "purchase_order", "create");   // P15 — gabung = buat PO

  const params = useMemo(() => ({ ...cakupan(selectedEntity), ...(line ? { line } : {}) }), [selectedEntity, line]);
  const h = useDaftarBerstatus("/purchase-requisitions", { params, status, search });
  const semua = Object.values(h.per).reduce((a, b) => a + Number(b || 0), 0);

  useEffect(() => {
    const ambil = (url, simpan) => axios.get(`${API}${url}`)
      .then((r) => simpan(Array.isArray(r.data) ? r.data : (r.data?.items || [])))
      .catch((e) => setGalat(`Data pendukung tidak bisa dimuat: ${apiErrorText(e)}`));
    ambil("/products", setProducts); ambil("/warehouses", setWarehouses); ambil("/suppliers", setSuppliers);
  }, []);

  async function openDetail(id) {
    const res = await axios.get(`${API}/purchase-requisitions/${id}`);
    setRinci(res.data);
  }
  const buka = (pr) => openDetail(pr.id).catch((e) => setGalat(apiErrorText(e, "Rincian permintaan tidak bisa dibuka.")));
  const fokus = useFocusDoc(focusDoc, "purchase_requisition", openDetail, onClearFocus);   // tautan dari Meja MD

  const pilihan = Object.values(picked);
  const centang = (pr) => setPicked((c) => { const n = { ...c }; if (n[pr.id]) delete n[pr.id]; else n[pr.id] = pr; return n; });
  async function gabungKelompok(g) {
    try {
      const prs = await Promise.all(g.prs.map((p) => picked[p.pr_id]
        || h.items.find((x) => x.id === p.pr_id) || axios.get(`${API}/purchase-requisitions/${p.pr_id}`).then((r) => r.data)));
      setPicked(Object.fromEntries(prs.map((p) => [p.id, p])));
      setMerge({ prs, supplier: g.supplier_id, label: [g.supplier_code, g.supplier_name].filter(Boolean).join(" · ") });
    } catch (e) { setGalat(apiErrorText(e, "Kelompok permintaan tidak bisa dibuka.")); }
  }

  const disaring = Boolean(status || search || line);
  const bersihkan = () => { setStatus(""); setSearch(""); setLine(""); };
  const kartu = (k) => ({ active: status === k, onClick: () => setStatus(status === k ? "" : k) });

  const kolom = [
    canPo && { key: "pilih", header: "", mobile: "hidden", render: (pr) => (canMerge(pr)
      ? <CentangBaris testId={`pr-pick-${pr.id}`} label={`Pilih ${pr.number} untuk digabung`} checked={!!picked[pr.id]} onChange={() => centang(pr)} />
      : <span aria-hidden="true" />) },
    { key: "number", header: "Nomor", mobile: "subtitle", render: (pr) => <span className="font-bold text-kn-action">{pr.number}</span> },
    { key: "barang", header: "Barang", mobile: "title", lebar: 260,
      render: (pr) => <><span title={(pr.items || []).map((i) => i.product_name).join(", ")}>{pr.items?.[0]?.product_name || "—"}</span>
        {pr.items?.length > 1 && <Samping>+{pr.items.length - 1} barang</Samping>}</> },
    { key: "warehouse_name", header: "Gudang", lebar: 150, mobile: "hidden" },
    { key: "created_by", header: "Peminta", mobile: "subtitle", lebar: 140, render: (pr) => actorLabel(pr.created_by) },
    { key: "needed_by_date", header: "Dibutuhkan", align: "right", mobile: "subtitle",
      render: (pr) => (pr.needed_by_date ? formatDateShort(pr.needed_by_date) : "—") },
    { key: "total_est_amount", header: "Perkiraan", align: "right", mobile: "amount", render: (pr) => formatCurrency(pr.total_est_amount) },
    { key: "status", header: "Status", mobile: "badge",
      render: (pr) => (
        <><StatusBadge status={pr.status} domain="purchase_requisition" testId={`pr-status-pill-${pr.status}`} />
          {pr.po_number && ["approved", "converted"].includes(pr.status) && (
            <span className="max-sm:hidden"><Samping testId={`pr-po-number-${pr.id}`}>{pr.po_number}</Samping>
              {pr.status === "approved" && pr.realization_status === "partially_realized" && <Samping perlu testId={`pr-partial-${pr.id}`}>sebagian</Samping>}</span>)}</>) },
  ];

  return (
    <div data-testid="purchase-requisitions-view" className="view-container">
      <PageHeader title="Permintaan Pembelian (PR)" testId="pr-header"
        help="Kebutuhan barang dari gudang, saran beli, atau pesanan khusus. Disetujui dulu, lalu dijadikan pesanan pembelian (PO)." />
      <MetricRow testId="pr-metrics" items={[
        { label: "Semua permintaan", value: semua || h.total, testId: "pr-metric-total", active: !status, onClick: () => setStatus("") },
        { label: "Menunggu persetujuan", value: h.jumlah("pending_approval"), testId: "pr-metric-pending", ...kartu("pending_approval") },
        { label: "Disetujui, belum jadi PO", value: h.jumlah("approved"), testId: "pr-metric-approved", ...kartu("approved") },
        { label: "Jadi PO", value: h.jumlah("converted"), testId: "pr-metric-converted", ...kartu("converted") },
      ]} />
      <OkNotice message={toast} onDismiss={() => setToast("")} testId="pr-toast" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="pr-error" />
      <FocusNotice {...fokus} />

      <ListToolbar testId="pr-toolbar" count={`${h.total} permintaan`}
          actions={<>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="pr-refresh" onClick={h.refresh} />
            <Button jenis="utama" icon={Plus} testId="pr-create-btn" onClick={() => setBuat(true)}>Buat permintaan</Button>
          </>}>
          <SearchInput testId="pr-search" placeholder="Cari nomor, barang, gudang, atau peminta" value={search} onChange={setSearch} />
          <SaringHp testId="pr-saring" aktif={[line, status].filter(Boolean).length} onReset={() => { setLine(""); setStatus(""); }}>
          <LineFilter value={line} onChange={setLine} storageKey="purchase-requisitions"
            allowed={currentUser?.allowed_line_codes} testId="pr-line-filter" />
          <FilterSelect testId="pr-status-filter" ariaLabel="Status" value={status} onChange={setStatus}
            options={[{ key: "", label: "Semua status", count: semua }, ...STATUS.map(([key, label]) => ({ key, label, count: h.jumlah(key) }))]} />
          </SaringHp>
      </ListToolbar>
      {pilihan.length > 0 && (
        <div className="kn-toolbar" data-testid="pr-merge-bar">
          <b className="text-fs-13">{pilihan.length} permintaan dipilih</b>
          <Button kecil jenis="teks" onClick={() => setPicked({})}>Batal pilih</Button>
          <Button kecil jenis="utama" testId="pr-merge-open" disabled={pilihan.length < 2}
            title={pilihan.length < 2 ? "Pilih paling sedikit dua permintaan" : undefined}
            onClick={() => setMerge({ prs: pilihan, supplier: "" })}>Gabung jadi 1 PO</Button>
          <MergeSuggestions entityId={selectedEntity} reloadKey={mergeKey} canAct={canPo} onPick={gabungKelompok} untuk={pilihan.map((p) => p.id)} />
        </div>
      )}

      <ResponsiveTable testId="pr-tabel" columns={kolom} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={buka} activeKey={rinci?.id} rowTestId={(pr) => `pr-row-${pr.id}`} what="permintaan pembelian"
        filtered={disaring} onReset={bersihkan}
        empty={disaring ? "Tidak ada permintaan yang cocok." : (
          <EmptyState testId="pr-empty" title="Belum ada permintaan pembelian." text="Ajukan barang yang perlu dibeli; sesudah disetujui bisa dijadikan PO."
            actionLabel="Buat permintaan" onAction={() => setBuat(true)} />)}
        footer={<PaginationBar {...propHalaman(h)} label="permintaan" testId="pr-pager"
          exportConfig={{ filename: "permintaan-pembelian", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      {rinci && (
        <DetailPanel pr={rinci} canApprove={canApprove} suppliers={suppliers} warehouses={warehouses} currentUser={currentUser}
          onBack={() => setRinci(null)} onChanged={(msg) => { setToast(msg); h.refresh(); }}
          reload={(id) => openDetail(id).catch((e) => setGalat(apiErrorText(e)))} />
      )}
      {merge && (
        <MergeModal prs={merge.prs} suppliers={suppliers} presetSupplier={merge.supplier} presetSupplierLabel={merge.label}
          onClose={() => setMerge(null)}
          onDone={(res) => { setMerge(null); setPicked({}); setMergeKey((k) => k + 1); h.refresh();
            setToast(`${res.po?.po_number} dibuat dari ${(res.prs || []).map((p) => p.number).join(", ")}.`); }} />
      )}
      {buat && (
        <PrCreateModal products={products} warehouses={warehouses} suppliers={suppliers} selectedEntity={selectedEntity}
          onCancel={() => setBuat(false)}
          onCreated={(pr) => { setToast(`${pr.number} dibuat.`); setBuat(false); h.refresh(); }} />
      )}
    </div>
  );
}
