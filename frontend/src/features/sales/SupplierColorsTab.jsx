/** SupplierColorsTab — sub-tab "Warna Supplier": semua versi warna supplier (dilabeli supplier), terpisah dari warna internal. */
import { useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { formatDate } from "../../utils/formatters";
import axios, { API } from "../../services/apiClient";
import { openRnd } from "../rnd/rndDeepLink";
import { lifecycleMeta, pemasokDisamarkan } from "../rnd/rndMeta";

export default function SupplierColorsTab({ onOpenLinks }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [supplier, setSupplier] = useState("");
  const [linked, setLinked] = useState("");

  const load = () => {
    setLoading(true);
    axios.get(`${API}/color-library/supplier-variants`).then((r) => { setRows(Array.isArray(r.data) ? r.data : []); setError(""); })
      .catch((e) => setError(e.response?.data?.detail || "Gagal memuat warna supplier.")).finally(() => setLoading(false));
  };
  useEffect(load, []);

  const suppliers = useMemo(() => {
    const m = new Map(); rows.forEach((r) => { if (!pemasokDisamarkan(r.supplier_id)) m.set(r.supplier_id, r.supplier_name); }); return [...m.entries()];
  }, [rows]);
  const filtered = useMemo(() => rows.filter((r) => (!supplier || r.supplier_id === supplier)
    && (!linked || (linked === "yes" ? r.products.length > 0 : r.products.length === 0))), [rows, supplier, linked]);
  const daftar = useDaftarLokal(filtered, (r) => [r.supplier_color_name, r.supplier_color_code, r.supplier_name, r.color_code, r.color_name, ...r.products.map((p) => p.sku)],
    { pageSize: 25, reset: `${supplier}|${linked}` });

  return (
    <div data-testid="supplier-colors-tab">
      <ListToolbar testId="supplier-color-bilah" count={loading ? null : <span data-testid="supplier-color-count">{daftar.shown.length} warna{suppliers.length > 0 ? ` dari ${suppliers.length} pemasok` : ""}</span>}>
        <SearchInput testId="supplier-color-search" value={daftar.q} onChange={daftar.setQ} placeholder="Cari warna, pemasok, atau SKU" />
        {suppliers.length > 0 && <FilterSelect testId="supplier-color-supplier-filter" ariaLabel="Pemasok" value={supplier} onChange={setSupplier}
          options={[{ key: "", label: "Semua pemasok" }, ...suppliers.map(([id, name]) => ({ key: id, label: name }))]} />}
        <FilterSelect testId="supplier-color-linked-filter" ariaLabel="Keterkaitan produk" value={linked} onChange={setLinked}
          options={[{ key: "", label: "Semua keterkaitan" }, { key: "yes", label: "Sudah jadi produk" }, { key: "no", label: "Belum jadi produk" }]} />
      </ListToolbar>
      <ResponsiveTable testId="supplier-color-table" what="warna pemasok" rows={daftar.pageRows} rowKey={(r) => `${r.color_id}-${r.supplier_id}`} rowTestId={(r) => `supplier-color-row-${r.color_id}-${r.supplier_id}`}
        loading={loading} error={error} onRetry={load} filtered={Boolean(daftar.q.trim() || supplier || linked)} onReset={() => { daftar.setQ(""); setSupplier(""); setLinked(""); }}
        empty="Belum ada warna pemasok. Warna tercatat saat labdip disetujui." columns={KOLOM}
        actions={(r) => <Button kecil testId={`supplier-color-links-${r.color_id}-${r.supplier_id}`} onClick={() => onOpenLinks(r.color_id, r.supplier_id)}>Keterkaitan</Button>}
        footer={daftar.shown.length > daftar.pager.pageSize ? (
          <PaginationBar {...daftar.pager} label="warna" testId="supplier-color-pager" exportConfig={{ filename: "warna-pemasok", rows: daftar.pageRows, fetchAll: async () => daftar.shown, columns: EKSPOR }} />
        ) : null} />
    </div>
  );
}

const KOLOM = [
  { key: "warna", header: "Warna pemasok", render: (r) => <>{r.supplier_color_name || "—"}<span className="block text-fs-12 font-normal text-kn-text-2">{r.supplier_color_code || "tanpa kode"}</span></> },
  { key: "supplier_name", header: "Pemasok", mobile: "subtitle" },
  { key: "internal", header: "Warna internal", render: (r) => (
    <span className="inline-flex items-center gap-2"><span className="h-5 w-5 shrink-0 rounded border border-kn-divider" style={{ background: r.hex }} aria-hidden="true" />{r.color_code} {r.color_name}</span>
  ) },
  { key: "produk", header: "Produk", mobileWrap: true, render: (r) => (r.products.length === 0
    ? <span className="text-kn-text-2">belum jadi produk{r.color_products_count ? `, warna ini punya ${r.color_products_count} produk lain` : ""}</span>
    : r.products.map((p) => <span key={p.id} className="block">{p.sku} <span className="text-fs-12 text-kn-text-2">{lifecycleMeta(p.lifecycle).label}</span></span>)) },
  { key: "sample", header: "Asal sample", render: (r) => (
    <button type="button" className="link-button" data-testid={`supplier-color-sample-${r.color_id}-${r.supplier_id}`}
      onClick={() => openRnd({ view: "rnd-samples", sampleId: r.sample_id, sampleNumber: r.sample_number })}>{r.sample_number || "—"}</button>
  ) },
  { key: "at", header: "Disetujui", render: (r) => formatDate(r.at) || "—" },
];
const EKSPOR = [
  { key: "supplier_name", header: "Pemasok" }, { key: "supplier_color_name", header: "Warna pemasok" }, { key: "supplier_color_code", header: "Kode pemasok" },
  { key: "color_code", header: "Kode internal" }, { key: "color_name", header: "Warna internal" }, { key: "produk", header: "Produk", get: (r) => r.products.map((p) => p.sku).join(", ") },
  { key: "sample_number", header: "Asal sample" }, { key: "at", header: "Disetujui", type: "date" },
];
