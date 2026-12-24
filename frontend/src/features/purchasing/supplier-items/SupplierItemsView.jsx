/**
 * SupplierItemsView (FASE E · E-01/E-02/E-03) — Barang Pemasok: kode & nama barang menurut pemasok ↔ barang kita, isi satuannya,
 * dan harga terakhir. Kotak cari sekaligus menjawab "kode pemasok ini barang kita yang mana" (dulu kotak terpisah).
 */
import { useEffect, useState } from "react";
import { Plus, Upload } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import { askConfirm } from "../../../services/confirmService";
import apiErrorText from "../../../utils/apiError";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import OkNotice from "../../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { DaftarNilai, Samping, cakupan, useDaftarBerstatus } from "../daftarBagian";
import SupplierItemFormModal from "./SupplierItemFormModal";
import SupplierItemImportModal from "./SupplierItemImportModal";
import { deleteSupplierItem } from "./supplierItemsApi";

const larik = (d) => (Array.isArray(d) ? d : d?.items || []);
/** Alasan barang ini perlu diperiksa: catatan impor dan/atau isi satuan yang janggal (dihitung server). */
const alasanPeriksa = (r) => [...(r.review_status === "needs_review" ? r.review_reasons || ["Belum diperiksa sesudah impor."] : []), r.konversi_catatan].filter(Boolean);

