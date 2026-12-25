/**
 * AdminView — master data generik (dipakai ulang di beberapa hub lewat prop `only`).
 *
 * Fase 3 · P2 (keputusan pemilik 26 Okt):
 *  · D-01 — tab "Template Dokumen" DICABUT: form terlengkapnya (`DocTemplateForm`) kini di Pengaturan › Dokumen &
 *    Notifikasi › Template Dokumen di atas tabel berlapis global → PT (satu data, satu tempat).
 *  · D-21 — tab "Satuan (UOM)" DICABUT: `md-uoms` merender layar Satuan & Konversi (tabel tunggal "Satuan & faktor",
 *    form "Satuan baru" dipindah ke sana).
 *  · D-05 — "Buat Pelanggan" (Impor/Ekspor & Status) membuka `CustomerFormModal` (form pelanggan LENGKAP yang sama
 *    dengan CRM/POS) — form 8 isian di sini dihapus.
 *  · L-01 — tab internal (pil) → `PageTabs`; testid `admin-tab-<id>-button` dipertahankan (tur).
 *  · Integrasi & catatan audit dipisah ke `IntegrationsAuditView.jsx` (G7-L6).
 */
import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { usePagedList } from "../../hooks/usePagedList";
import { Plus, AlertTriangle } from "lucide-react";
import CategoryManager from "./CategoryManager";
import { useMasterCustomers, MASTER_CUSTOMER_CSV, MASTER_PRODUCT_CSV } from "./useMasterCustomers";
import ErrorNotice from "../../components/ErrorNotice";
import PaginationBar from "../../components/PaginationBar";
import FormModal from "../../components/FormModal";
import PageTabs from "../../components/PageTabs";
import HasilImpor, { KAIDAH_IMPOR, ringkasImpor } from "../../components/HasilImpor";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import ProductMasterForm from "./products/ProductMasterForm";
import CustomerFormModal from "../crm/CustomerFormModal";
import LineFilter from "../../components/LineFilter";   // FASE L — chip penyaring lini
import ProductLifecycleCell from "../rnd/ProductLifecycleCell";
import axios, { API } from "../../services/apiClient";
import { formatCurrency } from "../../utils/formatters";
import { useCreditStatus } from "../sales/mobile/MobileCustomerBar";   // M19 — status kredit pelanggan
import { supplierCodesLabel } from "../../utils/productSearch";   // MD-08
import { useEntityScope } from "../../context/EntityScopeContext";
import { scopeSuffix } from "../../utils/entityLabel";
// INV-ROLE-01 — wewenang layar dibaca dari IZIN pengguna, bukan nama peran.
import { can } from "../../config/roles";

// FASE G-0 — tab "Pengaturan" DIHAPUS (satu-satunya tempat setting = Pusat Pengaturan). FASE E-3 — tab "Entities" &
// "Users" pindah ke "Badan Usaha & Akses". FASE E-4 — tab "Warehouse" pindah ke "Gudang (Master)". Fase 3 · P2 —
// tab "Satuan (UOM)" & "Template Dokumen" pindah ke layar utamanya (lihat kepala berkas).
const ALL_TABS = [
  ["products", "Produk"], ["categories", "Kategori"], ["customers", "Pelanggan"],
];   // G7-L6 — integrasi & catatan audit pindah ke IntegrationsAuditView (alamat `admin`)
const TAB_SINGULAR = { products: "Produk", customers: "Pelanggan" };
const tabLabel = Object.fromEntries(ALL_TABS);
const statusLabel = (row) => ((row.status || (row.active === false ? "inactive" : "active")) === "inactive" ? "Nonaktif" : "Aktif");
const isInactive = (row) => statusLabel(row) === "Nonaktif";

/** M19 — plafon & pemakaian kredit pelanggan di laci rincian Master Data (dari mesin gerbang kredit yang sama). */
function CustomerCreditFact({ row }) {
  const credit = useCreditStatus(row.credit ? "" : row.id, 0);
  const g = credit?.gate || {};
  const c = row.credit || credit?.credit || {};
  if (!row.credit && !credit) return <span className="text-kn-text-2">memuat…</span>;
  const limit = Number(g.limit?.credit_limit ?? c.credit_limit ?? 0);
  const used = Number(g.exposure?.total ?? c.ar_outstanding ?? 0);
  return (
    <span data-testid="customer-credit-fact">
      {limit > 0 ? formatCurrency(limit) : "Tanpa batas"}
      <span className="text-kn-text-2"> · terpakai {formatCurrency(used)}</span>
    </span>
  );
}

