/**
 * SampleSpecFields — bagian SPESIFIKASI PRODUK TARGET (WAJIB) yang menyatu di form Labdip/Handfeel/Proofing.
 * Isinya menyesuaikan jenis: labdip → warna target wajib; proofing → desain ACC wajib; handfeel → konstruksi kain.
 * Dipakai oleh SampleFormModal (buat) dan SampleSpecPanel (lengkapi spesifikasi sample lama).
 */
import { useMemo } from "react";
import BaseFabricPicker from "../../components/BaseFabricPicker";
import KNSelect from "../../components/KNSelect";
import { SpecVariantFields } from "../catalog/SpecVariantFields";
import { typeMeta } from "./sampleTypeMeta";
import ColorTargetsEditor, { colorProblem } from "./ColorTargetsEditor";
import { Angka, Bagian, Isian } from "../purchasing/daftarBagian";

export const EMPTY_SPEC = {
  fabric_type: "woven", gramasi: "", lebar: "", sku_hint: "", target_price: "", notes: "",
  base_fabric_template_id: "", base_fabric_name: "",
  yarn_count: "", yarn_count_system: "", epi: "", ppi: "", composition: "", finishing: "", handfeel_target: "",
};

/** Bentuk payload SpecInput dari state form. */
export function buildSpecPayload({ sp, catalog, f, sampleTypes, colorTargets }) {
  const num = (v) => (v === "" || v == null ? null : v);
  const handfeelNotes = [sp.composition && `Komposisi: ${sp.composition}`, sp.finishing && `Finishing: ${sp.finishing}`,
    sp.handfeel_target && `Target pegangan: ${sp.handfeel_target}`, sp.notes].filter(Boolean).join(" · ");
  return {
    title: f.title, base_unit: f.unit, line_code: f.line_code,
    template_id: catalog.template_id || "", target_product_id: catalog.target_product_id || "",
    variant_attrs: catalog.variant_attrs || {}, variant_options: catalog.variant_options || {},
    new_axis_values: catalog.new_axis_values || {},   // UAT 24 Okt (P5.3) — nilai sumbu baru lahir saat ACC
    base_fabric_template_id: sp.base_fabric_template_id || "",
    sku_hint: sp.sku_hint, sample_type_hint: sampleTypes[0] || "labdip",
    target: { fabric_type: sp.fabric_type, gramasi: num(sp.gramasi), lebar: num(sp.lebar),
      yarn_count: sp.yarn_count, yarn_count_system: sp.yarn_count_system, epi: num(sp.epi), ppi: num(sp.ppi) },
    color_target: catalog.color_target || ((colorTargets || [])[0] ? toTarget(colorTargets[0]) : (f.color_id ? { color_id: f.color_id } : {})),
    design_id: f.design_id, so_id: f.so_id, target_price: sp.target_price || 0, notes: handfeelNotes,
  };
}

/** UAT 24 Okt (P4.4) — baris editor warna → ColorTarget API (warna Pustaka cukup id-nya). */
export const toTarget = (c) => (c.color_id ? { color_id: c.color_id, pantone_code: c.pantone_code || "" }
  : { name: c.name.trim(), hex: !c.hex || c.hex.startsWith("#") ? c.hex : `#${c.hex}`, pantone_code: (c.pantone_code || "").trim() });

/** Syarat minimal per jenis — dipakai untuk menonaktifkan tombol simpan + pesan. */
export function specProblems({ sp, catalog, f, sampleTypes, types, colorTargets }) {
  const out = [];
  if (!sp.fabric_type) out.push("jenis kain");
  if (catalog.invalid) out.push("kombinasi varian tidak valid");
  if (sampleTypes.includes("labdip")) {
    if (colorTargets) {
      const bad = colorTargets.map(colorProblem).find(Boolean);
      if (!colorTargets.length || bad) out.push(`warna target labdip (${bad || "isi minimal satu"})`);
    } else if (!f.color_id) out.push("warna target (labdip)");
  }
  if (sampleTypes.some((c) => typeMeta(c, types).requires_design) && !sp.base_fabric_template_id && colorTargets) out.push("kain dasar yang sudah lolos (proofing)");
  if (sampleTypes.some((c) => typeMeta(c, types).requires_design) && !f.design_id) out.push("desain/pattern (proofing)");
  return out;
}

