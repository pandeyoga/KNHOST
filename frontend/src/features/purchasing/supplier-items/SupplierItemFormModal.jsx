/**
 * SupplierItemFormModal (FASE E) — tambah/ubah satu barang pemasok: kode dan nama versi pemasok, barang kita, isi satuannya (E-03).
 */
import { useCallback, useMemo, useState } from "react";
import { PackageSearch } from "lucide-react";
import Button from "../../../components/Button";
import { apiErrorText } from "../../../utils/apiError";
import { Angka, Isian } from "../daftarBagian";
import KNSelect from "../../../components/KNSelect";
import SupplierLabelPatternEditor, { DEFAULT_LABEL_PATTERN } from "../SupplierLabelPatternEditor";
import { createSupplierItem, patchSupplierItem } from "./supplierItemsApi";
import FormModal from "../../../components/FormModal";

import useDomainEnums from "../../../hooks/useDomainEnums";
import ProductSelect from "../../../components/ProductSelect";
import { useBarangDikenal } from "../../../hooks/useKatalog";
import useSimpanUsang from "../../../hooks/useSimpanUsang";
import { useSaatBuka } from "../../../hooks/useSaatBuka";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { formatCurrency, isMasked } from "../../../utils/formatters";
import { BELUM_BERUBAH } from "../../../utils/simpanUsang";

const isiDari = (b) => ({
  supplier_id: b.supplier_id || "", product_id: b.product_id || "", supplier_sku: b.supplier_sku || "",
  supplier_item_name: b.supplier_item_name || "", supplier_color: b.supplier_color || "",
  supplier_color_code: b.supplier_color_code || "", internal_color_code: b.internal_color_code || "",
  supplier_uom: b.supplier_uom || "", conv_factor: teksBaku(b.conv_factor ?? "1"), last_price: teksBaku(b.last_price ?? ""),
  moq: teksBaku(b.moq ?? ""), lead_time_days: String(b.lead_time_days ?? ""), expected_grade: b.expected_grade || "",
  barcode: b.barcode || "", notes: b.notes || "", status: b.status || "active", label_pattern: b.label_pattern || null,
});
/** Badan kiriman dari isian formulir; pola label kosong ({}) = ikut pola pemasoknya. */
const badan = (f) => ({
  supplier_id: f.supplier_id, product_id: f.product_id, supplier_sku: f.supplier_sku.trim(),
  supplier_item_name: f.supplier_item_name.trim(), supplier_color: f.supplier_color.trim(),
  supplier_color_code: f.supplier_color_code.trim(), internal_color_code: f.internal_color_code.trim(),
  supplier_uom: f.supplier_uom.trim(), conv_factor: parseDecimal(f.conv_factor),
  moq: parseDecimal(f.moq) || 0, lead_time_days: parseInt(f.lead_time_days, 10) || 0, expected_grade: f.expected_grade,
  barcode: f.barcode.trim(), notes: f.notes, status: f.status, label_pattern: f.label_pattern || {},
});