export default function AdminView({
  data,
  onAdminPatch,
  onAdminDelete,
  onImportMaster,
  onExportMaster,
  onShowDetail,
  onReload,   // FASE F — muat ulang data master setelah produk dirilis ke produksi
  currentUser,
  only,   // opsional: array tab id (mis. ["products"]) untuk embed master data di domain hub
  onCreateFamily,   // KODE — buka formulir Induk Artikel (produk baru lahir dari induk; dipasang Katalog)
}) {
  const [tab, setTab] = useState(Array.isArray(only) && only.length ? only[0] : "products");
  // FASE E-3 (user story 7) — di mode "Semua Entitas" pembuatan data DIMATIKAN (pelanggan ber-badan-usaha).
  const { canWrite, writeBlockHint, selectedEntity: scopeEntityId, entities: scopeEntities } = useEntityScope();
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [categories, setCategories] = useState([]);
  const [salesOwners, setSalesOwners] = useState([]);   // PS-20 — daftar sales utk produk eksklusif
  const [salesUsers, setSalesUsers] = useState([]);     // D-05 — sales penanggung jawab pelanggan (sumber sama dgn CRM)
  const loadCategories = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/product-categories`);
      setCategories(Array.isArray(res.data) ? res.data : []);
    } catch (_) { /* non-blocking: form produk fallback ke daftar baku */ }
  }, []);
  useEffect(() => { loadCategories(); }, [loadCategories]);
  const loadSalesOwners = useCallback(async () => {
    // AUDIT PERAN (2026-08-15) — `GET /products/sales-owners` digerbang `product.update` (hanya admin); peran lain
    // tidak memanggilnya (dulu 403 tertelan di setiap pembukaan layar). Pemilih pemilik produk eksklusif pun hanya
    // dirender bagi yang boleh menyunting.
    if (!can(currentUser?.permissions || {}, "product", "update")) {
      setSalesOwners([]);
      return;
    }
    try {
      const res = await axios.get(`${API}/products/sales-owners`);
      setSalesOwners(Array.isArray(res.data) ? res.data : []);
    } catch (_) { /* non-blocking: hanya admin (product:update) yang berhak */ }
  }, [currentUser]);
  useEffect(() => { loadSalesOwners(); }, [loadSalesOwners]);
  useEffect(() => {
    if (tab !== "customers" || !showCreateForm) return undefined;
    let live = true;
    const params = scopeEntityId && scopeEntityId !== "all" ? { entity_id: scopeEntityId } : {};
    axios.get(`${API}/sales-users`, { params })
      .then((r) => { if (live) setSalesUsers(Array.isArray(r.data) ? r.data : []); })
      .catch(() => {});
    return () => { live = false; };
  }, [tab, showCreateForm, scopeEntityId]);
  // Opsi kategori form produk = Master Kategori yang aktif (SSOT-20: dulu tujuh nama tetap muncul bila masternya gagal dimuat).
  const categoryOptions = categories.filter((c) => c.status === "active").map((c) => ({ value: c.name, label: c.name }));
  // Fase A (PS-01/02/03/09) — field domain tekstil wajib ada di state form.
  const emptyProduct = { sku: "", name: "", category: "", variant: "Regular", color: "", color_code: "", color_name: "", color_hex: "", stage: "finished", fabric_type: "woven", line_code: "", yarn_count: "", yarn_count_system: "", motif: "", grade: "A", supplier: "", base_unit: "meter", price: 0, gramasi: 0, lebar: 0, image: "", description: "", uom_conversions: [], exclusivity: "umum", owner_sales_ids: [] };
  const [product, setProduct] = useState(emptyProduct);
  const [savingProduct, setSavingProduct] = useState(false);
  const [editingProductId, setEditingProductId] = useState(null);
  const fotoAwal = useRef("");
  const [productError, setProductError] = useState("");
  const [showImportExport, setShowImportExport] = useState(false);
  // FASE L — penyaring lini pada Master Produk (records sudah dipagar server lewat `line_scope`).
  const [lineFilter, setLineFilter] = useState("");
  const [importFile, setImportFile] = useState(null);
  const [importPreview, setImportPreview] = useState(null);
  const [importLoading, setImportLoading] = useState("");

  // Sub-fase 1.13 — helper form produk (uom_conversions + create/edit)
  const resetProductForm = () => { setProduct(emptyProduct); setEditingProductId(null); setProductError(""); };
  const updateConv = (idx, key, val) => setProduct({
    ...product,
    uom_conversions: (product.uom_conversions || []).map((c, i) => i === idx ? { ...c, [key]: val } : c),
  });
  const addConv = () => setProduct({ ...product, uom_conversions: [...(product.uom_conversions || []), { from_unit: "", to_unit: product.base_unit || "meter", factor: 0 }] });
  const removeConv = (idx) => setProduct({ ...product, uom_conversions: (product.uom_conversions || []).filter((_, i) => i !== idx) });
  // Sub-fase 1.13 — validasi konversi: unit wajib diisi, factor > 0, from != to.
  const validateConversions = () => {
    const rows = product.uom_conversions || [];
    for (let i = 0; i < rows.length; i++) {
      const from = String(rows[i].from_unit || "").trim();
      const to = String(rows[i].to_unit || "").trim();
      const factor = Number(rows[i].factor);
      if (!from || !to) return `Konversi #${i + 1}: unit "Dari" dan "Ke" wajib diisi.`;
      if (from.toLowerCase() === to.toLowerCase()) return `Konversi #${i + 1}: unit "Dari" dan "Ke" tidak boleh sama.`;
      if (!(factor > 0)) return `Konversi #${i + 1}: faktor harus lebih besar dari 0.`;
    }
    return "";
  };
  const saveProduct = async () => {
    const err = validateConversions();
    if (err) { setProductError(err); return; }
    setProductError(""); setSavingProduct(true);
    // Fase A — form TIDAK direset bila server menolak supaya isian pengguna tidak hilang & pesan validasi terbaca.
    // KODE (22 Des) — tab ini hanya MENGUBAH produk; produk baru lahir dari Induk Artikel (kode dibuat otomatis).
    const { image, ...isi } = product;   // G1-H — foto dari galeri tidak dikirim balik: server menolak isian yang tidak disimpannya
    const res = await onAdminPatch("products", editingProductId, image === fotoAwal.current ? isi : product);
    setSavingProduct(false);
    if (res && res.ok === false) { setProductError(res.error || "Gagal menyimpan produk."); return; }
    resetProductForm();
    setShowCreateForm(false);   // sukses → modal ditutup (bukan berpindah diam-diam ke mode Buat)
  };
  const loadProductForEdit = (row) => {
    setProduct({
      sku: row.sku || "", name: row.name || "", category: row.category || "", variant: row.variant || "",
      color: row.color || "", color_code: row.color_code || "", color_name: row.color_name || "", color_hex: row.color_hex || "",
      stage: row.stage || "finished", fabric_type: row.fabric_type || "",
      line_code: row.line_code || "",          // FASE L — lini kerja MD
      yarn_count: row.yarn_count || "", yarn_count_system: row.yarn_count_system || "",
      motif: row.motif || "", grade: row.grade || "", supplier: row.supplier || "",
      base_unit: row.base_unit || "meter", price: Number(row.price || 0),
      gramasi: Number(row.gramasi || 0), lebar: Number(row.lebar || 0), image: row.image || "", description: row.description || "", uom_conversions: row.uom_conversions || [],
      exclusivity: row.exclusivity || "umum", owner_sales_ids: row.owner_sales_ids || [],
    });
    fotoAwal.current = row.image || "";
    setEditingProductId(row.id);
    setShowCreateForm(true);  // F3 — buka form saat Edit (sebelumnya tetap tertutup)
  };

  // G5-17 — laci rincian Master Data: isi yang berarti per jenis + kalimat aksi yang sesuai baris.
  const masterDetail = (row) => {
    const facts = tab === "customers" ? [
      { label: "PIC toko", value: row.pic_name || "—" }, { label: "HP/WhatsApp", value: row.phone || "—" },
      { label: "Kota", value: row.city || "—" },
      // M19 (pemilik 16 Nov) — dulu "—" walau pelanggan punya tim sales (data dasbor mentah); jatuh ke PIC tim sales.
      { label: "Sales penanggung jawab", value: row.assigned_sales_name || row.sales_pic
        || (row.sales_team || []).find((m) => m.role === "pic")?.name || (row.sales_team || [])[0]?.name || "—" },
      // CR-T1 — plafon yang BERLAKU (profil kredit PT pelanggan), bukan `customers.credit_limit` (usang).
      // M19 — data dasbor tidak membawa kredit: diambil dari status kredit pelanggan (plafon · terpakai · sisa).
      { label: "Plafon kredit", value: <CustomerCreditFact row={row} /> },
    ] : [];
    return { title: row.name || row.legal_name || row.code || row.email,
      body: `${TAB_SINGULAR[tab] || "Data"} — ${isInactive(row) ? "Aktifkan" : "Nonaktifkan"} ada di baris daftar.`,
      facts: [...facts, { label: "Status", value: statusLabel(row) }] };
  };
  const tabs = Array.isArray(only) && only.length ? ALL_TABS.filter(([id]) => only.includes(id)) : ALL_TABS;
  // Embedded (1 tab): sembunyikan header + bilah tab internal — konteks sudah dari HubTabs + PageMeta.
  const embedded = Array.isArray(only) && only.length === 1;
  const currentResource = tab;
  // FASE E-3 — daftar record per tab; tab tanpa daftar mengembalikan [] (dulu jatuh ke daftar pengguna).
  // PLG-T11 — tab Pelanggan memuat daftarnya sendiri (umpan dasbor tanpa nonaktif/digabung → tak bisa diaktifkan lagi).
  const [recordQuery, setRecordQuery] = useState("");
  const custList = useMasterCustomers({ enabled: tab === "customers", entityId: scopeEntityId,
    refreshKey: data.customers, search: recordQuery });
  // Selama memuat (ganti PT / halaman) baris lama tidak ditampilkan; galat tampil sebagai galat, bukan daftar dasbor.
  const custRows = custList.loading ? [] : custList.items;
  const [productQuery, setProductQuery] = useState("");   // MD-08 — cari kode KN / kode pabrik
  // G5-D — tab Produk berhalaman di server (dulu semua barang dari dasbor); cari & lini juga di server. Barang nonaktif dan
  // SKU tergantikan tetap tampil supaya bisa diperiksa atau diaktifkan lagi.
  const prodParams = useMemo(() => ({ per: "barang", tergantikan: true, line: lineFilter,
    ...(scopeEntityId && scopeEntityId !== "all" ? { entity_id: scopeEntityId } : {}) }), [lineFilter, scopeEntityId]);
  const prodList = usePagedList("/products/katalog", { pageSize: 20, params: prodParams, search: productQuery, enabled: tab === "products" });
  const { refresh: muatProduk } = prodList;
  const segarProduk = useRef(data);
  useEffect(() => {   // data master dimuat ulang (ubah / nonaktifkan / impor) → halaman yang sama dimuat ulang
    if (segarProduk.current === data) return;
    segarProduk.current = data;
    if (tab === "products") muatProduk({ quiet: true });
  }, [data, tab, muatProduk]);
  const daftar = { products: prodList, customers: custList }[tab] || null;   // daftar berhalaman tab ini
  const visibleRecords = tab === "products" ? prodList.items : tab === "customers" ? custRows : [];

  const jalankanImpor = async (coba) => {   // hasilnya tetap di panel ini, juga sesudah disimpan (baris yang ditolak terbaca)
    if (!importFile) return;
    setImportLoading(coba ? "periksa" : "simpan");
    setImportPreview(await onImportMaster(currentResource, importFile, coba) || null);
    setImportLoading("");
  };
  return (
    <div data-testid="admin-view">
      {!embedded && (
      <section className="section-card mb-3">
        <div className="section-head">
          {/* Audit UI 099 — judul mengikuti tab yang benar-benar tampil. */}
          <div className="flex items-center gap-3 min-w-0">
            <span className="kicker">{Array.isArray(only) && only.length ? "Pengaturan Sistem" : "Admin Master Data"}</span>
            <h2>{tabs.map(([, label]) => label).join(" · ")}</h2>
          </div>
        </div>
        <div className="px-3 pb-2">
          <DesktopOnlyNotice testId="settings-desktop-notice" what="Pengaturan" />
          <PageTabs testId="admin-tabs" tabTestId={(id) => `admin-tab-${id}-button`} value={tab} onChange={(t) => { setTab(t); setImportFile(null); setImportPreview(null); }}
            ariaLabel="Tab master data" tabs={tabs.map(([id, label]) => ({ key: id, label }))} />
        </div>
      </section>
      )}
      {tab === "categories" && <CategoryManager onChanged={loadCategories} />}
      {tab !== "categories" && (
      <section className="flex flex-col gap-3">
        {/* FASE P4 — form master data = POP-UP; tombolnya di ATAS daftar. KODE — Produk: tanpa "Buat Produk". */}
        {tab === "products" && <p data-testid="admin-products-create-note" className="self-start text-fs-12 text-kn-text-2">
          Produk baru dibuat dari Induk Artikel — kode produk dibuat otomatis dari induknya.{" "}
          {onCreateFamily && can(currentUser?.permissions, "product", "create") && <button type="button"
            data-testid="admin-products-create-family" className="link-button" onClick={onCreateFamily}>Buat induk artikel</button>}</p>}
        {tab !== "products" && (
          <button data-testid="toggle-admin-create-form-button" className="primary-button self-start"
            disabled={tab === "customers" && !canWrite} title={tab === "customers" && !canWrite ? writeBlockHint : undefined}
            onClick={() => setShowCreateForm(true)}>
            <Plus size={14} /> Buat {TAB_SINGULAR[tab] || "Data"}
          </button>
        )}
        {tab === "customers" && !canWrite && <p data-testid="admin-customer-scope-note" className="text-[10.5px] text-[#8C4A00]">{writeBlockHint}</p>}
        {/* D-05 — satu form pelanggan (CRM) dengan isian lengkap; pelanggan lahir di PT header. */}
        {tab === "customers" && (
          <CustomerFormModal open={showCreateForm} editTarget={null} currentUser={currentUser} salesUsers={salesUsers}
            selectedEntity={scopeEntityId} onClose={() => setShowCreateForm(false)}
            onSaved={async () => { setShowCreateForm(false); await onReload?.(); }} />
        )}
        <FormModal
          open={showCreateForm && tab !== "customers"}
          onClose={() => setShowCreateForm(false)}
          title={editingProductId ? "Ubah Produk" : `Buat ${TAB_SINGULAR[tab] || "Data Master"}`}
          subtitle={tab === "products" ? "Data induk produk. Harga di sini = harga dasar untuk pesanan BARU; pesanan yang sudah dibuat tidak berubah." : ""}
          icon={Plus}
          size="md"
          testId="admin-create-form"
          onSubmit={null}
        >
          {tab === "products" && (
            <ProductMasterForm
              product={product}
              setProduct={setProduct}
              editingProductId={editingProductId}
              productError={productError}
              saving={savingProduct}
              categoryOptions={categoryOptions}
              salesOwners={salesOwners}
              onSave={saveProduct}
              onCancel={resetProductForm}
              addConv={addConv}
              updateConv={updateConv}
              removeConv={removeConv}
              lihatAturan={can(currentUser?.permissions, "settings", "view")}
            />
          )}
        </FormModal>
        <div className="section-card">
          <div className="section-head flex items-center justify-between gap-2">
            <h2>{`Daftar ${tabLabel[tab] || "Data"}`}</h2>
            <button type="button" data-testid="admin-toggle-import-export" className="secondary-button text-[11px]"
              onClick={() => setShowImportExport((v) => !v)}>
              {showImportExport ? "Tutup Impor / Ekspor" : "Impor / Ekspor CSV"}
            </button>
          </div>
          <div className="section-body">
          {showImportExport && <div data-testid="admin-import-export-panel" className="mb-3 grid gap-2 rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
            <p className="text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">Impor / Ekspor massal — {tabLabel[tab] || currentResource}</p>
            <p className="text-[10.5px] text-[#6B6B73]">Unggah CSV/XLSX untuk membuat atau memperbarui banyak baris sekaligus. Gunakan <b>Pratinjau</b> dulu untuk melihat dampaknya tanpa menyimpan.</p>
            <p data-testid="admin-import-kaidah" className="text-fs-12 text-kn-text-2">{KAIDAH_IMPOR} Nilai bawaan hanya dipakai untuk data baru.</p>
            {currentResource === "customers" && (
              <p data-testid="admin-import-customer-columns" className="text-[10.5px] text-[#6B6B73]">
                Kolom pelanggan: <b>name</b> = Nama toko / brand (wajib), <b>sales_email</b> atau <b>sales_name</b> (sales penanggung jawab — wajib untuk pelanggan baru),
                code (opsional, unik — kosong = nomor otomatis CUST-xxxx), pic_name, phone, email, city, address, segment (Retail/Wholesale/Distributor/VIP/Umum), npwp.
                Hasil Ekspor CSV memakai format yang sama.
              </p>
            )}
            {currentResource === "products" && (
              /* KODE (22 Des, Task 1) — impor produk: baris baru tanpa sku → kode dibuat otomatis lewat induk artikel. */
              <div data-testid="admin-import-product-columns" className="grid gap-1 text-[10.5px] text-[#6B6B73]">
                <p><b>Produk baru</b> — biarkan kolom <b>sku</b> kosong: kode produk dibuat otomatis (mis. <span className="font-mono">KF-WV26000001-L-ABC-001-A</span>). Isi kolom
                  {" "}<b>pt</b> = kode produk PT (mis. KF), <b>category</b> = nama kategori di Master Kategori, <b>asal</b> = lokal atau impor (boleh L / I),
                  {" "}<b>pemasok</b> = kode singkat pemasok (mis. ABC) atau kode SUP-…, ditambah name, color, grade, price seperti biasa.</p>
                <p><b>induk</b> (opsional) — baris dengan isi induk yang sama menjadi satu artikel: tiap warna jadi varian, grade selain A menambah varian grade.
                  Isi kode artikel yang sudah ada (mis. <span className="font-mono">KF-WV26000001-L-ABC</span>) untuk menambah varian ke induk itu — warnanya harus sudah ada di induk.</p>
                <p><b>Memperbarui produk</b> — isi <b>sku</b> dengan kode produk sekarang atau kode lamanya; kodenya tidak berubah. Cukup isi kolom yang mau diganti. Status dan foto dari galeri tidak bisa diganti lewat impor. SKU yang tidak dikenal ditolak (tidak membuat produk baru).</p>
              </div>
            )}
            <input key={currentResource} data-testid="admin-import-file-input" className="field" type="file" accept=".csv,.xlsx" onChange={(e) => { setImportFile(e.target.files?.[0] || null); setImportPreview(null); }} />
            <div className="flex flex-wrap gap-1.5">
              <button data-testid="admin-dry-run-button" className="secondary-button" disabled={!!importLoading || !importFile} onClick={() => jalankanImpor(true)}>{importLoading === "periksa" ? "Memeriksa…" : "Pratinjau"}</button>
              <button data-testid="admin-import-button" className="secondary-button" disabled={!!importLoading || !importFile} onClick={() => jalankanImpor(false)}>{importLoading === "simpan" ? "Menyimpan…" : "Impor"}</button>
              <button data-testid="admin-export-csv-button" className="secondary-button" onClick={() => onExportMaster(currentResource, "csv")}>Ekspor CSV</button>
              {tab === "products" && (
                <button data-testid="admin-export-yarn-button" className="secondary-button" title="Katalog benang + kode versi supplier — untuk dibagikan ke pabrik"
                  onClick={() => onExportMaster("yarn", "csv")}>Ekspor Katalog Benang</button>
              )}
            </div>
            {importPreview && (
              <div data-testid="import-preview-result" className="rounded-md border border-[#EFF0F2] bg-white p-2 text-[11.5px]">
                <p className="mb-1 font-bold">{importPreview.dry_run ? "Pratinjau" : "Hasil impor"} {importPreview.total} baris: <span data-testid="import-preview-ringkas">{ringkasImpor(importPreview)}</span></p>
                <HasilImpor data={importPreview} testId="import-ubah" />
                {(importPreview.errors || []).length > 0 && (
                  <div className="mt-1 max-h-24 overflow-auto">
                    <p className="text-red-700 font-bold inline-flex items-center gap-1"><AlertTriangle size={12} /> {importPreview.errors.length} baris ditolak:</p>
                    {(importPreview.errors || []).map((e, i) => <p key={i} className="text-red-600 text-[10.5px]">{e}</p>)}
                  </div>
                )}
                {importPreview.dry_run && <button data-testid="confirm-import-button" className="mt-1 primary-button text-[11px]" disabled={!!importLoading} onClick={() => jalankanImpor(false)}>{importLoading === "simpan" ? "Menyimpan…" : "Simpan impor ini"}</button>}
              </div>
            )}
          </div>}
          <div className="grid gap-2">
            {tab === "products" && (
              <>
                <input data-testid="admin-products-search" className="field mb-1" value={productQuery}
                  onChange={(e) => setProductQuery(e.target.value)}
                  placeholder="Cari SKU / nama produk atau kode / nama versi supplier…" />
                <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="admin-products"
                            allowed={currentUser?.allowed_line_codes} className="mb-1"
                            testId="admin-products-line-filter" />
              </>
            )}
            {tab !== "products" && (
              <input data-testid="admin-records-search" className="field mb-1" value={recordQuery}
                onChange={(e) => setRecordQuery(e.target.value)} placeholder={`Cari ${(tabLabel[tab] || tab).toLowerCase()}…`} />
            )}
            {tab === "customers" && <ErrorNotice message={custList.error} onRetry={custList.refresh} testId="admin-customers-error" />}
            {tab === "products" && <ErrorNotice message={prodList.error} onRetry={prodList.refresh} testId="admin-products-error" />}
            {tab === "products" && prodList.loading && !prodList.items.length && <p data-testid="admin-products-loading" className="px-3 py-6 text-center text-[12px] text-[#6B6B73]">Memuat produk…</p>}
            {tab === "customers" && custList.loading && <p data-testid="admin-customers-loading" className="px-3 py-6 text-center text-[12px] text-[#6B6B73]">Memuat pelanggan…</p>}
            {visibleRecords.length === 0 && !(daftar && (daftar.loading || daftar.error)) && (
              <div data-testid={`admin-records-empty-${tab}`} className="px-3 py-8 text-center text-[12px] text-[#6B6B73]">Belum ada {(tabLabel[tab] || tab).toLowerCase()} {scopeSuffix(scopeEntities, scopeEntityId)}.</div>
            )}
            {visibleRecords.map((row) => (
              <div data-testid={`admin-record-${tab}-${row.id}`} key={row.id} role="button" tabIndex={0} className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] interactive-card flex flex-col gap-2 p-2.5 md:flex-row md:items-center md:justify-between" onClick={() => onShowDetail(tab === "products"
                ? {
                    title: row.name,
                    body: `${row.sku || "SKU —"}${row.category ? ` · ${row.category}` : ""}${row.variant ? ` · ${row.variant}` : ""}${row.description ? ` — ${row.description}` : ""}`,
                    facts: [
                      { label: "Harga Jual", value: Number(row.price) > 0 ? `${formatCurrency(row.price)} / ${row.base_unit || "unit"}` : "Belum diisi" },
                      { label: "HPP (dari pembelian)", value: Number(row.hpp) > 0 ? `${formatCurrency(row.hpp)} / ${row.base_unit || "unit"}` : "Belum ada penerimaan PO" },
                      { label: "Lini · Grade", value: `${row.line_code ? `Lini ${row.line_code}` : "Lini belum diisi"} · Grade ${row.grade || "—"}` },
                      { label: "Spesifikasi", value: row.stage === "yarn"
                        ? [row.yarn_count ? `${row.yarn_count}${row.yarn_count_system ? ` ${row.yarn_count_system}` : ""}` : null, row.yarn_material, row.yarn_ply ? `${row.yarn_ply} ply` : null, row.yarn_twist ? `puntiran ${row.yarn_twist}` : null, row.yarn_dye_status].filter(Boolean).join(" · ") || "benang —"
                        : [row.fabric_type, Number(row.gramasi) > 0 ? `${row.gramasi} gsm` : null, Number(row.lebar) > 0 ? `lebar ${row.lebar}` : null].filter(Boolean).join(" · ") || "—" },
                      { label: "Status", value: `${statusLabel(row)} · tahap ${row.stage || "finished"}` },
                    ],
                  }
                : masterDetail(row))}>
                <div className="min-w-0">
                  <p data-testid={`admin-record-title-${row.id}`} className="text-[12.5px] font-semibold truncate">{row.name || row.legal_name || row.code || row.email}</p>
                  <p data-testid={`admin-record-meta-${row.id}`} className="text-[11px] text-[#3C3C43] truncate">
                    {row.sku || row.code || row.role || row.short_name || row.city} • <span className={isInactive(row) ? "text-[#8E8E93]" : "text-[#1A7A3A]"}>{statusLabel(row)}</span>{tab === "products" ? supplierCodesLabel(row) : ""}
                  </p>
                  {tab === "products" && (
                    <div data-testid={`admin-product-domain-${row.id}`} className="mt-1 flex flex-wrap items-center gap-1">
                      <ProductLifecycleCell product={row}
                        canManage={row.spec_id ? can(currentUser?.permissions, "rnd", "decide") : can(currentUser?.permissions, "product", "update")}
                        onPatch={(id, patch) => onAdminPatch("products", id, patch)}
                        onDone={onReload} />
                      <span className="status-pill pill-muted">{row.stage || "finished"}</span>
                      <span className="status-pill pill-muted">{row.fabric_type || "fabric_type?"}</span>
                      {/* FASE L — lini kerja MD; warnanya dibedakan dari `fabric_type`. */}
                      <span data-testid={`admin-product-line-${row.id}`} className="status-pill"
                        style={row.line_code ? { background: "#EFF4FF", color: "#0058CC" } : { background: "#F5F5F7", color: "#8E8E93" }}>
                        {row.line_code ? `Lini ${row.line_code}` : "Lini belum diisi"}
                      </span>
                      <span className="status-pill pill-success">Grade {row.grade || "—"}</span>
                      {Number(row.gramasi) > 0 && <span className="status-pill pill-muted tabular-nums">{row.gramasi} gsm</span>}
                      {row.needs_review && (
                        <span data-testid={`admin-product-needs-review-${row.id}`} className="status-pill pill-warning">
                          <AlertTriangle size={10} /> {Number(row.price) === 0 ? "Harga belum ada" : "Perlu dilengkapi"}
                        </span>
                      )}
                      {row.exclusivity === "sales_tertentu" && (
                        <span data-testid={`admin-product-exclusive-${row.id}`} className="status-pill" style={{ background: "#EDE6FB", color: "#6D4AC0" }}>
                          Eksklusif · {(row.owner_sales_ids || []).length} sales
                        </span>
                      )}
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {tab === "products" && <button data-testid={`admin-edit-products-${row.id}-button`} className="secondary-button" onClick={(e) => { e.stopPropagation(); loadProductForEdit(row); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Ubah</button>}
                  {tab !== "products" && isInactive(row) && <button data-testid={`admin-update-${tab}-${row.id}-button`} className="secondary-button" onClick={(e) => { e.stopPropagation(); onAdminPatch(tab, row.id, { status: "active" }); }}>Aktifkan</button>}
                  {!isInactive(row) && <button data-testid={`admin-delete-${tab}-${row.id}-button`} className="secondary-button !border-[#F1CFCB] !text-[#C0392B] hover:!border-[#E3A9A3] hover:!bg-[#FDF3F2]" onClick={(e) => { e.stopPropagation(); onAdminDelete(tab, row.id); }}>Nonaktifkan</button>}
                </div>
              </div>
            ))}
            {tab === "products" && !prodList.error && (
              <PaginationBar testId="admin-products-pager" label="produk" page={prodList.page} pageSize={prodList.pageSize}
                total={prodList.total} hasMore={prodList.hasMore} loading={prodList.loading}
                onPrev={prodList.prev} onNext={prodList.next} onPageSize={prodList.setPageSize}
                exportSpec={{ tabel: true }} exportConfig={{ columns: MASTER_PRODUCT_CSV, rows: prodList.items, fetchAll: prodList.fetchAll, filename: "produk" }} />
            )}
            {tab === "customers" && !custList.error && (
              <PaginationBar testId="admin-customers-pager" label="pelanggan" page={custList.page} pageSize={custList.pageSize}
                total={custList.total} hasMore={custList.hasMore} loading={custList.loading}
                onPrev={custList.prev} onNext={custList.next} onPageSize={custList.setPageSize}
                exportSpec={{ tabel: true }} exportConfig={{ columns: MASTER_CUSTOMER_CSV, rows: custList.items, fetchAll: custList.fetchAll, filename: "pelanggan" }} />
            )}
          </div>
          </div>
        </div>
      </section>
      )}
    </div>
  );
}
