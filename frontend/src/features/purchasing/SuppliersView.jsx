/**
 * SuppliersView — daftar pemasok barang. Klik baris membuka kartu pemasok (jendela yang sama dengan di layar lain).
 * G4-C (VB-1) — di sini hanya pemasok PRODUK; vendor non-produk dikelola di Keuangan › Hutang.
 */
import { useEffect, useMemo, useState } from "react";
import { Lock, Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { usePagedList } from "../../hooks/usePagedList";
import { askConfirm } from "../../services/confirmService";
import apiErrorText from "../../utils/apiError";
import { domainLabels } from "../../utils/statusVocab";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { isGroupEntityPartner } from "../../components/GroupEntityBadge";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { alasanKunci } from "../catalog/kodeProduk";
import { bankSummary } from "./SupplierBankFields";
import SupplierFormModal from "./SupplierFormModal";
import { Samping, cakupan } from "./daftarBagian";

const asal = (s) => (s.origin_type === "import" ? (s.country ? `Impor, ${s.country}` : "Impor") : "Dalam negeri");
const CSV = [
  { key: "code", header: "Kode" }, { key: "kode_singkat", header: "Kode Singkat" },   // KODE — segmen pemasok di kode produk
  { key: "name", header: "Nama Pemasok" }, { key: "goods_type", header: "Jenis Barang" }, { header: "Asal", get: asal },
  { key: "npwp", header: "NPWP" }, { key: "pic_name", header: "Kontak" }, { key: "phone", header: "Telepon" }, { key: "city", header: "Kota" },
  { key: "lead_time_days", header: "Lama Kirim (hari)", type: "int" }, { header: "Rekening", get: (s) => bankSummary(s.bank) },
  { header: "Status", get: (s) => domainLabels("mitra")[s.status] || s.status },
];

export default function SuppliersView({ currentUser, selectedEntity }) {
  const { openSupplierCard } = useAppNav();
  const [entities, setEntities] = useState([]);
  const [terms, setTerms] = useState([]);
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [form, setForm] = useState(null);   // null = tertutup · {target}
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const params = useMemo(() => ({ ...cakupan(selectedEntity), jenis: "produk", ...(status ? { status } : {}) }), [selectedEntity, status]);
  const h = usePagedList("/suppliers", { pageSize: 20, params, search: cari });

  // Sisir gerbang peran (2026-10-20): buat = supplier.create, ubah = supplier.update, nonaktif = supplier.delete.
  const perms = currentUser?.permissions;
  const bolehUbah = can(perms, "supplier", "update"); const bolehNonaktif = can(perms, "supplier", "delete");
  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setEntities(Array.isArray(r.data) ? r.data : [])).catch(() => {});
    axios.get(`${API}/payment-terms`).then((r) => setTerms(Array.isArray(r.data) ? r.data.filter((t) => t.active !== false) : [])).catch(() => {});
  }, []);
  const namaPT = (id) => { const e = entities.find((x) => x.id === id); return e?.short_name || e?.legal_name || ""; };

  async function nonaktifkan(s) {
    if (!(await askConfirm({ title: `Nonaktifkan ${s.name}?`, message: "Pemasok ini tidak muncul lagi saat membuat permintaan atau PO baru. PO lama tetap berjalan.",
      confirmLabel: "Nonaktifkan", danger: true }))) return;
    try { await axios.delete(`${API}/suppliers/${s.id}`); setNotice(`${s.name} dinonaktifkan.`); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Pemasok tidak bisa dinonaktifkan.")); }
  }

  const kolom = [
    { key: "name", header: "Pemasok", mobile: "title", lebar: 240, render: (s) => <span className="font-semibold">{s.name}</span> },
    { key: "code", header: "Kode", mobile: "subtitle", render: (s) => { const kunci = alasanKunci(s.kode_singkat_kunci); return (
      <>{s.code}<span data-testid={`supplier-kode-singkat-${s.id}`} title={kunci || "Kode singkat di kode produk"} className="ml-1.5 text-fs-12 text-kn-text-2">
        {s.kode_singkat || ""}{kunci && <Lock size={12} className="ml-0.5 inline" aria-label="tidak bisa diubah" />}</span></>); } },
    { key: "goods_type", header: "Jenis barang", priority: 1, lebar: 170, render: (s) => String(s.goods_type || "").replace(/_/g, " ") },
    { key: "dipakai", header: "Dipakai", priority: 3, lebar: 130, render: (s) => (isGroupEntityPartner(s)
      ? <span data-testid={`group-entity-locked-${s.id}`} title="Data PT ini diubah di Pengaturan, Perusahaan (PT), Profil PT">PT dalam grup</span>
      : !s.entity_id || s.entity_id === "all" ? "Semua PT" : namaPT(s.entity_id) || "Satu PT") },
    { key: "city", header: "Kota", priority: 4, lebar: 150, render: (s) => <>{s.city || "—"}{s.origin_type === "import" && <Samping testId={`supplier-origin-${s.id}`}>{asal(s)}</Samping>}</> },
    { key: "lead_time_days", header: "Lama kirim", align: "right", priority: 5, render: (s) => (s.lead_time_days ? `${s.lead_time_days} hari` : "—") },
    { key: "status", header: "Status", mobile: "badge", render: (s) => <StatusBadge domain="mitra" status={s.status} testId={`supplier-status-${s.status}`} /> },
  ];

  return (
    <div data-testid="suppliers-view" className="view-container">
      <PageHeader title={<span data-testid="suppliers-title">Pemasok</span>}
        help="Pemasok barang yang dibeli. Dipakai “Semua PT” berarti dipakai bersama; “PT dalam grup” adalah perusahaan sendiri yang datanya diubah di Profil PT." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="supplier-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="supplier-error" />
      <ListToolbar testId="supplier-toolbar" count={`${h.total} pemasok`}
        actions={can(perms, "supplier", "create") && <Button jenis="utama" icon={Plus} testId="create-supplier-button" onClick={() => setForm({ target: null })}>Tambah pemasok</Button>}>
        <SearchInput testId="supplier-search" placeholder="Cari nama, kode, NPWP, atau kota" value={cari} onChange={setCari} />
        <FilterSelect testId="supplier-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={[{ key: "", label: "Semua status" }, { key: "active", label: "Aktif" }, { key: "inactive", label: "Nonaktif" }]} />
      </ListToolbar>
      <ResponsiveTable testId="supplier-list" what="pemasok" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(s) => openSupplierCard?.(s.id)} rowTestId={(s) => `supplier-row-${s.id}`} filtered={Boolean(cari || status)} onReset={() => { setCari(""); setStatus(""); }}
        actionsHeader="" actions={bolehUbah || bolehNonaktif ? (s) => (
          <>
            {bolehUbah && <Button kecil testId={`edit-supplier-${s.id}`} aria-label={`Ubah ${s.name}`} onClick={() => setForm({ target: s })}>{isGroupEntityPartner(s) ? "Ubah kode" : "Ubah"}</Button>}
            {bolehNonaktif && s.status === "active" && !isGroupEntityPartner(s) && (
              <Button kecil jenis="teks" testId={`deactivate-supplier-${s.id}`} aria-label={`Nonaktifkan ${s.name}`} onClick={() => nonaktifkan(s)}>Nonaktifkan</Button>)}
          </>
        ) : undefined}
        empty="Belum ada pemasok. Tambahkan pemasok pertama supaya bisa membuat PO."
        footer={<PaginationBar testId="supplier-pager" label="pemasok" {...propHalaman(h)} exportConfig={{ filename: "pemasok", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />
      <SupplierFormModal open={!!form} target={form?.target || null} selectedEntity={selectedEntity} entities={entities} terms={terms}
        onClose={() => setForm(null)} onSaved={(pesan) => { setForm(null); setNotice(pesan); h.refresh(); }} />
    </div>
  );
}
