import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import { useAppNav } from "../../context/AppNavContext";
import { usePagedList } from "../../hooks/usePagedList";
import { formatCurrency } from "../../utils/formatters";
import { CreditStatusPill, StatusBadge } from "./crmUtils";
import CustomerFormModal from "./CustomerFormModal";
import Customer360Panel from "./Customer360Panel";
import { can, dataScopeOf } from "../../config/roles";

// FASE P6 — kolom Unduh CSV. Mengikuti kolom yang TERLIHAT di tabel, ditambah angka yang
// di layar hanya tampil ringkas (limit & tunggakan) supaya berkasnya bisa dipakai
// MENGHITUNG, bukan cuma dibaca ulang.
const CSV_COLUMNS = [
  { key: "code", header: "Kode" },
  { key: "name", header: "Nama toko / brand" },
  { key: "city", header: "Kota" },
  { key: "segment", header: "Segment" },
  { key: "assigned_sales_name", header: "Sales" },
  { header: "Piutang", type: "num", get: (r) => Number(r.credit?.ar_outstanding || 0) },
  { header: "Tunai belum dibayar", type: "num", get: (r) => Number(r.credit?.tunai_belum_dibayar || 0) },   // di luar batas kredit
  { header: "Limit Kredit", type: "num",
    get: (r) => Number(r.credit?.credit_limit || 0) },   // CR-T1 — plafon yang berlaku (profil kredit)
  { header: "Tunggakan", type: "num", get: (r) => Number(r.credit?.overdue_amount || 0) },
  { header: "Status Kredit", get: (r) => r.credit?.status || "active" },
];

const SEGMEN = ["Retail", "Wholesale", "Distributor", "VIP"];
const KREDIT = [{ key: "", label: "Semua kredit" }, { key: "active", label: "Sehat" }, { key: "warning", label: "Perhatian" }, { key: "blocked", label: "Terblokir" }];
const STATUS = [{ key: "", label: "Semua status" }, { key: "active", label: "Aktif" }, { key: "inactive", label: "Nonaktif" }, { key: "merged", label: "Digabung" }];
const angka = (v) => Number(v || 0);

