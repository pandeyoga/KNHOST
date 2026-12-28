import { useEffect, useMemo, useRef, useState } from "react";
import { variantLabel } from "../../utils/variants";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { Layers3, Pencil } from "lucide-react";
import FormModal from "../../components/FormModal";
import { Bagian } from "../../components/Kotak";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { isianBerubah } from "../../utils/simpanUsang";
import { catalogApi, catalogError } from "./catalogApi";
import HargaPokok from "./HargaPokok";
import GantiHargaBarang from "../sales/GantiHargaBarang";
import { formatCurrency } from "../../utils/formatters";
import PilihBagian, { usePilihBagian } from "./etalase/PilihBagian";
import { isIndukKodeBaru, kunciPilihan, pratinjauKodeVarian, varianMilik } from "./kodeProduk";
import PemasokVarian, { usePemasokVarian } from "./PemasokVarian";
const TAX_TREATMENTS = [{ value: "kena", label: "Kena PPN" }, { value: "dibebaskan", label: "Dibebaskan" }, { value: "tidak_dipungut", label: "Tidak dipungut" }];
export const VariantEditor = ({ product, template, onClose, onSaved, bolehSorot = false, bagian = "", permissions }) => {
  const isiDari = (product) => ({ name: product?.name || template.name, sku: product?.sku || "", ...(product?.id ? {} : { price: template.base_price ?? 0 }), description: product?.description || template.description || "", status: product?.status || "active", source_name: product?.source_name || "", source_color: product?.source_color || "",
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
  // Dibuka dari "Isi harga" atau dari layar yang tertahan harga pokoknya: langsung ke isian itu, bukan ke isian pertama.
  useEffect(() => {
    const tuju = { harga: product ? "variant-ganti-harga" : "variant-price", hpp: "hpp-perkiraan" }[bagian];
    if (!tuju) return undefined;
    const t = setTimeout(() => { const el = document.querySelector(`[data-testid="${tuju}"]`) || document.querySelector('[data-testid="variant-price"], [data-testid="variant-ganti-harga"]'); el?.scrollIntoView?.({ block: "center" }); el?.focus?.({ preventScroll: true }); }, bagian === "hpp" ? 700 : 120);
    return () => clearTimeout(t);
  }, [bagian]); // eslint-disable-line react-hooks/exhaustive-deps
  const jalan = useRef(false), dibuat = useRef(null);   // `dibuat`: SKU sudah lahir tetapi langkah sesudahnya gagal; menekan Simpan lagi mengirim yang dibetulkan sejak itu, bukan SKU kedua
  const [lahirSku, setLahirSku] = useState("");
  const save = async () => {
    if (jalan.current) return;
    setError(""); usang.lupakan();
    if (!String(f.name || "").trim() || (!kodeOtomatis && !product && !String(f.sku || "").trim())) { setError(kodeOtomatis || product ? "Nama varian wajib diisi." : "Kode SKU dan nama varian wajib diisi."); return; }
    if (pemasok.kurang) { setError(pemasok.kurang); return; }
    const { price: _harga, ...tanpaHarga } = f;   // A13 — harga SKU yang sudah ada tidak dikirim dari sini
    const ubah = product?.id ? usang.susun({ ...tanpaHarga, ...(kira === undefined ? {} : { hpp_perkiraan: kira }) }) : null;
    jalan.current = true; setBusy(true);
    try {
      let body = { ...f, ...(kira === undefined ? {} : { hpp_perkiraan: kira }) };
      if (kodeOtomatis) delete body.sku;
      if (!product?.id) body = { ...body, template_id: template.id, variant_options: options, variant_attrs: {}, fabric_type: template.fabric_type, stage: template.stage, base_unit: template.base_unit, gramasi: template.gramasi, lebar: template.lebar, category: template.category, yarn_count: template.yarn_count || "", yarn_count_system: template.yarn_count_system || "", line_code: template.line_code || "", exclusivity: template.exclusivity || "umum", owner_sales_ids: template.owner_sales_ids || [], ...pemasok.isi };
      const lahir = dibuat.current;
      let saved = product;
      if (ubah) { if (ubah.ada) saved = await catalogApi.product(product.id, ubah.isi, ubah.dilihat); }
      else if (!lahir) saved = await catalogApi.product(null, body);
      else {
        const { sku: _tetap, ...kini } = f, susulan = isianBerubah(kini, lahir.f, lahir.dok);
        saved = susulan.ada ? await catalogApi.product(lahir.dok.id, susulan.isi, susulan.dilihat) : lahir.dok;
      }
      if (!product?.id) { const { sku: _tetap, ...terkirim } = f; dibuat.current = { dok: saved.product || saved, f: terkirim }; setLahirSku(dibuat.current.dok.sku || f.name); }
      // G4-29 — form buat = form ubah: sorotan juga bisa diatur saat SKU baru dibuat.
      const pid = product?.id || saved?.id || saved?.product?.id;
      if (pid) await sorotan.simpan(pid);
      onSaved(pid);
    } catch (e) { if (!usang.tangkap(e)) setError(catalogError(e)); } finally { jalan.current = false; setBusy(false); }
  };
  const lbl = "field-label";
  return <FormModal open onClose={onClose} busy={busy} error={error} usang={usang} size="lg" icon={product ? Pencil : Layers3} testId="variant" submitTestId="variant-save" onSubmit={save} submitLabel={busy ? "Menyimpan…" : "Simpan SKU"}
    title={product ? "Ubah SKU" : "SKU baru"} subtitle={product ? `${product.sku}${variantLabel(product) ? `, ${variantLabel(product)}` : ""}` : template.name}>
    <div className="space-y-3">
      <Bagian judul="Nama dan pilihan">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{[...(kodeOtomatis ? [] : [["sku", "Kode SKU *"]]), ["name", "Nama varian *"]].map(([k, l]) => <label key={k} className={lbl}>{l}<input data-testid={`variant-${k}`} className="field mt-1" value={f[k]} required disabled={k === "sku" && !!product} onChange={e => set(k, e.target.value)} /></label>)}
          {kodeOtomatis && <div className={lbl} data-testid="variant-kode-otomatis">Kode SKU (otomatis)<p className="field mt-1 bg-kn-neutral-soft font-normal" data-testid="variant-kode-pratinjau">{kodePratinjau || "pilih warna dulu"}</p><span className="mt-1 block font-normal text-kn-text-2">Dibuat dari kode artikel {template.sku_prefix}: nomor warna urut, lalu akhiran grade (…-A, …-B). Nomor pasti saat disimpan.</span></div>}
          {!product && (template.axes || []).map(a => <label className={lbl} key={a.key}>{a.label} *<KNSelect data-testid={`variant-option-${a.key}`} disabled={!!lahirSku} className="field mt-1" value={options[a.key] || ""} options={a.options.map(o => ({ value: o.code, label: o.label }))} onValueChange={v => setOptions(p => ({ ...p, [a.key]: v }))} /></label>)}
        </div>
        {lahirSku && <p data-testid="variant-lahir" className="mt-2 text-fs-13 text-kn-warning-text">SKU {lahirSku} sudah dibuat. Yang Anda betulkan sekarang disimpan ke SKU itu.</p>}
        {!product && <div className="mt-3 empty:hidden"><PemasokVarian template={template} pemasok={pemasok} testId="variant-pemasok" /></div>}
        {product && <p data-testid="variant-identity" className="mt-2 text-fs-12 text-kn-text-2">{product.spec_id ? "Warna dan grade mengikuti spesifikasi R&D, jadi tidak diubah di sini." : "Warna dan grade membentuk kodenya, jadi tetap. Warna lain dibuat sebagai varian baru."}</p>}
      </Bagian>
      <Bagian judul="Harga dan status">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{product
          ? <div className={lbl}>Harga jual<p className="mt-1 flex min-h-9 flex-wrap items-center gap-2 text-fs-14 font-normal" data-testid="variant-price-tetap">{Number(product.price) > 0 ? `${formatCurrency(product.price)} per ${product.base_unit || template.base_unit || "satuan"}` : "Belum diisi"}
            <GantiHargaBarang productId={product.id} permissions={permissions} testId="variant-ganti-harga" onSaved={() => onSaved(product.id)} /></p></div>
          : <label className={lbl}>Harga jual per {template.base_unit || "satuan"}<div className="mt-1"><MoneyInput testId="variant-price" className="field" value={f.price} onChange={v => set("price", v)} /></div><span className="mt-1 block font-normal text-kn-text-2">Berlaku di semua PT. Sesudah SKU-nya dibuat, harganya diganti di Harga per PT.</span></label>}<label className={lbl}>Status<KNSelect data-testid="variant-status" className="field mt-1" value={f.status} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} onValueChange={v => set("status", v)} /></label></div>
        {product?.id && <div className="mt-3 empty:hidden"><HargaPokok productId={product.id} nilai={kira} onChange={setKira} onTerbaca={setKiraTerbaca} /></div>}
      </Bagian>
      <Bagian judul="Versi pemasok" ket="nama dan warna asal pabrik" testId="variant-supplier-alias">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className={lbl}>Nama versi pemasok<input data-testid="variant-source-name" className="field mt-1" value={f.source_name} onChange={e => set("source_name", e.target.value)} placeholder="Contoh: RAYON MILANO 3876" /></label>
          <label className={lbl}>Warna versi pemasok<input data-testid="variant-source-color" className="field mt-1" value={f.source_color} onChange={e => set("source_color", e.target.value)} placeholder="Contoh: 45 / Dusty Pink" /></label>
        </div>
        <p className="mt-2 text-fs-12 text-kn-text-2">Nama untuk pemasok tertentu diatur di Master Pembelian, Barang Pemasok. Isian ini dipakai bila di sana belum ada.</p>
      </Bagian>
      <Bagian judul="Tampilan dan keterangan">
        <PilihBagian sorotan={sorotan} />
        <label className={`${lbl} mt-3 first:mt-0`}>Keterangan untuk pelanggan<textarea data-testid="variant-description" className="textarea mt-1" value={f.description} onChange={e => set("description", e.target.value)} /></label>
      </Bagian>
      <Bagian judul="Pajak barang" ket="belum dipakai dalam perhitungan" testId="variant-tax">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className={lbl}>Perlakuan PPN<KNSelect data-testid="variant-tax-treatment" className="field mt-1" value={f.tax_treatment} options={TAX_TREATMENTS} onValueChange={v => set("tax_treatment", v)} /></label>
          <label className={lbl}>Kode barang pajak<input data-testid="variant-tax-item-code" className="field mt-1" maxLength={40} value={f.tax_item_code} onChange={e => set("tax_item_code", e.target.value)} placeholder="Contoh: kode barang di Coretax" /></label>
        </div>
        <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="variant-tax-unused">Disimpan untuk persiapan. PPN pesanan masih dihitung dari aturan pajak PT untuk semua barang.</p>
      </Bagian>
    </div>
  </FormModal>;
};