export default function SupplierItemFormModal({
  editing, suppliers, selectedEntity, onClose, onSaved,
}) {
  const { options: enumOptions } = useDomainEnums();   // GRN Fase 0.4 — grade dari SSOT
  const isEdit = Boolean(editing?.id);
  const [form, setForm] = useState({
    supplier_id: "", product_id: "", supplier_sku: "", supplier_item_name: "", supplier_color: "", supplier_color_code: "", internal_color_code: "",
    supplier_uom: "", conv_factor: "1", last_price: "", moq: "", lead_time_days: "",
    expected_grade: "", barcode: "", notes: "", status: "active",
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ownPattern, setOwnPattern] = useState(false);
  const [labelPattern, setLabelPattern] = useState(DEFAULT_LABEL_PATTERN);

  const pasang = useCallback((p) => {   // pola label punya tempatnya sendiri di layar ini
    const { label_pattern: pola, ...isi } = p;
    setForm((f) => ({ ...f, ...isi }));
    if (!("label_pattern" in p)) return;
    setOwnPattern(Boolean(pola));
    setLabelPattern(pola || DEFAULT_LABEL_PATTERN);
  }, []);
  const usang = useSimpanUsang(isEdit ? editing : null, { isiDari, badan, terapkan: pasang });   // P1-C
  useSaatBuka(editing?.id, () => pasang(isiDari(editing)));

  const set = (k, v) => setForm((p) => ({ ...p, [k]: v }));
  const [barang, ingatBarang] = useBarangDikenal([form.product_id]);   // G5-D — barang dicari di server
  const product = barang.find((p) => p.id === form.product_id) || null;
  const baseUnit = product?.base_unit || "";
  const convPreview = useMemo(() => {
    const f = parseDecimal(form.conv_factor);
    if (!f || !baseUnit) return "";
    const uom = form.supplier_uom || baseUnit;
    return `1 ${uom} = ${f} ${baseUnit}`;
  }, [form.conv_factor, form.supplier_uom, baseUnit]);

  async function save() {
    if (!form.supplier_id) { setErr("Pilih pemasoknya dulu."); return; }
    if (!form.product_id) { setErr("Pilih barang kita dulu."); return; }
    if (!form.supplier_sku.trim()) { setErr("Isi kode barang dari pemasok."); return; }
    if (!(parseDecimal(form.conv_factor) > 0)) { setErr("Isi satuan harus lebih dari 0."); return; }
    const kini = { ...form, label_pattern: ownPattern ? labelPattern : null };
    const { isi, dilihat, ada } = usang.susun(kini);
    if (isEdit && !ada) { setErr(BELUM_BERUBAH); return; }
    setBusy(true); setErr(""); usang.lupakan();
    try {
      const saved = isEdit ? await patchSupplierItem(editing.id, { ...isi, dilihat }) : await createSupplierItem({
        ...badan(kini), entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
        label_pattern: ownPattern ? labelPattern : undefined,   // FASE SL — tanpa pola khusus = ikut pola pemasoknya
      });
      onSaved?.(saved);
    } catch (e) {
      if (!usang.tangkap(e)) setErr(apiErrorText(e, "Barang pemasok belum tersimpan."));
      setBusy(false);
    }
  }

  // Tanpa `onSubmit`: pembuat pola label di dalamnya punya tombol sendiri.
  return (
    <FormModal open onClose={onClose} size="lg" icon={PackageSearch} testId="supplier-item-form-modal" busy={busy} error={err} usang={usang}
      title={isEdit ? "Ubah barang pemasok" : "Tambah barang pemasok"}
      footer={(
        <div className="kn-modal-actions">
          <Button disabled={busy} onClick={onClose}>Batal</Button>
          <Button jenis="utama" testId="supplier-item-save" onClick={save} sibuk={busy}>Simpan</Button>
        </div>
      )}>
      <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2">
        <Isian label="Pemasok *"><KNSelect data-testid="supplier-item-supplier" className="field" value={form.supplier_id} onValueChange={(v) => set("supplier_id", v)}
          placeholder="Pilih pemasok" disabled={isEdit} options={suppliers.map((s) => ({ value: s.id, label: s.name }))} /></Isian>
        <Isian label="Barang kita *"><ProductSelect triggerTestId="supplier-item-product" value={form.product_id} label="Pilih barang" params={{ aktif: true }}
          valueName={product ? `${product.name}, ${product.sku}` : ""} onSelect={(p) => { ingatBarang(p); set("product_id", p.id); }} /></Isian>
        <Isian label="Kode dari pemasok *"><input data-testid="supplier-item-sku" className="field" value={form.supplier_sku} onChange={(e) => set("supplier_sku", e.target.value)} placeholder="Contoh: TX-COT-30S" /></Isian>
        <Isian label="Nama dari pemasok"><input data-testid="supplier-item-name" className="field" value={form.supplier_item_name} onChange={(e) => set("supplier_item_name", e.target.value)} placeholder="Contoh: Cotton Combed 30s" /></Isian>
        <Isian label="Warna dari pemasok"><input data-testid="supplier-item-color" className="field" value={form.supplier_color || ""} onChange={(e) => set("supplier_color", e.target.value)} placeholder="Contoh: Navy Dark" /></Isian>
        <Isian label="Kode warna dari pemasok"><input data-testid="supplier-item-color-code" className="field" value={form.supplier_color_code || ""} onChange={(e) => set("supplier_color_code", e.target.value)} placeholder="Contoh: WRN-77" /></Isian>
        <Isian label="Kode warna kita"><input data-testid="supplier-item-internal-color" className="field" value={form.internal_color_code || ""} onChange={(e) => set("internal_color_code", e.target.value)} placeholder="Kosong berarti warna barangnya" /></Isian>
        <Isian label="Satuan pemasok"><input data-testid="supplier-item-uom" className="field" value={form.supplier_uom} onChange={(e) => set("supplier_uom", e.target.value)} placeholder={baseUnit || "Contoh: cone, roll, bale"} /></Isian>
        <div>
          <Isian label={`Isi satu satuan pemasok${baseUnit ? `, ${baseUnit}` : ""} *`}><Angka penuh step="0.0001" label="Isi satuan" testId="supplier-item-conv" value={form.conv_factor} onChange={(v) => set("conv_factor", v)} /></Isian>
          {convPreview && <p className="mt-1 text-fs-12 tabular-nums text-kn-text-2" data-testid="supplier-item-conv-preview">{convPreview}</p>}
        </div>
        {/* PP-07 (A20) — harga terakhir datang dari PO yang sah, tidak diketik di sini. Harga baru dicatat di kontrak atau daftar harga pemasoknya. */}
        <Isian label="Harga terakhir per satuan pemasok"><p data-testid="supplier-item-price" className="py-2 text-fs-14">
          {Number(form.last_price) > 0 || isMasked(form.last_price) ? <>{formatCurrency(form.last_price)}{editing?.last_price_po && <span className="ml-1.5 text-fs-12 text-kn-text-2">dari {editing.last_price_po}</span>}</> : "Terisi sendiri dari PO pertamanya"}</p></Isian>
        <Isian label="Pesanan paling sedikit"><Angka penuh label="Pesanan paling sedikit" testId="supplier-item-moq" value={form.moq} onChange={(v) => set("moq", v)} /></Isian>
        <Isian label="Lama kirim, hari"><Angka penuh label="Lama kirim" testId="supplier-item-lead" value={form.lead_time_days} onChange={(v) => set("lead_time_days", v)} /></Isian>
        <Isian label="Grade yang dijanjikan"><KNSelect data-testid="supplier-item-grade" className="field" value={form.expected_grade} onValueChange={(v) => set("expected_grade", v)}
          placeholder="Tidak ditentukan" options={enumOptions("grade", [{ value: "", label: "Tidak ditentukan" }])} /></Isian>
        <Isian label="Barcode"><input data-testid="supplier-item-barcode" className="field" value={form.barcode} onChange={(e) => set("barcode", e.target.value)} /></Isian>
        <Isian label="Status"><KNSelect data-testid="supplier-item-status" className="field" value={form.status} onValueChange={(v) => set("status", v)}
          options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} /></Isian>
        <Isian label="Catatan" className="sm:col-span-2"><textarea data-testid="supplier-item-notes" className="field" rows="2" value={form.notes} onChange={(e) => set("notes", e.target.value)} /></Isian>
        <div className="grid gap-2 sm:col-span-2">
          <label className="flex min-h-touch items-center gap-2 text-fs-14">
            <input type="checkbox" className="h-4 w-4 shrink-0 accent-kn-action" data-testid="supplier-item-own-pattern" checked={ownPattern} onChange={(e) => setOwnPattern(e.target.checked)} />
            Label barang ini berbeda dari label lain pemasoknya
          </label>
          {ownPattern && <div data-testid="supplier-item-label-pattern"><SupplierLabelPatternEditor value={labelPattern} onChange={setLabelPattern} /></div>}
        </div>
      </div>
    </FormModal>
  );
}