/** Daftar pelanggan + filter (segment / status kredit / sales) + Customer 360. */
export default function CustomerList({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [salesUsers, setSalesUsers] = useState([]);
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [segment, setSegment] = useState("");
  const [creditStatus, setCreditStatus] = useState("");
  const [salesFilter, setSalesFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");   // PLG-T11 — "" = aktif + nonaktif (bawaan server: tanpa digabung)
  const [showForm, setShowForm] = useState(false);
  const [editTarget, setEditTarget] = useState(null);
  const [selectedId, setSelectedId] = useState(null);

  // Deep-link (Meja Finance "uang masuk" / meja lain): saring daftar ke pelanggan + buka Customer 360.
  useEffect(() => {
    if (focusDoc?.focus_type !== "customer" || !focusDoc.focus_id) return;
    if (focusDoc.number) setSearch(focusDoc.number);
    setSelectedId(focusDoc.focus_id);
    onClearFocus?.();
  }, [focusDoc?.focus_id]); // eslint-disable-line
  const [opError, setOpError] = useState("");

  const role = currentUser?.role;
  // G2-C1 Fase 0 (S6) — "Semua pelanggan" + saringan sales = cakupan data peran `data_scope` "semua" (sama dengan
  // penyaring server `customer_service.scope_query`), bukan nama peran admin/manager.
  const isManager = dataScopeOf(role) === "semua";
  const canCreate = can(currentUser?.permissions, "customer", "create");   // POST /customers

  // P2 — paginasi server-side (kontrak {items,total,...}) + pencarian q server-side.
  const params = useMemo(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    if (segment) p.segment = segment;
    if (creditStatus) p.credit_status = creditStatus;
    if (salesFilter) p.assigned_sales_id = salesFilter;
    if (statusFilter) p.status = statusFilter;
    return p;
  }, [selectedEntity, segment, creditStatus, salesFilter, statusFilter]);

  const paged = usePagedList("/customers", { pageSize: 20, params, search });
  const load = paged.refresh;

  useEffect(() => { loadSales(); }, []); // eslint-disable-line

  async function loadSales() {
    try {
      const r = await axios.get(`${API}/sales-users`);
      setSalesUsers(Array.isArray(r.data) ? r.data : []);
    } catch (e) { /* non-blocking */ }
  }

  const { go, canOpen } = useAppNav();
  const disaring = Boolean(search || segment || creditStatus || salesFilter || statusFilter);
  const lepasSaringan = () => { setSearch(""); setSegment(""); setCreditStatus(""); setSalesFilter(""); setStatusFilter(""); };

  if (selectedId) {
    return (
      <Customer360Panel customerId={selectedId} currentUser={currentUser} salesUsers={salesUsers} selectedEntity={selectedEntity}
        onBack={() => setSelectedId(null)}
        onChanged={(msg) => { if (msg) setNotice(msg); load(); }}
        onError={(m) => setOpError(m)} />
    );
  }

  return (
    <div data-testid="customer-list">
      {notice && (
        <div className="notice-bar success" data-testid="customer-notice">
          <span>{notice}</span><button onClick={() => setNotice("")}>×</button>
        </div>
      )}
      <ErrorNotice message={opError} onDismiss={() => setOpError("")} testId="customer-error" />
      <div className="grid grid-cols-1 gap-3">
        <ListToolbar testId="customer-bilah" count={<span data-testid="customer-list-title">{paged.total} pelanggan{isManager ? "" : " saya"}</span>}
          actions={<>
            {canOpen("customers-master") && <RowMenu teks="Impor dan ekspor" label="Impor dan ekspor" testId="customer-impor-menu" items={[
              { key: "impor", label: "Impor CSV dan nonaktifkan pelanggan", testId: "customer-impor-buka", onClick: () => go("customers-master") },
            ]} />}
            {canCreate && <Button jenis="utama" icon={Plus} testId="customer-create-button" onClick={() => { setEditTarget(null); setShowForm(true); }}>Pelanggan baru</Button>}
          </>}>
          <SearchInput value={search} onChange={setSearch} placeholder="Cari nama, kode, atau kota" testId="customer-search" />
          <FilterSelect value={segment} onChange={setSegment} ariaLabel="Segmen" testId="customer-filter-segment"
            options={[{ key: "", label: "Semua segmen" }, ...SEGMEN.map((s) => ({ key: s, label: s }))]} />
          <FilterSelect value={creditStatus} onChange={setCreditStatus} ariaLabel="Status kredit" testId="customer-filter-credit" options={KREDIT} />
          <FilterSelect value={statusFilter} onChange={setStatusFilter} ariaLabel="Status pelanggan" testId="customer-filter-status" options={STATUS} />
          {isManager && <FilterSelect value={salesFilter} onChange={setSalesFilter} ariaLabel="Sales" testId="customer-filter-sales"
            options={[{ key: "", label: "Semua sales" }, ...salesUsers.map((s) => ({ key: s.id, label: s.name }))]} />}
        </ListToolbar>
        <ResponsiveTable testId="customer" rows={paged.items} rowTestId={(c) => `customer-row-${c.id}`} what="pelanggan"
          loading={paged.loading} error={paged.error} onRetry={load} filtered={disaring} onReset={lepasSaringan}
          empty="Belum ada pelanggan." onRowClick={(c) => setSelectedId(c.id)}
          columns={[
            { key: "name", header: "Nama toko", mobile: "title", render: (c) => <><b>{c.name}</b><StatusBadge status={c.status} testId={`customer-status-${c.id}`} /></> },
            { key: "code", header: "Kode", mobile: "subtitle", render: (c) => [c.code, c.city].filter(Boolean).join(" · ") },
            { key: "segment", header: "Segmen", priority: 3, render: (c) => c.segment || "Retail" },
            isManager && { key: "sales", header: "Sales", priority: 2, render: (c) => c.assigned_sales_name || "Belum ada" },
            { key: "ar", header: "Piutang", align: "right", mobile: "amount", render: (c) => {
              const ar = angka(c.credit?.ar_outstanding), limit = angka(c.credit?.credit_limit);   // CR-T1 — plafon yang berlaku (profil kredit)
              return <span className={limit > 0 && ar >= limit ? "font-bold text-kn-danger-text" : ""}>{formatCurrency(ar)}
                {angka(c.credit?.tunai_belum_dibayar) > 0 && <span className="block text-fs-12 font-normal text-kn-text-2" data-testid={`customer-tunai-${c.id}`}>tunai {formatCurrency(c.credit.tunai_belum_dibayar)}</span>}</span>;
            } },
            { key: "overdue", header: "Lewat jatuh tempo", align: "right", priority: 1, render: (c) => (angka(c.credit?.overdue_amount) > 0 ? <span className="text-kn-danger-text">{formatCurrency(c.credit.overdue_amount)}</span> : formatCurrency(0)) },
            { key: "limit", header: "Batas kredit", align: "right", priority: 4, render: (c) => (angka(c.credit?.credit_limit) > 0 ? formatCurrency(c.credit.credit_limit) : "Tanpa batas") },
            { key: "credit", header: "Kredit", mobile: "badge", render: (c) => <CreditStatusPill status={c.credit?.status || "active"} /> },
          ]}
          footer={<PaginationBar {...propHalaman(paged)} testId="customer-pager" label="pelanggan"
            exportConfig={{ columns: CSV_COLUMNS, rows: paged.items, fetchAll: paged.fetchAll, filename: "pelanggan" }} />} />
      </div>

      <CustomerFormModal open={showForm} editTarget={editTarget} currentUser={currentUser}
        salesUsers={salesUsers} selectedEntity={selectedEntity}
        onClose={() => setShowForm(false)}
        onSaved={(c, isEdit) => { setShowForm(false); setNotice(`Pelanggan ${c.name} ${isEdit ? "diperbarui" : "dibuat"}.`); load(); }}
        onError={(m) => setOpError(m)} />
    </div>
  );
}
