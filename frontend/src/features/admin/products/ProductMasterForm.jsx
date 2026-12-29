/**
 * ProductMasterForm (Fase A · PS-01/02/03/09/15) — form master produk tekstil.
 *
 * Dipisah dari `AdminView.jsx` (batas ukuran file) dan ditingkatkan agar patuh:
 *   R1  — stage/fabric_type/grade WAJIB dropdown dari registry (`useDomainEnums`)
 *   D-02 — fabric_type wajib sejak stage `yarn`
 *   D-22 — GSM + lebar wajib ≥ grey (woven); `yarn_count` wajib di stage yarn;
 *          untuk knit field terukur hanya disarankan (peringatan, tidak memblokir)
 *   PS-15 — semua input angka menerima koma-desimal via <DecimalInput>
 *
 * Props: product, setProduct, editingProductId, productError, saving,
 *        categoryOptions, onSave, onCancel, addConv, updateConv, removeConv
 */
import { AlertTriangle, CheckCircle2, Info, Plus, Save, XCircle } from "lucide-react";
import DecimalInput from "../../../components/DecimalInput";
import KNSelect from "../../../components/KNSelect";
import PantoneFinder from "../../../components/PantoneFinder";
import useDomainEnums from "../../../hooks/useDomainEnums";
import useUomConversions from "../../../hooks/useUomConversions";    // FASE U
import { uomSelectOptions } from "../../../utils/uomCatalog";        // FASE U
import useCatalogMasters from "../../../hooks/useCatalogMasters";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import { useEntityScope } from "../../../context/EntityScopeContext";
import HargaPokok from "../../catalog/HargaPokok";   // G1-H
import GantiHargaBarang from "../../sales/GantiHargaBarang";
import ScopedRulesSection from "../../settings/config/ScopedRulesSection";   // KF-T5
import Button, { IconButton } from "../../../components/Button";