export default function SupplierItemsView({ currentUser, selectedEntity }) {
  const [suppliers, setSuppliers] = useState([]);
  const [products, setProducts] = useState([]);
  const [cari, setCari] = useState("");
  const [pemasok, setPemasok] = useState("");
  const [status, setStatus] = useState("");
  const [rinci, setRinci] = useState(null);
  const [form, setForm] = useState(null);     // null = tertutup · {barang}
  const [impor, setImpor] = useState(false);
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const h = useDaftarBerstatus("/supplier-items", { params: { ...cakupan(selectedEntity), ...(pemasok ? { supplier_id: pemasok } : {}) }, status, search: cari });

  // Sisir gerbang peran (2026-10-20): impor = supplier_item.import, buat = .create, ubah/tinjau = .update, hapus = .delete.
  const boleh = (aksi) => can(currentUser?.permissions, "supplier_item", aksi);

  useEffect(() => {
    axios.get(`${API}/suppliers`).then((r) => setSuppliers(larik(r.data))).catch(() => {});
    axios.get(`${API}/products`).then((r) => setProducts(larik(r.data))).catch(() => {});
  }, []);

  async function tandaiBenar(r) {
    try { await axios.post(`${API}/supplier-items/${r.id}/resolve-review`, { note: "Ditinjau dari layar Barang Pemasok" }); setNotice(`${r.supplier_sku} ditandai benar.`); setRinci(null); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Tanda periksa tidak bisa disimpan.")); }
  }
  async function hapus(r) {
    if (!(await askConfirm({ title: `Hapus ${r.supplier_sku}?`, message: `Kode ${r.supplier_sku} dari ${r.supplier_name || "pemasok ini"} tidak dikenali lagi saat membuat PO dan menerima barang.`,
      confirmLabel: "Hapus", danger: true }))) return;
    try { await deleteSupplierItem(r.id); setNotice(`${r.supplier_sku} dihapus.`); setRinci(null); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Barang pemasok tidak bisa dihapus.")); }
  }

  const isi = (r) => `1 ${r.supplier_uom} = ${formatQty(r.conv_factor)} ${r.base_unit}`;
  const kolom = [
    { key: "supplier_sku", header: "Kode di pemasok", mobile: "title", lebar: 170, render: (r) => <span className="font-semibold">{r.supplier_sku}</span> },
    { key: "supplier_item_name", header: "Nama di pemasok", priority: 3, lebar: 190 },
    { key: "supplier_name", header: "Pemasok", mobile: "subtitle", lebar: 190 },
    { key: "product_name", header: "Barang kita", priority: 1, lebar: 240, render: (r) => r.product_name || r.sku },
    { key: "isi", header: "Isi satuan", priority: 2, render: (r) => <>{isi(r)}{alasanPeriksa(r).length > 0 && <Samping perlu testId={`supplier-item-review-${r.id}`}>periksa</Samping>}</> },
    { key: "last_price", header: "Harga terakhir", align: "right", mobile: "amount", render: (r) => (Number(r.last_price) > 0 ? <>{formatCurrency(r.last_price)}<Samping>/ {r.supplier_uom}</Samping></> : "—") },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge domain="mitra" status={r.status === "active" ? "active" : "inactive"} /> },
  ];
  const CSV = [
    { key: "supplier_sku", header: "Kode di Pemasok" }, { key: "supplier_item_name", header: "Nama di Pemasok" }, { key: "supplier_name", header: "Pemasok" }, { key: "sku", header: "SKU" },
    { key: "product_name", header: "Barang Kita" }, { key: "supplier_uom", header: "Satuan Pemasok" }, { header: "Isi", type: "num", get: (r) => r.conv_factor }, { key: "base_unit", header: "Satuan Kita" },
    { header: "Harga Terakhir", type: "int", get: (r) => r.last_price || 0 }, { header: "Pesanan Paling Sedikit", type: "num", get: (r) => r.moq || 0 },
    { header: "Lama Kirim (hari)", type: "int", get: (r) => r.lead_time_days || 0 }, { header: "Perlu Diperiksa", get: (r) => alasanPeriksa(r).join(" ") }, { header: "Status", get: (r) => (r.status === "active" ? "Aktif" : "Nonaktif") },
  ];
  const semua = h.jumlah("active,inactive");
  const periksa = rinci ? alasanPeriksa(rinci) : [];

  return (
    <div data-testid="supplier-items-view" className="view-container">
      <PageHeader title="Barang Pemasok" help="Kode dan nama yang dipakai pemasok untuk barang kita, beserta isi satuannya. Dipakai saat membuat PO dan menerima barang." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="supplier-items-toast" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="supplier-items-error" />
      <ListToolbar testId="supplier-items-toolbar" count={`${h.total} barang`}
        actions={<>
          {boleh("import") && <Button icon={Upload} testId="supplier-items-import" onClick={() => setImpor(true)}>Impor</Button>}
          {boleh("create") && <Button jenis="utama" icon={Plus} testId="supplier-items-create" onClick={() => setForm({ barang: null })}>Tambah barang</Button>}
        </>}>
        <SearchInput testId="supplier-items-search" placeholder="Cari kode pemasok, nama, SKU, atau warna" value={cari} onChange={setCari} />
        <FilterSelect testId="supplier-items-supplier-filter" ariaLabel="Pemasok" value={pemasok} onChange={(v) => setPemasok(v || "")}
          options={[{ key: "", label: "Semua pemasok" }, ...suppliers.map((s) => ({ key: s.id, label: s.name }))]} />
        <FilterSelect testId="supplier-items-status" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={[{ key: "", label: "Semua status", count: semua }, { key: "perlu", label: "Perlu diperiksa", count: h.jumlah("perlu") },
            { key: "active", label: "Aktif", count: h.jumlah("active") }, { key: "inactive", label: "Nonaktif", count: h.jumlah("inactive") }]} />
      </ListToolbar>
      <ResponsiveTable testId="supplier-items-list" what="barang pemasok" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={setRinci} activeKey={rinci?.id} rowTestId={(r) => `supplier-item-row-${r.id}`} filtered={Boolean(cari || pemasok || status)}
        onReset={() => { setCari(""); setPemasok(""); setStatus(""); }}
        empty="Belum ada barang pemasok. Tambah satu per satu atau impor dari berkas supaya PO memakai kode pemasok."
        footer={<PaginationBar testId="supplier-items-pager" label="barang" {...propHalaman(h)} exportConfig={{ filename: "barang-pemasok", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      {rinci && (
        <DetailPopup open testId="supplier-item-detail" onClose={() => setRinci(null)} title={rinci.supplier_item_name || rinci.supplier_sku}
          subtitle={[rinci.supplier_item_name && rinci.supplier_sku, rinci.supplier_name].filter(Boolean).join(", ")}
          badges={<StatusBadge domain="mitra" status={rinci.status === "active" ? "active" : "inactive"} />}
          footer={<div className="kn-modal-actions">
            {boleh("delete") && <Button jenis="teks" testId={`supplier-item-delete-${rinci.id}`} onClick={() => hapus(rinci)}>Hapus</Button>}
            {boleh("update") && rinci.review_status === "needs_review" && <Button testId={`supplier-item-resolve-${rinci.id}`} onClick={() => tandaiBenar(rinci)}>Tandai sudah benar</Button>}
            {boleh("update") && <Button jenis="utama" testId={`supplier-item-edit-${rinci.id}`} onClick={() => setForm({ barang: rinci })}>Ubah</Button>}
          </div>}>
          {periksa.length > 0 && <div className="notice-bar warning mb-3" data-testid="supplier-item-periksa"><span>Perlu diperiksa: {periksa.join(" ")}</span></div>}
          <DaftarNilai isi={[
            ["Barang kita", rinci.product_name], ["SKU", rinci.sku], ["Isi satuan", isi(rinci)], ["Harga terakhir", Number(rinci.last_price) > 0 ? `${formatCurrency(rinci.last_price)} / ${rinci.supplier_uom}` : "—"],
            ["Pesanan paling sedikit", Number(rinci.moq) > 0 ? `${formatQty(rinci.moq)} ${rinci.supplier_uom}` : "—"], ["Lama kirim", Number(rinci.lead_time_days) > 0 ? `${rinci.lead_time_days} hari` : "—"],
            ["Grade", rinci.expected_grade], ["Barcode", rinci.barcode],
            (rinci.supplier_color_code || rinci.supplier_color || rinci.internal_color_code) && ["Warna", `${rinci.supplier_color_code || rinci.supplier_color || "—"} di pemasok, ${rinci.internal_color_code || "belum diisi"} di kita`, `supplier-item-color-map-${rinci.id}`],
            rinci.label_pattern && ["Pola label", rinci.label_pattern.format, `supplier-item-label-pattern-${rinci.id}`], rinci.notes && ["Catatan", rinci.notes],
          ]} />
        </DetailPopup>
      )}
      {form && <SupplierItemFormModal editing={form.barang} suppliers={suppliers} products={products} selectedEntity={selectedEntity} onClose={() => setForm(null)}
        onSaved={(s) => { setForm(null); setRinci(null); setNotice(`${s.supplier_sku} disimpan.`); h.refresh(); }} />}
      {impor && <SupplierItemImportModal suppliers={suppliers} selectedEntity={selectedEntity} onClose={() => setImpor(false)}
        onDone={(res) => { setNotice(`Impor selesai: ${res.created || 0} barang baru, ${res.updated || 0} diperbarui.`); h.refresh(); }} />}
    </div>
  );
}
