/**
 * SpecFormModal (FASE F · PS-12/PS-13/PS-14) — buat **dan ubah** spesifikasi produk R&D.
 *
 * Warna WAJIB dari Pustaka Warna (bukan teks bebas). "Butuh desain" TIDAK lagi
 * ditebak layar dengan `if jenis == "proofing"`: sejak FASE S ia dibaca dari baris
 * master jenis sampling (`requires_design`), sama seperti form permintaan sample —
 * jadi jenis printing yang DITAMBAH pemilik ikut menuntut desain tanpa satu baris
 * kode pun berubah.
 *
 * Fase 3 · P6:
 *  · D-24c (keputusan pemilik 26 Okt) — "Ubah spesifikasi" di rincian sample dulu form kecil 6 isian
 *    (`EditSpecModal`). Kini mode UBAH memakai form yang SAMA dengan mode buat (`spec` = dokumen yang diubah):
 *    semua isian target kain, benang, kain dasar, warna, desain, SKU usulan, kategori, satuan, grade & catatan.
 *    Induk & varian yang SUDAH dipilih tampil baca-saja; spesifikasi tanpa induk bisa memilihnya di sini (tanpa induk
 *    barangnya tidak bisa disetujui). `gantiVarian` (T-31) membuka lagi pilihan induk dan varian yang tersimpan. `lockLinks` (dari rincian sample) mengunci
 *    warna & desain karena ronde sample sudah berjalan di atas keduanya.
 *  · L-03 — cangkang lapisan layar penuh buatan sendiri → `FormModal` (layar penuh di HP, Esc/latar aman).
 */
import { useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { colorText } from "../../components/OrderBrief";   // G1-A
import KNSelect from "../../components/KNSelect";
import BaseFabricPicker from "../../components/BaseFabricPicker";
import DecimalInput from "../../components/DecimalInput";
import { createSpec, designFileUrl, listColors, listDesigns, patchSpec } from "./rndApi";
import { errMsg, variantText } from "./rndMeta";
import { Field } from "./RndField";
import { DaftarNilai } from "../purchasing/daftarBagian";
import { typeLabel, typeMeta, typeOptions } from "./sampleTypeMeta";
import { SpecVariantFields } from "../catalog/SpecVariantFields";
import useCatalogMasters from "../../hooks/useCatalogMasters";
import useDomainEnums from "../../hooks/useDomainEnums";
import { teksBaku } from "../../utils/decimalInput";

const STAGE_OPTS = [
  { value: "finished", label: "Kain jadi" },
  { value: "grey", label: "Grey" },
  { value: "pfd", label: "PFD, siap celup" },
  { value: "pfp", label: "PFP, siap cetak" },
  { value: "yarn", label: "Benang" },
];
// MD-01 — pilihan khas benang (selaras `domain_registry` YARN_*).
const YARN_SYSTEM_OPTS = ["Ne", "Nm", "Denier", "Tex"].map((v) => ({ value: v, label: v }));
const YARN_MATERIAL_OPTS = [
  { value: "katun", label: "Katun" }, { value: "poliester", label: "Poliester" }, { value: "rayon", label: "Rayon / viskosa" },
  { value: "campuran", label: "Campuran (blend)" }, { value: "sutra", label: "Sutra" }, { value: "linen", label: "Linen" },
  { value: "nilon", label: "Nilon" }, { value: "lainnya", label: "Lainnya" },
];
const YARN_TWIST_OPTS = [{ value: "S", label: "S (kiri)" }, { value: "Z", label: "Z (kanan)" }, { value: "SZ", label: "S/Z (gintir ganda)" }];
const YARN_DYE_OPTS = [
  { value: "raw", label: "Mentah / greige" }, { value: "bleached", label: "Putih (bleached)" },
  { value: "dyed", label: "Celup (dyed)" }, { value: "melange", label: "Melange" },
];
const FABRIC_OPTS = [
  { value: "woven", label: "Woven (tenun)" },
  { value: "knit", label: "Knit (rajut)" },
];
const YARN_KEYS = ["yarn_count", "yarn_count_system", "yarn_material", "yarn_ply", "yarn_twist", "yarn_dye_status"];
const EMPTY = {
  title: "", category: "", base_unit: "meter", sku_hint: "",
  sample_type_hint: "labdip", stage: "finished", fabric_type: "woven",
  gramasi: "", lebar: "", grade: "", epi: "", ppi: "",
  yarn_count: "", yarn_count_system: "", yarn_material: "", yarn_ply: "", yarn_twist: "", yarn_dye_status: "",
  color_id: "", design_id: "", target_price: "", notes: "",
  base_fabric_template_id: "", base_fabric_name: "",
};
const numText = (v) => (v === null || v === undefined ? "" : String(v));

/** Isian form dari dokumen spesifikasi yang tersimpan (mode ubah). */
export function specToForm(spec) {
  if (!spec) return EMPTY;
  const t = spec.target || {};
  return {
    ...EMPTY,
    title: spec.title || "", category: spec.category || "", base_unit: spec.base_unit || "meter",
    sku_hint: spec.sku_hint || "", sample_type_hint: spec.sample_type_hint || EMPTY.sample_type_hint,
    stage: t.stage || "finished", fabric_type: t.fabric_type || "woven",
    gramasi: numText(t.gramasi), lebar: numText(t.lebar), grade: t.grade || "", epi: numText(t.epi), ppi: numText(t.ppi),
    ...Object.fromEntries(YARN_KEYS.map((k) => [k, t[k] || ""])),
    color_id: spec.color_target?.color_id || "", design_id: spec.design_id || "",
    target_price: numText(spec.target_price), notes: spec.notes || "",
    base_fabric_template_id: spec.base_fabric_template_id || "", base_fabric_name: spec.base_fabric_name || "",
  };
}

/** Isi `target` yang dikirim — sama untuk buat & ubah (benang dikosongkan bila tahap bukan benang). */
export function targetOf(f) {
  const isYarn = f.stage === "yarn";
  const num = (v) => (isYarn || v === "" || v === null || v === undefined ? null : v);
  return {
    stage: f.stage, fabric_type: f.fabric_type, grade: f.grade,
    gramasi: num(f.gramasi), lebar: num(f.lebar), epi: num(f.epi), ppi: num(f.ppi),
    ...Object.fromEntries(YARN_KEYS.map((k) => [k, isYarn ? f[k] : ""])),
  };
}

/**
 * Badan PATCH mode ubah: hanya isian yang memang bisa diubah di sini. Warna/desain/kain dasar dikirim HANYA bila
 * berubah — server mengambil potret baru (versi desain terakhir, kunci warna pelanggan) setiap kali dikirim.
 */
export function editPayload(f, spec, { colorLocked = false, designLocked = false } = {}) {
  const body = {
    title: f.title, category: f.category, base_unit: f.base_unit, sku_hint: f.sku_hint,
    sample_type_hint: f.sample_type_hint, notes: f.notes, target: targetOf(f),
  };
  if (!colorLocked && f.color_id !== (spec?.color_target?.color_id || "")) body.color_target = f.color_id ? { color_id: f.color_id } : {};
  if (!designLocked && f.design_id !== (spec?.design_id || "")) body.design_id = f.design_id;
  if (f.base_fabric_template_id !== (spec?.base_fabric_template_id || "")) body.base_fabric_template_id = f.base_fabric_template_id;
  return body;
}

/** Induk dan varian yang baru dipilih untuk spesifikasi lama yang belum punya induk. */
const indukTerpilih = (c, warnaDikunci) => ({
  template_id: c.template_id, target_product_id: c.target_product_id || "", variant_attrs: c.variant_attrs || {},
  variant_options: c.variant_options || {}, new_axis_values: c.new_axis_values || {}, ...(c.color_target && !warnaDikunci ? { color_target: c.color_target } : {}),
});
// Saat mengubah, judul dan isian yang sudah ditulis tidak ditimpa data induk; yang harus sama dengan induk ikut induk.
const warisUbah = (prev, patch) => ({ ...prev, ...Object.fromEntries(Object.entries(patch).filter(([k, v]) => v !== undefined
  && (["stage", "fabric_type", "base_unit", "category"].includes(k) || (["gramasi", "lebar", "grade"].includes(k) && !prev[k])))) });

export default function SpecFormModal({ selectedEntity, types = [], onClose, onSaved, initial, spec = null,
  lockLinks = false, templateName = "", gantiVarian = "" }) {
  const editing = Boolean(spec?.id);
  // Induk yang sudah tersimpan tidak diganti di sini, kecuali variannya berwarna lain dari labdipnya (T-31): tanpa itu ACC-nya buntu.
  const pilihInduk = !editing || !spec.template_id || Boolean(gantiVarian);
  const awalUbah = useMemo(() => ({ specId: spec?.id, ...(spec?.template_id ? { templateId: spec.template_id, variantOptions: spec.variant_options || {},
    newAxisValues: spec.new_axis_values || {} } : {}) }), [spec?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const { options: enumOptions } = useDomainEnums();
  const [catalog, setCatalog] = useState({ invalid: !editing && initial?.templateId ? "Memuat kombinasi induk…" : "" });
  const [colors, setColors] = useState([]);
  const [designs, setDesigns] = useState([]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [f, setF] = useState(() => (editing ? specToForm(spec) : EMPTY));
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const masters = useCatalogMasters({ current: { category: f.category, base_unit: f.base_unit } });
  const isYarn = f.stage === "yarn";   // MD-01 — isian khas benang, bukan gramasi/lebar
  const selColor = useMemo(() => colors.find((c) => c.id === f.color_id), [colors, f.color_id]);
  const selDesign = useMemo(() => designs.find((d) => d.id === f.design_id), [designs, f.design_id]);
  // Warna dari sumbu varian (mode buat: pilihan induk; mode ubah: varian tersimpan) / dikunci rincian sample.
  const colorFromVariant = pilihInduk ? Boolean(catalog.color_target) : Boolean(spec?.variant_attrs?.color);
  const colorLocked = colorFromVariant || (editing && lockLinks);
  const designLocked = editing && lockLinks;

  useEffect(() => {
    listColors().then((c) => setColors(Array.isArray(c) ? c : c?.items || [])).catch(() => {});
    listDesigns().then((d) => setDesigns(Array.isArray(d) ? d : d?.items || [])).catch(() => {});
  }, []);

  // FASE S — pilihan "rencana sample" datang dari MASTER `sample_types` (diteruskan
  // layar Spesifikasi lewat `/api/rnd/meta`). Daftar cadangan hanya dipakai bila
  // master belum termuat, supaya form tak pernah kosong.
  const typeOpts = useMemo(() => typeOptions(types), [types]);

  // Kalau jenis bawaan (`labdip`) TIDAK ada di master badan usaha ini — mis. pemilik
  // menonaktifkannya — pilihannya digeser ke jenis pertama yang sah. Menyimpan
  // jenis yang sudah mati akan membuat form permintaan sample menolaknya nanti.
  useEffect(() => {
    if (typeOpts.length === 0) return;
    if (!typeOpts.some((o) => o.value === f.sample_type_hint)) {
      set("sample_type_hint", typeOpts[0].value);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typeOpts]);

  const hintRequiresDesign = useMemo(
    () => Boolean(typeMeta(f.sample_type_hint, types).requires_design),
    [f.sample_type_hint, types]);

  const submit = async () => {
    setErr("");
    if (!f.title.trim()) { setErr("Judulnya belum diisi."); return; }
    if (pilihInduk && catalog.invalid) { setErr(catalog.invalid); return; }
    setSaving(true);
    try {
      const saved = editing
        ? await patchSpec(spec.id, { ...editPayload(f, spec, { colorLocked, designLocked }), ...(pilihInduk && catalog.template_id ? indukTerpilih(catalog, lockLinks) : {}) })
        : await createSpec({
          title: f.title, category: f.category, base_unit: f.base_unit,
          template_id: catalog.template_id || "", target_product_id: catalog.target_product_id || "",
          variant_attrs: catalog.variant_attrs || {}, variant_options: catalog.variant_options || {},
          new_axis_values: catalog.new_axis_values || {},   // UAT 24 Okt (P5.3)
          line_code: f.line_code || "",
          base_fabric_template_id: f.base_fabric_template_id || "",
          sku_hint: f.sku_hint, sample_type_hint: f.sample_type_hint,
          target: targetOf(f),
          color_target: catalog.color_target || (f.color_id ? { color_id: f.color_id } : {}),
          design_id: f.design_id, target_price: f.target_price || 0, notes: f.notes,
          entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
        });
      onSaved?.(saved);
    } catch (e) {
      setErr(errMsg(e, editing ? "Perubahan belum tersimpan. Coba lagi." : "Spesifikasi belum tersimpan. Coba lagi."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} size="lg" testId="spec-form-modal" busy={saving} error={err}
      title={editing ? `Ubah spesifikasi ${spec.number || ""}` : "Buat spesifikasi barang baru"}
      subtitle={editing ? "" : "Barangnya dibuat sesudah spesifikasi disetujui, dan boleh dijual sesudah dirilis."}
      footer={(
        <div className="kn-modal-actions">
          <Button testId="spec-form-cancel" onClick={onClose} disabled={saving}>Batal</Button>
          <Button jenis="utama" testId="spec-form-save" sibuk={saving} disabled={pilihInduk && !!catalog.invalid} onClick={submit}>{editing ? "Simpan perubahan" : "Simpan draf"}</Button>
        </div>
      )}>
      <div className="grid gap-4">

        <Field label="Judul *">
          <input className="field" data-testid="spec-title-input" value={f.title}
            onChange={(e) => set("title", e.target.value)}
            placeholder="Contoh: Katun premium 135 gsm" />
        </Field>
        {!pilihInduk ? (
          <div data-testid="spec-edit-variant">
            <DaftarNilai isi={[["Induk artikel", templateName || "Sudah dipilih"], ["Varian", variantText(spec.variant_attrs)]]} />
            <p className="mt-1 text-fs-12 text-kn-text-2">Bila induk atau variannya beda, buat spesifikasi baru.{lockLinks ? " Warna dan desain mengikuti permintaan samplenya." : ""}</p>
          </div>
        ) : (
          <>
            {typeof gantiVarian === "string" && gantiVarian && <p className="notice-bar warning" data-testid="spec-warna-beda"><span>{gantiVarian}</span></p>}
            <SpecVariantFields initial={editing ? awalUbah : initial} mode={editing ? "edit" : "create"} onChange={setCatalog}
              onInherit={(patch) => setF((prev) => (editing ? warisUbah(prev, patch) : { ...prev, ...patch }))} />
            {catalog.invalid && <p data-testid="spec-combination-error" className="text-fs-14 text-kn-danger-text">{catalog.invalid}</p>}
          </>
        )}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <Field label="Rencana jenis sample">
            <KNSelect data-testid="spec-sample-type" className="field" value={f.sample_type_hint}
              options={typeOpts} onValueChange={(v) => set("sample_type_hint", v)} />
            {hintRequiresDesign && (
              <span className="mt-1 block text-fs-12 text-kn-warning-text" data-testid="spec-sample-type-needs-design">{typeLabel(f.sample_type_hint, types)} perlu desain. Pilih desainnya di bawah.</span>
            )}
          </Field>
          <Field label="Tahap bahan">
            <KNSelect data-testid="spec-stage" className="field" value={f.stage}
              options={STAGE_OPTS} onValueChange={(v) => set("stage", v)} />
          </Field>
          <Field label={isYarn ? "Untuk kain *" : "Jenis kain *"}>
            <KNSelect data-testid="spec-fabric" className="field" value={f.fabric_type}
              options={FABRIC_OPTS} onValueChange={(v) => set("fabric_type", v)} />
          </Field>
        </div>

        <div>
          <span className="field-label">Kain dasar</span>
          <BaseFabricPicker testId="spec-base-fabric" value={f.base_fabric_template_id} valueName={f.base_fabric_name}
            onChange={(tpl) => setF((prev) => ({
              ...prev, base_fabric_template_id: tpl?.id || "", base_fabric_name: tpl?.name || "",
              ...(tpl ? {
                fabric_type: tpl.fabric_type || prev.fabric_type,
                gramasi: prev.gramasi || (tpl.gramasi ? teksBaku(tpl.gramasi) : ""),
                lebar: prev.lebar || (tpl.lebar ? String(Math.round(Number(tpl.lebar) * 100)) : ""),
              } : {}),
            }))} />
          {f.base_fabric_template_id && (
            <span className="mt-1 block text-fs-12 text-kn-text-2" data-testid="spec-base-fabric-hint">Jenis kain, gramasi, dan lebar yang masih kosong diisi dari kain ini.</span>
          )}
        </div>

        {isYarn ? (
          <div data-testid="spec-yarn-fields">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <Field label="Nomor benang *">
                <input className="field" data-testid="spec-yarn-count-input" value={f.yarn_count}
                  onChange={(e) => set("yarn_count", e.target.value)} placeholder="Contoh: 30s" />
              </Field>
              <Field label="Sistem nomor">
                <KNSelect data-testid="spec-yarn-count-system" className="field" value={f.yarn_count_system}
                  options={[{ value: "", label: "Belum diisi" }, ...YARN_SYSTEM_OPTS]} onValueChange={(v) => set("yarn_count_system", v)} />
              </Field>
              <Field label="Bahan benang">
                <KNSelect data-testid="spec-yarn-material" className="field" value={f.yarn_material}
                  options={[{ value: "", label: "Belum diisi" }, ...YARN_MATERIAL_OPTS]} onValueChange={(v) => set("yarn_material", v)} />
              </Field>
              <Field label="Jumlah ply">
                <input className="field" data-testid="spec-yarn-ply-input" value={f.yarn_ply}
                  onChange={(e) => set("yarn_ply", e.target.value)} placeholder="Contoh: 2" />
              </Field>
              <Field label="Arah puntiran">
                <KNSelect data-testid="spec-yarn-twist" className="field" value={f.yarn_twist}
                  options={[{ value: "", label: "Belum diisi" }, ...YARN_TWIST_OPTS]} onValueChange={(v) => set("yarn_twist", v)} />
              </Field>
              <Field label="Status celup">
                <KNSelect data-testid="spec-yarn-dye" className="field" value={f.yarn_dye_status}
                  options={[{ value: "", label: "Belum diisi" }, ...YARN_DYE_OPTS]} onValueChange={(v) => set("yarn_dye_status", v)} />
              </Field>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-4">
            <Field label="Gramasi, gsm">
              <DecimalInput className="field" min="0" data-testid="spec-gramasi-input" value={f.gramasi}
                onChange={(v) => set("gramasi", v)} placeholder="135" />
            </Field>
            <Field label="Lebar, cm">
              <DecimalInput className="field" min="0" data-testid="spec-lebar-input" value={f.lebar}
                onChange={(v) => set("lebar", v)} placeholder="115" />
            </Field>
            <Field label="EPI, benang lusi per inci">
              <DecimalInput className="field" min="0" data-testid="spec-epi-input" value={f.epi}
                onChange={(v) => set("epi", v)} placeholder="60" />
            </Field>
            <Field label="PPI, benang pakan per inci">
              <DecimalInput className="field" min="0" data-testid="spec-ppi-input" value={f.ppi}
                onChange={(v) => set("ppi", v)} placeholder="58" />
            </Field>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <Field label="Warna target">
            {/* MD-03 — kotak warna ikut tampil di daftar & ringkasan, bukan hanya kode. */}
            <KNSelect data-testid="spec-color" className="field" value={f.color_id}
              disabled={colorLocked}
              options={[{ value: "", label: "Belum ditentukan" },
                ...colors.map((c) => ({ value: c.id, label: [c.code, c.name, c.factory_name && `(${c.factory_name})`].filter(Boolean).join(" "),
                  render: (
                    <span className="inline-flex min-w-0 items-center gap-2" data-testid={`spec-color-swatch-${c.id}`}>
                      <span className="h-4 w-4 shrink-0 rounded border border-kn-divider" style={{ backgroundColor: c.hex }} />
                      <span className="truncate">{c.code} {c.name}{c.factory_name ? <span className="text-kn-text-2"> ({c.factory_name})</span> : null}</span>
                    </span>) }))]}
              onValueChange={(v) => set("color_id", v)} />
            {selColor && (
              <div className="mt-1.5 flex items-center gap-2 text-fs-12 text-kn-text-2" data-testid="spec-color-preview">
                <span className="h-8 w-8 rounded-md border border-kn-divider" style={{ backgroundColor: selColor.hex }} />
                <span>{selColor.code} {selColor.name}</span>
              </div>
            )}
            {pilihInduk && catalog.color_target && <p data-testid="spec-inherited-color" className="mt-1.5 text-fs-12 text-kn-text-2">Dari varian: {[catalog.variant_attrs?.color, catalog.color_target.code].filter(Boolean).join(", ")}</p>}
            {editing && !selColor && spec.color_target?.name && (
              <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="spec-edit-color-current">Tersimpan: {colorText(spec.color_target)}</p>
            )}
          </Field>
          <Field label={`Desain${hintRequiresDesign ? " *" : ""}`}>
            <KNSelect data-testid="spec-design" className="field" value={f.design_id} disabled={designLocked}
              options={[{ value: "", label: "Tanpa desain" },
                ...designs.map((d) => {
                  const cover = (d.files || [])[0];
                  return { value: d.id,
                    label: `${d.code || "Tanpa kode"}, ${d.title}`,
                    render: (
                      <span className="inline-flex min-w-0 items-center gap-2" data-testid={`spec-design-thumb-${d.id}`}>
                        {cover
                          ? <img src={designFileUrl(d.id, cover.id)} alt="" className="h-6 w-6 shrink-0 rounded object-cover border border-kn-divider" />
                          : <span className="h-6 w-6 shrink-0 rounded bg-kn-neutral-soft border border-kn-divider" />}
                        <span className="truncate">{d.code || "Tanpa kode"}, {d.title}</span>
                      </span>) };
                })]}
              onValueChange={(v) => set("design_id", v)} />
            {selDesign && (
              <div className="mt-1.5 flex items-center gap-2 text-fs-12 text-kn-text-2" data-testid="spec-design-preview">
                {(selDesign.files || [])[0]
                  ? <img src={designFileUrl(selDesign.id, selDesign.files[0].id)} alt={selDesign.title} className="h-14 w-14 rounded-md object-cover border border-kn-divider" />
                  : <span className="flex h-14 w-14 items-center justify-center rounded-md bg-kn-neutral-soft text-fs-12 text-kn-text-2">Belum ada</span>}
                <span>{selDesign.code || "Tanpa kode"}, {selDesign.title}, ronde {selDesign.version || 1}</span>
              </div>
            )}
          </Field>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-4">
          <Field label="Usulan kode barang">
            <input className="field" data-testid="spec-sku-input" value={f.sku_hint}
              onChange={(e) => set("sku_hint", e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ""))} placeholder="Hanya untuk induk berkode lama" />
          </Field>
          <Field label="Kategori">
            <KNSelect data-testid="spec-category-input" className="field" searchable value={f.category}
              options={[{ value: "", label: "Pilih kategori" }, ...masters.categoryOptions]} onValueChange={(v) => set("category", v)} />
          </Field>
          <Field label="Satuan dasar">
            <KNSelect data-testid="spec-unit-input" className="field" value={f.base_unit}
              options={masters.unitOptions} onValueChange={(v) => set("base_unit", v)} />
          </Field>
          <Field label="Grade">
            <KNSelect data-testid="spec-grade" className="field" value={f.grade}
              options={[{ value: "", label: "Tidak ditentukan" }, ...enumOptions("grade")]} onValueChange={(v) => set("grade", v)} />
          </Field>
        </div>

        {/* MD-04 — kolom target harga jual DIHAPUS dari formulir (harga jual ditetapkan di
            daftar harga per PT / harga langganan). Data lama tetap tersimpan, hanya tak diisi di sini. */}
          <Field label="Catatan">
            <input className="field" data-testid="spec-notes-input" value={f.notes}
              onChange={(e) => set("notes", e.target.value)}
              placeholder="Boleh kosong" />
          </Field>
      </div>
    </FormModal>
  );
}