const TEXT_FIELDS = [
  ["sku", "SKU / kode produk", "mis. BTK-MEGA-001"], ["name", "Nama produk", "mis. Batik Mega Mendung Premium"],
  ["variant", "Varian", "mis. Premium"],
];
// Motif & pemasok dipilih dari master (Master Desain/motif terpakai; Master Supplier) — bukan ketik bebas.
const MASTER_SELECT_FIELDS = [["motif", "Motif", "motifOptions"], ["supplier", "Pabrik / pemasok", "supplierOptions"]];
export default function ProductMasterForm({
  product, setProduct, editingProductId, productError, saving = false,
  categoryOptions = [], salesOwners = [], onSave, onCancel, addConv, updateConv, removeConv, lihatAturan = false, permissions, onHarga,
}) {
  const { loading, error: enumError, options, labelOf, fieldRules, fieldLabels } = useDomainEnums();
  const { selectedEntity } = useEntityScope();   // KF-T5 — "aturan PT" pada aturan khusus barang = PT yang dipilih
  // FASE U — SATUAN DASAR produk dari MASTER SATUAN (`uoms`). Ini pemilih satuan yang
  // paling penting di seluruh aplikasi: `products.base_unit` adalah satuan kendali yang
  // dipakai stok, PO, SO, dan konversi. Sebelum ini daftarnya diketik 7 nilai di berkas
  // ini, sehingga pemilik yang menambah `PANEL` di master TIDAK bisa membuat satu pun
  // produk ber-satuan panel — masternya ada, gunanya tidak.
  useUomConversions();
  const baseUnitOptions = uomSelectOptions({
    dimensions: ["length", "weight", "count"],
    extra: [product.base_unit].filter(Boolean),
  });
  const set = (patch) => setProduct({ ...product, ...patch });
  const masters = useCatalogMasters({ current: { motif: product.motif, supplier: product.supplier } });

  const isExclusive = (product.exclusivity || "umum") === "sales_tertentu";
  const ownerIds = product.owner_sales_ids || [];
  const toggleOwner = (id) => {
    const next = ownerIds.includes(id) ? ownerIds.filter((x) => x !== id) : [...ownerIds, id];
    set({ owner_sales_ids: next });
  };

  const stage = product.stage || "finished";
  const fabric = product.fabric_type || "";
  const rules = fieldRules(stage, fabric);
  const isYarn = stage === "yarn";
  const gsm = parseDecimal(product.gramasi);
  const lebar = parseDecimal(product.lebar);
  const kgPerMeter = (gsm || 0) * (lebar || 0) / 1000;

  const valueOf = (f) => (f === "gramasi" ? gsm : f === "lebar" ? lebar : product[f]);
  const missing = rules.required.filter((f) => {
    const v = valueOf(f);
    return typeof v === "number" ? !(v > 0) : !String(v || "").trim();
  });
  const advisory = rules.recommended.filter((f) => {
    const v = valueOf(f);
    return typeof v === "number" ? !(v > 0) : !String(v || "").trim();
  });
  const req = (f) => rules.required.includes(f);
  const lbl = (f) => fieldLabels[f] || f;

  return (
    <div className="grid gap-2" data-testid="admin-product-form">
      <div className="grid gap-2 sm:grid-cols-2" data-testid="admin-product-identity">
        {TEXT_FIELDS.map(([key, ph, hint]) => (
          <label key={key} className={`grid gap-1 text-fs-12 font-semibold text-kn-neutral ${key === "name" ? "sm:col-span-2" : ""}`}>
            <span>{ph}{["sku", "name"].includes(key) ? " *" : ""}</span>
            <input data-testid={`admin-product-${key}-input`} className="field" type="text"
              placeholder={hint} value={product[key] ?? ""}
              onChange={(e) => set({ [key]: e.target.value })} />
          </label>
        ))}
        <label className="grid gap-1 text-fs-12 font-semibold text-kn-neutral"><span>Kategori</span>
          <KNSelect data-testid="admin-product-category-input" className="field"
            value={product.category ?? ""} placeholder="Pilih kategori"
            onValueChange={(v) => set({ category: v })} options={categoryOptions} /></label>
        {MASTER_SELECT_FIELDS.map(([key, ph, src]) => (
          <label key={key} className="grid gap-1 text-fs-12 font-semibold text-kn-neutral"><span>{ph}</span>
            <KNSelect data-testid={`admin-product-${key}-input`} className="field" searchable
              value={product[key] ?? ""} placeholder={`Pilih ${ph.toLowerCase()}`}
              onValueChange={(v) => set({ [key]: v })} options={masters[src]} /></label>
        ))}
        <label className="grid gap-1 text-fs-12 font-semibold text-kn-neutral"><span>Satuan dasar *</span>
          <KNSelect data-testid="admin-product-base_unit-input" className="field"
            value={product.base_unit ?? "meter"} placeholder="Satuan Dasar"
            onValueChange={(v) => set({ base_unit: v })} options={baseUnitOptions} />
          <span className="text-fs-12 font-normal text-kn-text-2">Satuan kendali stok, PO, SO & POS untuk produk ini.</span></label>
        {/* PP-08 (A13) — harga barang yang sudah ada hanya diganti di Harga per PT (satu PT atau semua PT) */}
        <div className="grid gap-1 text-fs-12 font-semibold text-kn-neutral"><span>Harga jual per {product.base_unit || "satuan"}</span>
          <p className="flex min-h-9 flex-wrap items-center gap-2 text-fs-14 font-normal" data-testid="admin-product-price-tetap">{Number(product.price) > 0 ? formatCurrency(product.price) : "Belum diisi"}
            {editingProductId && <GantiHargaBarang productId={editingProductId} permissions={permissions} testId="admin-product-ganti-harga" onSaved={onHarga} />}</p></div>
      </div>
      {editingProductId && <HargaPokok productId={editingProductId} nilai={product.hpp_perkiraan} onChange={(v) => set({ hpp_perkiraan: v })} />}

      {/* ── Panel domain tekstil (Fase A) ─────────────────────────────────── */}
      <div data-testid="admin-product-domain-panel"
        className="grid gap-2 rounded-md border border-kn-divider bg-kn-action-soft p-2.5">
        <p className="text-fs-12 font-bold text-kn-action">
          Spesifikasi Tekstil (wajib)
        </p>
        {enumError && (
          <p data-testid="admin-product-enum-error"
            className="text-fs-12 font-semibold text-kn-danger-text">{enumError}</p>
        )}
        {loading ? (
          <p data-testid="admin-product-domain-loading" className="text-fs-12 text-kn-text-2">
            Memuat registry enum domain…
          </p>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Tahap Bahan (stage) *
                </label>
                <KNSelect data-testid="admin-product-stage-input" className="field"
                  value={stage} onValueChange={(v) => set({ stage: v })}
                  options={options("stage")} />
              </div>
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Jenis Kain (fabric_type) {req("fabric_type") ? "*" : ""}
                </label>
                <KNSelect data-testid="admin-product-fabric_type-input" className="field"
                  value={fabric} placeholder="Pilih woven / knit"
                  onValueChange={(v) => set({ fabric_type: v })} options={options("fabric_type")} />
              </div>
            </div>
            {/* FASE L — LINI PRODUK: pembagian kerja MD (siapa yang mengerjakan &
                papan mana). Sengaja berdampingan dengan Jenis Kain supaya bedanya
                terlihat: jenis kain = FISIKA (menentukan rumus & satuan kendali),
                lini = PEMBAGIAN KERJA. Nilainya dari master (bisa ditambah pemilik),
                dan server menolak kombinasi yang bertentangan (INV-LINE-02). */}
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Lini Produk (pembagian kerja)
                </label>
                <KNSelect data-testid="admin-product-line_code-input" className="field"
                  value={product.line_code ?? ""} placeholder="Belum bergolong lini"
                  onValueChange={(v) => set({ line_code: v })}
                  options={options("product_line", [{ value: "", label: "— belum bergolong —" }])} />
                <p className="mt-1 text-fs-12 text-kn-text-2">
                  Menentukan siapa yang boleh mengerjakannya & chip penyaring di 12 layar.
                  Bukan pengganti Jenis Kain. Tambah lini baru di Pengaturan → Master →
                  Lini Produk.
                </p>
              </div>
            </div>
            {!isYarn && (
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Grade *
                </label>
                <KNSelect data-testid="admin-product-grade-input" className="field"
                  value={product.grade ?? ""} placeholder="Pilih grade"
                  onValueChange={(v) => set({ grade: v })} options={options("grade")} />
              </div>
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Gramasi (gsm) {req("gramasi") ? "*" : ""}
                </label>
                <DecimalInput data-testid="admin-product-gramasi-input" placeholder="mis. 180,5"
                  suffix="gsm" min={0} value={product.gramasi ?? ""}
                  invalid={missing.includes("gramasi")}
                  onChange={(v) => set({ gramasi: v })} />
              </div>
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Lebar (meter) {req("lebar") ? "*" : ""}
                </label>
                <DecimalInput data-testid="admin-product-lebar-input" placeholder="mis. 1,15"
                  suffix="m" min={0} value={product.lebar ?? ""}
                  invalid={missing.includes("lebar")}
                  onChange={(v) => set({ lebar: v })} />
              </div>
            </div>
            )}
            {isYarn && (
              <div className="rounded-md border border-kn-divider bg-kn-action-soft p-2.5 space-y-2" data-testid="admin-product-yarn-fields">
                <p className="text-fs-12 font-bold text-kn-action">Isian khas benang (MD-02) — bukan gramasi/lebar</p>
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Grade *</label>
                    <KNSelect data-testid="admin-product-grade-input" className="field"
                      value={product.grade ?? ""} placeholder="Pilih grade"
                      onValueChange={(v) => set({ grade: v })} options={options("grade")} />
                  </div>
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                      Nomor Benang {req("yarn_count") ? "*" : ""}
                    </label>
                    <input data-testid="admin-product-yarn_count-input" className="field"
                      placeholder="mis. 30s / 150D" value={product.yarn_count ?? ""}
                      onChange={(e) => set({ yarn_count: e.target.value })} />
                  </div>
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Sistem Nomor</label>
                    <KNSelect data-testid="admin-product-yarn_count_system-input" className="field"
                      value={product.yarn_count_system ?? ""} placeholder="Ne / Nm / Denier / Tex"
                      onValueChange={(v) => set({ yarn_count_system: v })}
                      options={options("yarn_count_system")} />
                  </div>
                </div>
                <div className="grid grid-cols-4 gap-2">
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Bahan benang</label>
                    <KNSelect data-testid="admin-product-yarn_material-input" className="field"
                      value={product.yarn_material ?? ""} placeholder="katun / poliester…"
                      onValueChange={(v) => set({ yarn_material: v })} options={options("yarn_material")} />
                  </div>
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Ply</label>
                    <input data-testid="admin-product-yarn_ply-input" className="field" placeholder="1 / 2"
                      value={product.yarn_ply ?? ""} onChange={(e) => set({ yarn_ply: e.target.value })} />
                  </div>
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Puntiran</label>
                    <KNSelect data-testid="admin-product-yarn_twist-input" className="field"
                      value={product.yarn_twist ?? ""} placeholder="S / Z"
                      onValueChange={(v) => set({ yarn_twist: v })} options={options("yarn_twist")} />
                  </div>
                  <div>
                    <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Status celup</label>
                    <KNSelect data-testid="admin-product-yarn_dye_status-input" className="field"
                      value={product.yarn_dye_status ?? ""} placeholder="mentah / celup"
                      onValueChange={(v) => set({ yarn_dye_status: v })} options={options("yarn_dye_status")} />
                  </div>
                </div>
              </div>
            )}
            <div>
              <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                Warna
              </label>
              <PantoneFinder triggerTestId="admin-product-color-input"
                value={product.color_code} valueName={product.color_name || product.color}
                valueHex={product.color_hex}
                onSelect={(c) => set({ color_code: c.code, color_name: c.name, color_hex: c.hex, color: c.name })}
                label="Pilih warna dari pustaka…" />
            </div>

            {missing.length > 0 ? (
              <p data-testid="admin-product-domain-missing"
                className="flex items-start gap-1 text-fs-12 font-semibold text-kn-danger-text">
                <AlertTriangle size={12} className="mt-0.5 shrink-0" />
                Wajib dilengkapi untuk stage “{labelOf("stage", stage)}”: {missing.map(lbl).join(", ")}.
              </p>
            ) : (
              <p data-testid="admin-product-domain-ok"
                className="flex items-center gap-1 text-fs-12 font-semibold text-kn-success-text">
                <CheckCircle2 size={12} /> Kelengkapan domain untuk stage “{labelOf("stage", stage)}” terpenuhi.
              </p>
            )}
            {advisory.length > 0 && (
              <p data-testid="admin-product-domain-advisory"
                className="flex items-start gap-1 text-fs-12 text-kn-warning-text">
                <Info size={12} className="mt-0.5 shrink-0" />
                Disarankan (tidak memblokir{fabric === "knit" ? " — knit dikendalikan kg" : ""}): {advisory.map(lbl).join(", ")}.
              </p>
            )}
          </>
        )}
      </div>

      {/* ── Kepemilikan / Eksklusivitas (PS-20 · "PO sendiri") ──────────────── */}
      <div data-testid="admin-product-exclusivity-panel"
        className="grid gap-2 rounded-md border border-kn-divider bg-kn-action-soft p-2.5">
        <p className="text-fs-12 font-bold text-kn-action">
          Kepemilikan Produk
        </p>
        <div className="flex gap-1.5" role="group" aria-label="Eksklusivitas produk">
          <button type="button" data-testid="admin-product-excl-umum"
            onClick={() => set({ exclusivity: "umum", owner_sales_ids: [] })}
            className={`flex-1 rounded-md border px-2.5 py-1.5 text-fs-12 font-semibold transition ${
              !isExclusive
                ? "border-kn-action bg-kn-action text-white"
                : "border-kn-divider bg-white text-kn-text-2 hover:border-kn-divider"}`}>
            Umum (semua sales)
          </button>
          <button type="button" data-testid="admin-product-excl-exclusive"
            onClick={() => set({ exclusivity: "sales_tertentu" })}
            className={`flex-1 rounded-md border px-2.5 py-1.5 text-fs-12 font-semibold transition ${
              isExclusive
                ? "border-kn-action bg-kn-action text-white"
                : "border-kn-divider bg-white text-kn-text-2 hover:border-kn-divider"}`}>
            Eksklusif (sales tertentu)
          </button>
        </div>
        {isExclusive && (
          <div data-testid="admin-product-owner-picker" className="grid gap-1.5">
            <p className="text-fs-12 text-kn-text-2">
              Pilih sales pemilik. Hanya mereka (dan admin/manajer) yang dapat <b>melihat</b> &
              <b> membuat SO</b> untuk produk ini — sales lain tidak melihat kodenya.
            </p>
            {salesOwners.length === 0 ? (
              <p className="text-fs-12 text-kn-warning-text">
                Daftar sales belum termuat (butuh hak akses admin).
              </p>
            ) : (
              <div className="grid grid-cols-2 gap-1.5">
                {salesOwners.map((s) => {
                  const checked = ownerIds.includes(s.id);
                  return (
                    <label key={s.id} data-testid={`admin-product-owner-${s.id}`}
                      className={`flex cursor-pointer items-center gap-2 rounded-md border px-2 py-1.5 text-fs-12 transition ${
                        checked ? "border-kn-action bg-white" : "border-kn-divider bg-white hover:border-kn-divider"}`}>
                      <input type="checkbox" checked={checked} onChange={() => toggleOwner(s.id)}
                        className="h-3.5 w-3.5 accent-kn-action" />
                      <span className="truncate font-medium text-kn-text">{s.name}</span>
                    </label>
                  );
                })}
              </div>
            )}
            {ownerIds.length === 0 && salesOwners.length > 0 && (
              <p data-testid="admin-product-owner-warning"
                className="flex items-center gap-1 text-fs-12 font-semibold text-kn-danger-text">
                <AlertTriangle size={12} /> Pilih minimal 1 sales pemilik untuk produk eksklusif.
              </p>
            )}
          </div>
        )}
      </div>

      <p className="-mt-0.5 text-fs-12 text-kn-text-2">
        <b>Satuan Dasar</b>: 1 produk = 1 satuan untuk semua roll-nya. Tiap roll beda <b>panjang</b>,
        bukan beda satuan. POS menjual per satuan dasar (tampil “X roll / Y {product.base_unit || "meter"}”).
      </p>
      {kgPerMeter > 0 ? (
        <p data-testid="admin-product-kgm-info" className="-mt-0.5 text-fs-12 text-kn-success-text">
          Catch-weight aktif: 1 {product.base_unit || "meter"} ≈ {formatDecimal(kgPerMeter, 3, 3)} kg
          <span className="text-kn-text-2"> (kg/m = gramasi × lebar ÷ 1000) · unit “kg” tersedia di penjualan</span>
        </p>
      ) : (
        <p data-testid="admin-product-kgm-info" className="-mt-0.5 text-fs-12 text-kn-text-2">
          Isi Gramasi (gsm) & Lebar (meter) untuk mengaktifkan penjualan per “kg” (catch-weight).
        </p>
      )}

      {/* Gambar & deskripsi */}
      <div data-testid="admin-product-media" className="space-y-2 rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5">
        <p className="text-fs-12 font-semibold text-kn-text-2">Gambar Varian & Deskripsi</p>
        <div className="flex gap-2.5">
          {product.image ? (
            <img data-testid="admin-product-image-preview" src={product.image} alt="preview varian"
              className="h-16 w-16 shrink-0 rounded-md border border-kn-divider object-cover" />
          ) : (
            <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-md border border-dashed border-kn-divider text-fs-12 text-kn-text-2">
              Tanpa gambar
            </div>
          )}
          <input data-testid="admin-product-image-input" className="field flex-1"
            placeholder="URL gambar varian (https://...)" value={product.image ?? ""}
            onChange={(e) => set({ image: e.target.value })} />
        </div>
        <textarea data-testid="admin-product-description-input" className="field min-h-[70px] resize-y"
          placeholder="Deskripsi produk (mis. komposisi, motif, perawatan) — tampil di popup detail POS"
          value={product.description ?? ""} onChange={(e) => set({ description: e.target.value })} />
      </div>

      {/* Konversi UOM */}
      <div data-testid="admin-product-uom-editor" className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5">
        <div className="flex items-center justify-between">
          <p className="text-fs-12 font-semibold text-kn-text-2">Isi roll standar produk ini (konversi khusus)</p>
          <Button icon={Plus} testId="admin-product-add-conv-button" onClick={addConv}>Konversi
          </Button>
        </div>
        {(product.uom_conversions || []).length === 0 && (
          <p className="mt-1 text-fs-12 text-kn-text-2">
            Belum ada konversi khusus. Konversi umum (meter↔yard↔cm) sudah otomatis dari tab Satuan & Konversi;
            kg otomatis bila gramasi & lebar terisi. Isi di sini hanya bila produk ini punya isi roll standar
            (mis. 1 roll = 50 yard) supaya POS/gudang bisa menghitung roll ↔ yard.
          </p>
        )}
        {(product.uom_conversions || []).map((c, i) => (
          <div key={i} className="mt-2 grid grid-cols-[1fr_1fr_1fr_30px] items-center gap-1.5">
            <input data-testid={`admin-product-conv-from-${i}`} className="field" placeholder="Dari (mis. roll)"
              value={c.from_unit} onChange={(e) => updateConv(i, "from_unit", e.target.value)} />
            <input data-testid={`admin-product-conv-to-${i}`} className="field" placeholder="Ke (mis. yard)"
              value={c.to_unit} onChange={(e) => updateConv(i, "to_unit", e.target.value)} />
            <DecimalInput data-testid={`admin-product-conv-factor-${i}`} placeholder="Isi (mis. 50)"
              min={0} value={c.factor} onChange={(v) => updateConv(i, "factor", v)} />
            <IconButton icon={XCircle} label="Hapus konversi" testId={`admin-product-conv-remove-${i}`} onClick={() => removeConv(i)} />
          </div>
        ))}
      </div>

      {/* KF-T5 — aturan sisa & susut potong khusus barang ini; hanya untuk barang yang sudah tersimpan dan
          pemegang izin lihat pengaturan (yang lain tidak memanggil halaman aturannya). */}
      {editingProductId && lihatAturan ? (
        <ScopedRulesSection scopeType="product" scopeId={editingProductId} scopeLabel={product.name || ""}
          entityId={selectedEntity || ""} />
      ) : null}

      {productError && (
        <p data-testid="admin-product-error" className="text-fs-12 font-semibold text-kn-danger-text">{productError}</p>
      )}
      <div className="flex gap-2">
        <Button jenis="utama" icon={Save} testId="admin-create-product-button" disabled={saving} onClick={onSave}>{saving ? "Menyimpan…" : editingProductId ? "Simpan Perubahan" : "Simpan Produk"}
        </Button>
        {editingProductId && (
          <Button testId="admin-cancel-edit-product-button" onClick={onCancel}>
            Batal Ubah
          </Button>
        )}
      </div>
    </div>
  );
}
