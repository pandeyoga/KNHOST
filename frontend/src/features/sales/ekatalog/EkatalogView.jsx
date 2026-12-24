/**
 * EkatalogView (G8-A) — daftar e-katalog: tautan dan PDF untuk pelanggan. Satu layar untuk komputer (hub Pelanggan, view
 * `ekatalog`) dan aplikasi HP sales (Lainnya › E-katalog; tombol di etalase).
 * Klik baris = rincian (isi, jejak dibuka, bagikan, perbarui, cabut). Saring, cari, dan halaman dikerjakan server.
 */
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../../components/Button";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { usePagedList } from "../../../hooks/usePagedList";
import useViewPreset from "../../../hooks/useViewPreset";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate } from "../../../utils/formatters";
import { statusLabel } from "../../../utils/statusVocab";
import EkatalogDetail from "./EkatalogDetail";
import EkatalogForm from "./EkatalogForm";

const STATUS = [
  { key: "", label: "Semua status" }, { key: "aktif", label: "Aktif" },
  { key: "kedaluwarsa", label: "Lewat masa berlaku" }, { key: "dicabut", label: "Dicabut" },
];

const KOLOM = [
  { key: "judul", header: "Judul", mobile: "title" },
  { key: "customer_name", header: "Pelanggan", render: (r) => r.customer_name || "Umum", mobile: "subtitle" },
  { key: "dengan_harga", header: "Harga", render: (r) => (r.dengan_harga ? "Dengan harga" : "Tanpa harga"), priority: 3 },
  { key: "jumlah_artikel", header: "Artikel", align: "right", mobile: "hidden" },
  { key: "dibuka", header: "Dibuka", align: "right", render: (r) => `${r.dibuka?.kali || 0} kali`, priority: 0 },
  { key: "terakhir", header: "Terakhir dibuka", render: (r) => (r.dibuka?.terakhir ? formatDate(r.dibuka.terakhir) : "Belum dibuka"), priority: 1 },
  { key: "berlaku_sampai", header: "Berlaku sampai", render: (r) => formatDate(r.berlaku_sampai), priority: 2 },
  { key: "sales_name", header: "Sales", mobile: "hidden" },
  { key: "status", header: "Status", render: (r) => <StatusBadge domain="ekatalog" status={r.status} />, mobile: "badge" },
];

/** Kolom CSV daftar (`utils/csvExport`). */
const CSV = [
  { key: "judul", header: "Judul" }, { key: "customer_name", header: "Pelanggan" }, { key: "sales_name", header: "Sales" },
  { key: "dengan_harga", header: "Harga", get: (r) => (r.dengan_harga ? "Dengan harga" : "Tanpa harga") },
  { key: "jumlah_artikel", header: "Artikel", type: "int" }, { key: "kali", header: "Dibuka", type: "int", get: (r) => r.dibuka?.kali || 0 },
  { key: "terakhir", header: "Terakhir dibuka", type: "datetime", get: (r) => r.dibuka?.terakhir },
  { key: "created_at", header: "Dibuat", type: "date" }, { key: "berlaku_sampai", header: "Berlaku sampai", type: "date" },
  { key: "status", header: "Status", get: (r) => statusLabel(r.status, "ekatalog") },
];

export default function EkatalogView({ currentUser, selectedEntity, bukaForm = null }) {
  const perms = currentUser?.permissions;
  const bolehBuat = can(perms, "ekatalog", "create");
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [terbuka, setTerbuka] = useState("");
  const [buat, setBuat] = useState(bukaForm);   // null | { customer } — form terbuka, dengan pelanggan tujuan awalnya
  useViewPreset("ekatalog", (p) => { if (p.buat) setBuat({ customer: p.customer || null }); });   // tombol di etalase
  const scoped = selectedEntity && selectedEntity !== "all";
  const params = useMemo(() => ({ ...(scoped ? { entity_id: selectedEntity } : {}), ...(status ? { status } : {}) }),
    [scoped, selectedEntity, status]);
  const h = usePagedList("/ekatalog", { params, search: cari, pageSize: 20 });

  return (
    <>
      <div className="space-y-3" data-testid="ekatalog-view">
        <EntityScopeBanner testId="ekatalog-scope" />
        <ListToolbar testId="ekatalog-bilah" count={`${h.total} katalog`}
          actions={bolehBuat && <Button jenis="utama" icon={Plus} onClick={() => setBuat({ customer: null })} testId="ekatalog-buat">Buat katalog</Button>}>
          <SearchInput value={cari} onChange={setCari} placeholder="Cari judul atau pelanggan" testId="ekatalog-cari" />
          <FilterSelect value={status} onChange={setStatus} ariaLabel="Status katalog" options={STATUS} testId="ekatalog-status" />
        </ListToolbar>
        <ResponsiveTable testId="ekatalog" columns={KOLOM} rows={h.items} rowKey="id" what="katalog"
          loading={h.loading} error={h.error} onRetry={h.refresh} filtered={Boolean(cari || status)}
          onReset={() => { setCari(""); setStatus(""); }} onRowClick={(r) => setTerbuka(r.id)} activeKey={terbuka}
          empty="Belum ada katalog. Pilih kain yang mau ditawarkan, lalu kirim tautannya ke pelanggan."
          footer={<PaginationBar {...propHalaman(h)} label="katalog" testId="ekatalog-halaman"
            exportConfig={{ columns: CSV, rows: h.items, fetchAll: h.fetchAll, filename: "e-katalog" }}
            exportSpec={{ dataset: "ekatalog", label: "e-katalog", search: cari, sort: [{ key: "created_at", dir: "desc" }],
              screenFilter: status ? `ekatalog_status:${status}` : "" }} />} />
      </div>
      {/* Dialog di luar pembungkus berjarak: di dalamnya, lapisan penuh ikut mendapat jarak atas. */}
      {buat && bolehBuat && (
        <EkatalogForm selectedEntity={selectedEntity} customerAwal={buat.customer} onClose={() => setBuat(null)}
          onSaved={(d) => { setBuat(null); h.refresh(); setTerbuka(d.id); notifySuccess("Katalog siap dibagikan."); }} />
      )}
      {terbuka && (
        <EkatalogDetail id={terbuka} currentUser={currentUser} onClose={() => setTerbuka("")} onChanged={() => h.refresh({ quiet: true })} />
      )}
    </>
  );
}
