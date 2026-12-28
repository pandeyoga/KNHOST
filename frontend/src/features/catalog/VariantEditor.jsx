import { useMemo, useState } from "react";
import { variantLabel } from "../../utils/variants";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import BentrokIsian from "../../components/BentrokIsian";
import { Save } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { CatalogDialog } from "./CatalogDialog";
import { catalogApi, catalogError } from "./catalogApi";
import HargaPokok from "./HargaPokok";
import PilihBagian, { usePilihBagian } from "./etalase/PilihBagian";
import { isIndukKodeBaru, kunciPilihan, pratinjauKodeVarian, varianMilik } from "./kodeProduk";
import PemasokVarian, { usePemasokVarian } from "./PemasokVarian";
import StatusBadge from "../../components/StatusBadge";
const TAX_TREATMENTS = [{ value: "kena", label: "Kena PPN" }, { value: "dibebaskan", label: "Dibebaskan" }, { value: "tidak_dipungut", label: "Tidak dipungut" }];
export const VariantEditor = ({ product, template, onClose, onSaved, bolehSorot = false }) => {
  const isiDari = (product) => ({ name: product?.name || template.name, sku: product?.sku || "", price: product?.price ?? template.base_price ?? 0, description: product?.description || template.description || "", status: product?.status || "active", source_name: product?.source_name || "", source_color: product?.source_color || "",
    // TX-T1 (K-33) — disimpan & ditampilkan, BELUM dipakai mesin (PPN per barang di luar lingkup; L5).
    tax_treatment: product?.tax_treatment || "kena", tax_item_code: product?.tax_item_code || "" });
  const [f, setF] = useState(() => isiDari(product));
  const [options, setOptions] = useState(product?.variant_options || {});
  const sorotan = usePilihBagian(product?.id, bolehSorot);   // G5-B — bagian etalase; dulu satu tanda "Produk Unggulan"
  const [kira, setKira] = useState();   // G1-H — HPP perkiraan yang diketik; undefined = tidak diubah
  const [kiraTerbaca, setKiraTerbaca] = useState(null);
  // P1-C — hanya isian yang diubah yang dikirim; yang sudah diganti orang lain sejak dibuka ditolak server.
  const [awal] = useState(product);   // SKU saat dibuka; HPP perkiraannya menyusul begitu terbaca
  const dok = useMemo(() => (awal?.id ? { ...awal, hpp_perkiraan: kiraTerbaca } : null), [awal, kiraTerbaca]);
  const usang = useSimpanUsang(dok, { isiDari, kunci: `${awal?.id}|${kiraTerbaca}`, terapkan: (p, terkini) => {
    setF(x => ({ ...x, ...p }));
    if ("hpp_perkiraan" in terkini) setKira(terkini.hpp_perkiraan ?? "");
  } });
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const set = (k, v) => setF(p => ({ ...p, [k]: v }));
  // KODE (22 Des) — SKU baru di induk berkode baru dibuat sistem (server menolak SKU ketikan 400 KODE_OTOMATIS):
  // isian SKU diganti pratinjau kode dari pilihan warna & grade.
  const kodeOtomatis = !product && isIndukKodeBaru(template);
  const gradeLabel = (template.axes || []).find(a => a.key === "grade")?.options.find(o => o.code === options.grade)?.label || "A";
  const pemasok = usePemasokVarian(product ? null : template);   // VP-1 — varian baru dibuat untuk satu pemasok
  const kombinasiAda = kodeOtomatis && varianMilik(template, pemasok.pilihan.identitas).find(v => kunciPilihan(v.variant_options) === kunciPilihan(options));
  const kodePratinjau = kombinasiAda ? `kombinasi ini sudah ada: ${kombinasiAda.sku}`
    : kodeOtomatis && (!(template.axes || []).some(a => a.key === "color") || options.color)
      ? pratinjauKodeVarian(template, [{ warna: options.color || "", grade: gradeLabel }], pemasok.pilihan)[0] : "";
  const save = async e => {
    e.preventDefault(); setError(""); usang.lupakan();
    if (pemasok.kurang) { setError(pemasok.kurang); return; }
    const ubah = product?.id ? usang.susun({ ...f, ...(kira === undefined ? {} : { hpp_perkiraan: kira }) }) : null;
    setBusy(true);
    try {
      let body = { ...f, ...(kira === undefined ? {} : { hpp_perkiraan: kira }) };
      if (kodeOtomatis) delete body.sku;
      if (!product?.id) body = { ...body, template_id: template.id, variant_options: options, variant_attrs: {}, fabric_type: template.fabric_type, stage: template.stage, base_unit: template.base_unit, gramasi: template.gramasi, lebar: template.lebar, category: template.category, yarn_count: template.yarn_count || "", yarn_count_system: template.yarn_count_system || "", line_code: template.line_code || "", exclusivity: template.exclusivity || "umum", owner_sales_ids: template.owner_sales_ids || [], ...pemasok.isi };
      const saved = ubah ? (ubah.ada ? await catalogApi.product(product.id, ubah.isi, ubah.dilihat) : product) : await catalogApi.product(null, body);
      // G4-29 — form buat = form ubah: sorotan juga bisa diatur saat SKU baru dibuat.
      const pid = product?.id || saved?.id || saved?.product?.id;
      if (pid) await sorotan.simpan(pid);
      onSaved();
    } catch (e) { if (!usang.tangkap(e)) setError(catalogError(e)); } finally { setBusy(false); }
  };
  return <CatalogDialog title={product ? `Ubah SKU · ${product.sku}` : `SKU baru · ${template.name}`} onClose={onClose} busy={busy} testId="variant-editor-dialog"><form onSubmit={save} className="space-y-4">
    {error && <p data-testid="variant-error" role="alert" className="notice-bar danger">{error}</p>}
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{[...(kodeOtomatis ? [] : [["sku", "Kode SKU *"]]), ["name", "Nama varian *"]].map(([k, l]) => <label key={k} className="text-fs-12 font-semibold">{l}<input data-testid={`variant-${k}`} className="field mt-1" value={f[k]} required disabled={k === "sku" && !!product} onChange={e => set(k, e.target.value)} /></label>)}
      {kodeOtomatis && <div className="text-fs-12 font-semibold" data-testid="variant-kode-otomatis">Kode SKU (otomatis)<p className="field mt-1 bg-kn-neutral-soft font-normal" data-testid="variant-kode-pratinjau">{kodePratinjau || "pilih warna dulu"}</p><span className="block font-normal text-kn-text-2">Dibuat dari kode artikel {template.sku_prefix}: nomor warna urut, lalu akhiran grade (…-A, …-B). Nomor pasti saat disimpan.</span></div>}
    </div>
    <div className="grid grid-cols-1 gap-3 rounded-lg bg-kn-warning-soft p-3 sm:grid-cols-2" data-testid="variant-supplier-alias">
      <p className="text-fs-12 font-semibold text-kn-warning-text sm:col-span-2">Versi supplier (nama &amp; warna asal pabrik)</p>
      <label className="text-fs-12 font-semibold">Nama versi supplier<input data-testid="variant-source-name" className="field mt-1" value={f.source_name} onChange={e => set("source_name", e.target.value)} placeholder="Contoh: RAYON MILANO 3876" /></label>
      <label className="text-fs-12 font-semibold">Warna versi supplier<input data-testid="variant-source-color" className="field mt-1" value={f.source_color} onChange={e => set("source_color", e.target.value)} placeholder="Contoh: 45 / Dusty Pink" /></label>
      <p className="text-fs-12 text-kn-warning-text sm:col-span-2">Nama per supplier tertentu diatur di Master Pembelian → Barang Pemasok; kolom ini dipakai bila belum ada.</p>
    </div>
    {!product && <PemasokVarian template={template} pemasok={pemasok} testId="variant-pemasok" />}
    {!product && (template.axes || []).map(a => <label className="block text-fs-12 font-semibold" key={a.key}>{a.label} *<KNSelect data-testid={`variant-option-${a.key}`} className="field mt-1" value={options[a.key] || ""} options={a.options.map(o => ({ value: o.code, label: o.label }))} onValueChange={v => setOptions(p => ({ ...p, [a.key]: v }))} /></label>)}
    {product && <p data-testid="variant-identity" className="border-l-2 border-kn-action pl-3 text-fs-13">{variantLabel(product)}<span className="block text-fs-12 text-kn-text-2">{product.spec_id ? "Identitas terkait spesifikasi R&D" : "Identitas kombinasi tetap; SKU lain dibuat sebagai kombinasi baru"}</span></p>}
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><label className="text-fs-12 font-semibold">Harga jual dasar<div className="mt-1"><MoneyInput testId="variant-price" className="field" value={f.price} onChange={v => set("price", v)} /></div></label><label className="text-fs-12 font-semibold">Status<KNSelect data-testid="variant-status" className="field mt-1" value={f.status} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} onValueChange={v => set("status", v)} /></label></div>
    {product?.id && <HargaPokok productId={product.id} nilai={kira} onChange={setKira} onTerbaca={setKiraTerbaca} />}
    <PilihBagian sorotan={sorotan} />
    <div className="grid grid-cols-1 gap-3 rounded-lg border border-kn-divider bg-kn-neutral-soft p-3 sm:grid-cols-2" data-testid="variant-tax">
      <p className="text-fs-12 font-bold text-kn-text sm:col-span-2">Pajak barang <StatusBadge tone="neutral" label="belum dipakai dalam perhitungan" testId="variant-tax-unused" /></p>
      <label className="text-fs-12 font-semibold">Perlakuan PPN<KNSelect data-testid="variant-tax-treatment" className="field mt-1" value={f.tax_treatment} options={TAX_TREATMENTS} onValueChange={v => set("tax_treatment", v)} /></label>
      <label className="text-fs-12 font-semibold">Kode barang pajak<input data-testid="variant-tax-item-code" className="field mt-1" maxLength={40} value={f.tax_item_code} onChange={e => set("tax_item_code", e.target.value)} placeholder="Contoh: kode barang di Coretax" /></label>
      <p className="text-fs-12 text-kn-text-2 sm:col-span-2">Disimpan untuk persiapan. PPN pesanan masih dihitung dari aturan pajak PT untuk semua barang. Perlakuan per barang menunggu konfirmasi konsultan pajak.</p>
    </div>
    <label className="block text-fs-12 font-semibold">Deskripsi<textarea data-testid="variant-description" className="field mt-1 min-h-24" value={f.description} onChange={e => set("description", e.target.value)} /></label>
    <BentrokIsian usang={usang} testId="variant" />
    <footer className="flex justify-end gap-2"><button type="button" data-testid="variant-cancel" className="secondary-button" disabled={busy} onClick={onClose}>Batal</button><button data-testid="variant-save" type="submit" className="primary-button" disabled={busy}><Save size={14} />{busy ? "Menyimpan…" : "Simpan SKU"}</button></footer>
  </form></CatalogDialog>;
};