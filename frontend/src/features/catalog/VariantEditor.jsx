import { useState } from "react";
import { variantLabel } from "../../utils/variants";
import { Save, Info } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import MoneyInput from "../../components/MoneyInput";
import { CatalogDialog } from "./CatalogDialog";
import { catalogApi, catalogError } from "./catalogApi";
import axios, { API } from "../../services/apiClient";
import { isIndukKodeBaru, kunciPilihan, pratinjauKodeVarian } from "./kodeProduk";
const TAX_TREATMENTS = [{ value: "kena", label: "Kena PPN" }, { value: "dibebaskan", label: "Dibebaskan" }, { value: "tidak_dipungut", label: "Tidak dipungut" }];
export const VariantEditor = ({ product, template, onClose, onSaved }) => {
  const [f, setF] = useState({ name: product?.name || template.name, sku: product?.sku || "", price: product?.price ?? template.base_price ?? 0, description: product?.description || template.description || "", status: product?.status || "active", source_name: product?.source_name || "", source_color: product?.source_color || "",
    // TX-T1 (K-33) — disimpan & ditampilkan, BELUM dipakai mesin (PPN per barang di luar lingkup; L5).
    tax_treatment: product?.tax_treatment || "kena", tax_item_code: product?.tax_item_code || "" });
  const [options, setOptions] = useState(product?.variant_options || {});
  // UAT 24 Okt (P12.3) — produk unggulan (push) di POS & katalog HP, diatur MD/Manajer per SKU.
  const feat0 = { on: !!product?.is_featured, rank: product?.featured_rank ?? "", until: product?.featured_until || "", note: product?.featured_note || "" };
  const [feat, setFeat] = useState(feat0);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const set = (k, v) => setF(p => ({ ...p, [k]: v }));
  // KODE (22 Des) — SKU baru di induk berkode baru dibuat sistem (server menolak SKU ketikan 400 KODE_OTOMATIS):
  // isian SKU diganti pratinjau kode dari pilihan warna & grade.
  const kodeOtomatis = !product && isIndukKodeBaru(template);
  const gradeLabel = (template.axes || []).find(a => a.key === "grade")?.options.find(o => o.code === options.grade)?.label || "A";
  const kombinasiAda = kodeOtomatis && (template.variants || []).find(v => kunciPilihan(v.variant_options) === kunciPilihan(options));
  const kodePratinjau = kombinasiAda ? `kombinasi ini sudah ada: ${kombinasiAda.sku}`
    : kodeOtomatis && (!(template.axes || []).some(a => a.key === "color") || options.color)
      ? pratinjauKodeVarian(template, [{ warna: options.color || "", grade: gradeLabel }])[0] : "";
  const save = async e => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      let body = { ...f };
      if (kodeOtomatis) delete body.sku;
      if (!product?.id) body = { ...body, template_id: template.id, variant_options: options, variant_attrs: {}, fabric_type: template.fabric_type, stage: template.stage, base_unit: template.base_unit, gramasi: template.gramasi, lebar: template.lebar, category: template.category, yarn_count: template.yarn_count || "", yarn_count_system: template.yarn_count_system || "", line_code: template.line_code || "", exclusivity: template.exclusivity || "umum", owner_sales_ids: template.owner_sales_ids || [] };
      const saved = await catalogApi.product(product?.id, body);
      // G4-29 — form buat = form ubah: status unggulan juga bisa diatur saat SKU baru dibuat.
      const pid = product?.id || saved?.id || saved?.product?.id;
      if (pid && JSON.stringify(feat) !== JSON.stringify(feat0)) {
        await axios.post(`${API}/pos/featured/${pid}`, { is_featured: feat.on, rank: feat.rank === "" ? null : Number(feat.rank), until: feat.until, note: feat.note });
      }
      onSaved();
    } catch (e) { setError(catalogError(e)); } finally { setBusy(false); }
  };
  return <CatalogDialog title={product ? `Ubah SKU · ${product.sku}` : `SKU baru · ${template.name}`} onClose={onClose} busy={busy} testId="variant-editor-dialog"><form onSubmit={save} className="space-y-4">
    {error && <p data-testid="variant-error" role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{[...(kodeOtomatis ? [] : [["sku", "Kode SKU *"]]), ["name", "Nama varian *"]].map(([k, l]) => <label key={k} className="text-xs font-semibold">{l}<input data-testid={`variant-${k}`} className="field mt-1" value={f[k]} required disabled={k === "sku" && !!product} onChange={e => set(k, e.target.value)} /></label>)}
      {kodeOtomatis && <div className="text-xs font-semibold" data-testid="variant-kode-otomatis">Kode SKU (otomatis)<p className="field mt-1 bg-kn-neutral-soft font-mono font-normal" data-testid="variant-kode-pratinjau">{kodePratinjau || "pilih warna dulu"}</p><span className="block font-normal text-gray-500">Dibuat dari kode artikel {template.sku_prefix}: nomor warna urut, lalu akhiran grade (…-A, …-B). Nomor pasti saat disimpan.</span></div>}
    </div>
    <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#FFE2B8] bg-[#FFFAF2] p-3 sm:grid-cols-2" data-testid="variant-supplier-alias">
      <p className="text-[11px] font-bold uppercase text-[#8C4A00] sm:col-span-2">Versi supplier (nama &amp; warna asal pabrik)</p>
      <label className="text-xs font-semibold">Nama versi supplier<input data-testid="variant-source-name" className="field mt-1" value={f.source_name} onChange={e => set("source_name", e.target.value)} placeholder="mis. RAYON MILANO 3876" /></label>
      <label className="text-xs font-semibold">Warna versi supplier<input data-testid="variant-source-color" className="field mt-1" value={f.source_color} onChange={e => set("source_color", e.target.value)} placeholder="mis. 45 / Dusty Pink" /></label>
      <p className="text-[11px] text-[#8C4A00] sm:col-span-2">Nama per supplier tertentu diatur di Master Pembelian → Barang Supplier; kolom ini dipakai bila belum ada.</p>
    </div>
    {!product && (template.axes || []).map(a => <label className="block text-xs font-semibold" key={a.key}>{a.label} *<KNSelect data-testid={`variant-option-${a.key}`} className="field mt-1" value={options[a.key] || ""} options={a.options.map(o => ({ value: o.code, label: o.label }))} onValueChange={v => setOptions(p => ({ ...p, [a.key]: v }))} /></label>)}
    {product && <p data-testid="variant-identity" className="border-l-2 border-blue-200 pl-3 text-sm">{variantLabel(product)}<span className="block text-xs text-gray-500">{product.spec_id ? "Identitas terkait spesifikasi R&D" : "Identitas kombinasi tetap; SKU lain dibuat sebagai kombinasi baru"}</span></p>}
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><label className="text-xs font-semibold">Harga jual dasar<div className="mt-1"><MoneyInput testId="variant-price" className="field" value={f.price} onChange={v => set("price", v)} /></div></label><label className="text-xs font-semibold">Status<KNSelect data-testid="variant-status" className="field mt-1" value={f.status} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} onValueChange={v => set("status", v)} /></label></div>
    {(
      <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#FDE7C7] bg-[#FFFBF3] p-3 sm:grid-cols-4" data-testid="variant-featured">
        <label className="flex items-center gap-2 text-xs font-semibold sm:col-span-4"><input type="checkbox" checked={feat.on} onChange={e => setFeat(x => ({ ...x, on: e.target.checked }))} data-testid="variant-featured-on" /> Produk Unggulan di POS &amp; katalog HP (push)</label>
        {feat.on && (<>
          <label className="text-xs font-semibold">Urutan<input type="number" min="0" className="field mt-1" value={feat.rank} onChange={e => setFeat(x => ({ ...x, rank: e.target.value }))} data-testid="variant-featured-rank" /></label>
          <label className="text-xs font-semibold">Tampil sampai<KNDatePicker className="mt-1 font-normal" value={feat.until} onChange={(v) => setFeat((x) => ({ ...x, until: v }))} data-testid="variant-featured-until" /></label>
          <label className="text-xs font-semibold sm:col-span-2">Label singkat<input className="field mt-1" maxLength={40} value={feat.note} placeholder="mis. Promo Lebaran" onChange={e => setFeat(x => ({ ...x, note: e.target.value }))} data-testid="variant-featured-note" /></label>
        </>)}
      </div>
    )}
    <div className="grid grid-cols-1 gap-3 rounded-lg border border-kn-divider bg-kn-neutral-soft p-3 sm:grid-cols-2" data-testid="variant-tax">
      <p className="text-fs-12 font-bold text-kn-text sm:col-span-2">Pajak barang <span className="status-pill border border-kn-divider bg-white text-kn-neutral" data-testid="variant-tax-unused"><Info size={12} aria-hidden="true" />belum dipakai mesin</span></p>
      <label className="text-fs-12 font-semibold">Perlakuan PPN<KNSelect data-testid="variant-tax-treatment" className="field mt-1" value={f.tax_treatment} options={TAX_TREATMENTS} onValueChange={v => set("tax_treatment", v)} /></label>
      <label className="text-fs-12 font-semibold">Kode barang pajak<input data-testid="variant-tax-item-code" className="field mt-1" maxLength={40} value={f.tax_item_code} onChange={e => set("tax_item_code", e.target.value)} placeholder="mis. kode barang di Coretax" /></label>
      <p className="text-fs-12 text-kn-text-2 sm:col-span-2">Disimpan untuk persiapan. PPN pesanan masih dihitung dari aturan pajak PT untuk semua barang — perlakuan per barang menunggu konfirmasi konsultan pajak.</p>
    </div>
    <label className="block text-xs font-semibold">Deskripsi<textarea data-testid="variant-description" className="field mt-1 min-h-24" value={f.description} onChange={e => set("description", e.target.value)} /></label>
    <footer className="flex justify-end gap-2"><button type="button" data-testid="variant-cancel" className="secondary-button" disabled={busy} onClick={onClose}>Batal</button><button data-testid="variant-save" type="submit" className="primary-button" disabled={busy}><Save size={14} />{busy ? "Menyimpan…" : "Simpan SKU"}</button></footer>
  </form></CatalogDialog>;
};