export default function SampleSpecFields({ sp, setSp, catalog, setCatalog, f, set, sampleTypes, types, colors, designs, locked = false, testPrefix = "sample-spec",
  colorTargets = null, setColorTargets = null, maxColors = 10, passedFabrics = null, catalogExtras = null }) {
  const setSpec = (k, v) => setSp((p) => ({ ...p, [k]: v }));
  const isLabdip = sampleTypes.includes("labdip");
  const isHandfeel = sampleTypes.includes("handfeel");
  const needDesign = useMemo(() => sampleTypes.some((c) => typeMeta(c, types).requires_design), [sampleTypes, types]);
  const teks = (label, k, tid, contoh, span) => (
    <Isian label={label} className={span ? "sm:col-span-2" : ""}><input className="field" data-testid={`${testPrefix}-${tid}`} value={sp[k]} onChange={(e) => setSpec(k, e.target.value)} placeholder={contoh} /></Isian>
  );
  const angka = (label, k, tid, contoh) => <Isian label={label}><Angka penuh min="0" step="any" testId={`${testPrefix}-${tid}`} value={sp[k]} onChange={(v) => setSpec(k, v)} placeholder={contoh} /></Isian>;

  // T-31 — induk yang sudah dipilih menuntut semua atributnya terisi, termasuk warna, jadi dikosongkan dulu bila warnanya memang baru.
  const jalanWarnaBaru = setColorTargets ? `${isLabdip ? "Isi" : "Centang Labdip di atas, lalu isi"} warna barunya di bagian "Warna yang dituju" di bawah, `
    + "dan kosongkan dulu induk produknya (dipilih lagi sebelum sample disetujui)." : undefined;

  return (
    <div className={`grid gap-5 ${locked ? "pointer-events-none opacity-60" : ""}`} data-testid={`${testPrefix}-fields`}>
      <Bagian judul="Induk barang dan varian">
        <SpecVariantFields onChange={setCatalog} onInherit={(patch) => setSp((p) => ({ ...p, ...patch }))} jalanWarnaBaru={jalanWarnaBaru} {...(catalogExtras || {})} />
        {catalog.invalid && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid={`${testPrefix}-combination-error`}>{catalog.invalid}</p>}
        <p className="mt-1 text-fs-12 text-kn-text-2">Boleh dipilih nanti, asal sebelum sample disetujui. Barang barunya menjadi varian dari induk ini.</p>
      </Bagian>

      <Bagian judul="Kain yang dituju">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Isian label="Jenis kain">
            <KNSelect data-testid={`${testPrefix}-fabric`} className="field" value={sp.fabric_type}
              options={[{ value: "woven", label: "Woven (tenun)" }, { value: "knit", label: "Knit (rajut)" }]} onValueChange={(v) => setSpec("fabric_type", v)} />
          </Isian>
          {angka("Gramasi, gsm", "gramasi", "gramasi", "150")}
          {angka("Lebar, cm", "lebar", "lebar", "150")}
          {angka("Harga yang dituju, Rp", "target_price", "price", "45000")}
          <Isian label="Usulan kode barang" className="sm:col-span-2"><input className="field" data-testid={`${testPrefix}-sku`} value={sp.sku_hint} onChange={(e) => setSpec("sku_hint", e.target.value.toUpperCase())} placeholder="Hanya untuk induk berkode format lama" /></Isian>
          {teks("Catatan", "notes", "notes", "Contoh: selisih gramasi paling banyak 5%", true)}
        </div>
      </Bagian>

      {isLabdip && (
        <Bagian judul="Warna yang dituju" testId={`${testPrefix}-labdip`}>
          {setColorTargets ? <ColorTargetsEditor value={colorTargets || []} onChange={setColorTargets} colors={colors} max={maxColors} /> : (
            <Isian label="Warna"><KNSelect data-testid="sample-color" className="field" value={f.color_id} searchable placeholder="Pilih warna"
              options={colors.map((c) => ({ value: c.id, label: `${c.code} · ${c.name}` }))} onValueChange={(v) => set("color_id", v)} /></Isian>
          )}
        </Bagian>
      )}
      {/* UAT 24 Okt (P4.5) — desain & kain dasar hanya untuk proofing/printing (labdip saja → tanpa desain). */}
      {needDesign && (
        <Bagian judul="Desain dan kain dasar" testId={`${testPrefix}-proofing`}>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Desain yang sudah ACC">
              <KNSelect data-testid="sample-design" className="field" value={f.design_id} searchable placeholder="Pilih desain"
                options={designs.filter((d) => ["approved", "final_submitted", "active"].includes(d.status) || d.id === f.design_id)
                  .map((d) => ({ value: d.id, label: `${d.code || "Tanpa kode"} · ${d.title}${d.on_hold ? ", ditahan" : ""}${d.print_png_missing ? ", PNG cetak belum ada" : ""}` }))}
                onValueChange={(v) => set("design_id", v)} />
            </Isian>
            <Isian label={passedFabrics ? "Kain dasar yang sudah lolos" : "Kain dasar"}>
              <BaseFabricPicker testId={`${testPrefix}-base-fabric`} value={sp.base_fabric_template_id} valueName={sp.base_fabric_name}
                allowedIds={passedFabrics}
                onChange={(tpl) => setSp((p) => ({ ...p, base_fabric_template_id: tpl?.id || "", base_fabric_name: tpl?.name || "" }))} />
            </Isian>
          </div>
        </Bagian>
      )}

      {isHandfeel && (
        <Bagian judul="Susunan kain" testId={`${testPrefix}-handfeel`}>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {teks("Nomor benang", "yarn_count", "yarn", "30s / 40s")}
            <Isian label="Sistem benang">
              <KNSelect data-testid={`${testPrefix}-yarn-system`} className="field" value={sp.yarn_count_system}
                options={[{ value: "", label: "Tidak diisi" }, { value: "Ne", label: "Ne" }, { value: "Nm", label: "Nm" }, { value: "denier", label: "Denier" }, { value: "tex", label: "Tex" }]}
                onValueChange={(v) => setSpec("yarn_count_system", v)} />
            </Isian>
            {angka("Lusi, helai per inci", "epi", "epi", "120")}
            {angka("Pakan, helai per inci", "ppi", "ppi", "80")}
            {teks("Komposisi", "composition", "composition", "100% katun")}
            {teks("Finishing", "finishing", "finishing", "soft, anti-pilling")}
            {teks("Rasa kain yang dituju", "handfeel_target", "handfeel-target", "Contoh: lembut, jatuh, tidak kaku", true)}
          </div>
        </Bagian>
      )}
    </div>
  );
}
