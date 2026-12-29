import { useEffect, useRef, useState } from "react";
import { Layers3, Lock, Save } from "lucide-react";
import { AxisEditor, presetAxes } from "./AxisEditor";
import CatatanPendaftaran from "./CatatanPendaftaran";
import { catalogApi, catalogError } from "./catalogApi";
import { ASAL_PILIHAN, SUMBU_KODE_BARU, asalLabel, isIndukKodeBaru, kodeApi, labelPemasokKode, pemasokDiVarian } from "./kodeProduk";
import { canSeeSupplier } from "../../config/roles";
import KNSelect from "../../components/KNSelect";
import DecimalInput from "../../components/DecimalInput";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import BaseFabricPicker from "../../components/BaseFabricPicker";
import FormModal from "../../components/FormModal";
import FormSection from "../../components/FormSection";
import useDomainEnums from "../../hooks/useDomainEnums";
import useCatalogMasters from "../../hooks/useCatalogMasters";
import { parseDecimal } from "../../utils/decimalInput";

/** Ringkasan sumbu varian untuk bagian terlipat & kaki form: "Asal (3) × Warna (5) · 15 kombinasi". */
export function axesSummary(axes) {
  const list = (axes || []).filter((a) => a && a.label);
  if (!list.length) return "Belum ada atribut, produk satu varian";
  const combos = list.reduce((n, a) => n * Math.max(1, (a.options || []).length), 1);
  const empty = list.filter((a) => !(a.options || []).length).length;
  return `${list.map((a) => `${a.label} (${(a.options || []).length})`).join(" × ")} · ${combos.toLocaleString("id-ID")} kombinasi`
    + (empty ? ` · ${empty} atribut belum berpilihan` : "");
}

/**
 * FamilyForm — Induk produk baru / Ubah induk produk.
 *
 * Fase 4 · R4 (L-10) — dulu satu dinding isian ±1.600 px (dialog Radix) dengan semua sumbu varian terbuka. Kini
 * `FormModal` (kepala & kaki TETAP, layar penuh 1 kolom di HP) + `FormSection` bernomor: 1 Identitas · 2 Bahan &
 * satuan · 3 Deskripsi & kain dasar · 4 Atribut & pilihan varian (TERLIPAT, dengan ringkasan). Melipat hanya
 * menyembunyikan tampilan — isian tetap terpasang (keputusan pemilik: form tidak diringkas). Kaki = ringkasan
 * kombinasi + Batal/Simpan yang selalu terlihat. Galat validasi membuka bagian yang bermasalah.
 *
 * KODE (22 Des, spec kode produk baru §5.2, R-14) — induk BARU selalu berkode `KF-WV26000001-L-ABC`: isian PT pendaftar,
 * kategori, asal (Lokal/Impor), dan pemasok (hanya untuk pemegang "Lihat pemasok barang"; sales tidak melihatnya) +
 * pratinjau kode dari server (`kode-pratinjau`, tanpa mengonsumsi nomor; isian kurang tampil sebagai daftar). Kode tidak
 * bisa diketik. Sumbu hanya Warna & Grade. Induk berkode baru yang sudah ada: kode & identitasnya tampil terkunci beserta
 * alasannya (server menolak 409 `IDENTITAS_KODE_TERKUNCI`). Induk format lama: isian prefix SKU seperti dulu.
 */
export const FamilyForm = ({ template, onClose, onSaved, axisConfig = null, currentUser = null, bagian = "" }) => {
  const { options, fieldRules, fieldLabels } = useDomainEnums();
  const isiDari = (t) => ({ name: t?.name || "", category: t?.category || "", fabric_type: t?.fabric_type || "woven", stage: t?.stage || "finished", motif: t?.motif || "Polos", base_unit: t?.base_unit || "meter", base_price: t?.base_price ?? "", gramasi: t?.gramasi ?? "", lebar: t?.lebar ?? "", yard_per_kg: t?.yard_per_kg || "", yarn_count: t?.yarn_count || "", yarn_count_system: t?.yarn_count_system || "", description: t?.description || "", sku_prefix: t?.sku_prefix || "", base_fabric_template_id: t?.base_fabric_template_id || "", base_fabric_name: t?.base_fabric_name || "" });
  const [f, setF] = useState(() => isiDari(template));
  // G2-E (O11-2) — kain dasar pengganti terdaftar (mis. greige pengganti bila greige utama habis): [{template_id, name}].
  const altDari = (t) => (t?.base_fabric_alts || []).map(a => ({ template_id: a.template_id, name: a.name || "Induk tanpa nama" }));
  const [alts, setAlts] = useState(() => altDari(template));
  const locked = (template?.variant_count || 0) > 0;
  const masters = useCatalogMasters({ current: { category: f.category, motif: f.motif, base_unit: f.base_unit } });
  // KODE — induk baru selalu berkode baru; induk berkode baru yang sudah ada → identitas kode terkunci.
  const buat = !template;
  const kodeBaru = buat || isIndukKodeBaru(template);
  const bolehPemasok = canSeeSupplier(currentUser);
  const [kode, setKode] = useState({ pt: "", asal: "", supplier_id: "" });
  const [ptList, setPtList] = useState([]);
  const [pratinjau, setPratinjau] = useState(null);
  const urut = useRef(0);
  const [tanpaPemasok, setTanpaPemasok] = useState(false);   // VP-1 — jawaban server: artikel PT ini tidak memuat pemasok
  // KODE P-10 — pemilih pemasok induk baru: pemasok SEMUA PT yang boleh dibaca, satu baris per identitas (salinan pemasok
  // grup → wakil di buku PT pendaftar). Barang buatan sendiri KF bisa memilih "Kanda Fabric" dari sesi KF.
  const [pemasokInduk, setPemasokInduk] = useState([]);
  const identitasId = useRef(new Map());   // id baris → identitas (dari semua muatan) untuk mempertahankan pilihan
  useEffect(() => {
    if (!buat || !bolehPemasok) return undefined;
    let live = true;
    kodeApi.pemasokPerIdentitas(kode.pt).then(rows => {
      if (!live) return;
      rows.forEach(r => { if (r.identitas) identitasId.current.set(r.id, r.identitas); });
      setPemasokInduk(rows);
      // PT pendaftar berganti → wakil salinan pemasok grup bisa berganti; pilihan tetap identitas yang sama.
      setKode(k => {
        if (!k.supplier_id || rows.some(r => r.id === k.supplier_id)) return k;
        const ident = identitasId.current.get(k.supplier_id);
        const ganti = ident && rows.find(r => r.identitas === ident);
        return ganti ? { ...k, supplier_id: ganti.id } : k;
      });
    }).catch(() => { if (live) setPemasokInduk([]); });
    return () => { live = false; };
  }, [buat, bolehPemasok, kode.pt]);
  const pemasokOptions = pemasokInduk.filter(s => (s.status || "active") === "active").map(s => ({ value: s.id, label: labelPemasokKode(s) }));
  const axesDari = (t) => (t.axes || []).map(a => ({ ...a, options: a.options.map(o => ({ ...o, locked })) }));
  const [axes, setAxes] = useState(template ? axesDari(template) : presetAxes(axisConfig).filter(a => SUMBU_KODE_BARU.includes(a.key)));
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const setK = (k, v) => setKode(p => ({ ...p, [k]: v }));
  // PT yang boleh dioperasikan akun ini (server menolak PT di luar penugasan); bawaan = PT aktif.
  useEffect(() => {
    if (!kodeBaru) return undefined;
    let live = true;
    kodeApi.konteksPt().then(c => {
      if (!live) return;
      const ents = (c?.entities || []).filter(e => (e.status || "active") === "active");
      setPtList(ents);
      if (buat) setKode(k => (k.pt ? k : { ...k, pt: ents.some(e => e.id === c?.active_entity_id) ? c.active_entity_id : ents.length === 1 ? ents[0].id : "" }));
    }).catch(() => { if (live) setPtList([]); });
    return () => { live = false; };
  }, [kodeBaru, buat]);
  // Pratinjau kode artikel (tidak mengonsumsi nomor) setiap isian pembentuk kode berubah.
  useEffect(() => {
    if (!buat) return undefined;
    const n = ++urut.current;
    const t = setTimeout(() => {
      kodeApi.pratinjau({ pt: kode.pt, kategori: f.category, ...(tanpaPemasok ? {} : { asal: kode.asal, supplier_id: bolehPemasok ? kode.supplier_id : "" }) })
        .then(d => { if (n === urut.current) { setPratinjau(d); setTanpaPemasok(!!d?.pemasok_varian); } })
        .catch(e => { if (n === urut.current) setPratinjau({ galat: catalogError(e) }); });
    }, 250);
    return () => clearTimeout(t);
  }, [buat, kode.pt, kode.asal, kode.supplier_id, f.category, bolehPemasok, tanpaPemasok]);
  const [axesOpen, setAxesOpen] = useState(false);
  const [extraOpen, setExtraOpen] = useState(!!(bagian === "deskripsi" || template?.description || template?.catatan_kerja || template?.base_fabric_template_id || (template?.base_fabric_alts || []).length));
  const set = (k, v) => setF(p => ({ ...p, [k]: v }));
  // PRODUK-1 — dibuka dari "Isi harga", "Isi" (gramasi, lebar), atau "Tulis keterangan": langsung ke isian itu.
  useEffect(() => {
    const tuju = { harga: "family-base_price", bahan: f.stage === "yarn" ? "family-yarn-count" : Number(f.gramasi) > 0 && Number(f.lebar) > 0 ? "family-base_price" : Number(f.gramasi) > 0 ? "family-lebar" : "family-gramasi", deskripsi: "family-description" }[bagian];
    if (!tuju) return undefined;
    const t = setTimeout(() => { const el = document.querySelector(`[data-testid="${tuju}"]`); el?.scrollIntoView?.({ block: "center" }); el?.focus?.({ preventScroll: true }); }, 120);
    return () => clearTimeout(t);
  }, [bagian]);   // eslint-disable-line react-hooks/exhaustive-deps
  const badan = ({ f, alts, axes }) => {
    const { sku_prefix, category, ...isi } = f;
    const dasar = { ...isi, base_fabric_alt_template_ids: alts.map(a => a.template_id), axes: axes.map(a => ({ ...a, options: a.options.map(({ locked, ...o }) => o) })) };
    // KODE — induk baru: kode dibuat server (tidak mengirim sku_prefix). Induk berkode baru: PT/kategori/asal/pemasok
    // terkunci → tidak dikirim. Induk format lama: perilaku lama (prefix & kategori ikut).
    return buat ? { ...dasar, category, pt_pendaftar: kode.pt, ...(tanpaPemasok ? {} : { asal: kode.asal, supplier_id: kode.supplier_id }) }
      : kodeBaru ? dasar : { ...dasar, category, sku_prefix };
  };
  // P1-C — hanya isian yang diubah yang dikirim; yang sudah diganti orang lain sejak dibuka ditolak server.
  const usang = useSimpanUsang(template, { isiDari: t => ({ f: isiDari(t), alts: altDari(t), axes: axesDari(t) }), badan, terapkan: (_, terkini) => {
    const baru = isiDari(usang.acuan());
    setF(p => ({ ...p, ...Object.fromEntries(Object.keys(terkini).filter(k => k in baru).map(k => [k, baru[k]])) }));
    if ("axes" in terkini) setAxes(axesDari(usang.acuan()));
  } });
  const jalan = useRef(false);
  const submit = async e => {
    e?.preventDefault?.();
    if (jalan.current) return;
    setError(""); usang.lupakan();
    if (!f.name.trim()) { setError("Nama induk wajib diisi."); return; }
    if (!f.category) { setError("Pilih kategori dari Master Kategori."); return; }
    const missing = fieldRules(f.stage, f.fabric_type).required.filter(k => !f[k] || (["gramasi", "lebar"].includes(k) && !(parseDecimal(f[k]) > 0)));
    if (missing.length) { setError(`Lengkapi ${missing.map(k => fieldLabels[k] || k).join(", ")}.`); return; }
    if (axes.some(a => !a.options.length)) { setAxesOpen(true); setError(`Atribut ${axes.filter(a => !a.options.length).map(a => a.label).join(", ")} memerlukan minimal satu pilihan (atau hapus atributnya).`); return; }
    if (buat) {   // KODE — isian pembentuk kode artikel (server juga menolak 400 KODE_BELUM_LENGKAP)
      if (!kode.pt) { setError("Pilih PT pendaftar artikel."); return; }
      if (!tanpaPemasok && !kode.asal) { setError("Pilih asal barang: Lokal atau Impor."); return; }
      if (!tanpaPemasok && !bolehPemasok) { setError("Pemasok artikel hanya bisa dipilih pemegang izin “Lihat pemasok barang”. Minta pengguna yang berizin itu membuat produk ini."); return; }
      if (!tanpaPemasok && !kode.supplier_id) { setError("Pilih pemasok artikel."); return; }
    }
    const ubah = template?.id ? usang.susun({ f, alts, axes }) : null;
    if (ubah && !ubah.ada) { setError(BELUM_BERUBAH); return; }
    jalan.current = true; setBusy(true);
    try {
      const res = await catalogApi.save(template?.id, ubah ? { ...ubah.isi, dilihat: ubah.dilihat } : badan({ f, alts, axes })); onSaved(res.id);
    }
    catch (e) { if (!usang.tangkap(e)) setError(catalogError(e)); } finally { jalan.current = false; setBusy(false); }
  };
  const summary = axesSummary(axes);
  const extraSummary = [f.description ? "keterangan terisi" : "tanpa keterangan", f.base_fabric_name ? `kain dasar ${f.base_fabric_name}` : "tanpa kain dasar", alts.length ? `${alts.length} pengganti` : ""].filter(Boolean).join(" · ");
  const lbl = "space-y-1 text-fs-12 font-semibold";
  return <FormModal open onClose={onClose} busy={busy} error={error} usang={usang} size="lg" icon={Layers3} testId="family-form-dialog"
    title={template ? "Ubah induk produk" : "Induk produk baru"}
    subtitle={locked ? "SKU sudah terbentuk. Tahap, jenis kain, satuan & struktur atribut terkunci; pilihan baru masih bisa ditambah." : buat ? `Isi identitas & kode artikel (${tanpaPemasok ? "PT, kategori" : "PT, kategori, asal, pemasok"}), bahan, lalu atribut varian (bagian 4).` : "Isi identitas & bahan, lalu atur atribut varian (bagian 4)."}
    onSubmit={submit}
    footer={<div className="flex flex-wrap items-center justify-between gap-2">
      <p data-testid="family-form-summary" className="min-w-0 text-fs-12 text-kn-text-2"><b className="text-kn-text">{f.name.trim() || "Induk baru"}</b> · {summary}</p>
      <div className="ml-auto flex gap-2"><button type="button" data-testid="family-cancel" className="secondary-button" onClick={onClose} disabled={busy}>Batal</button><button data-testid="family-save" type="submit" className="primary-button" disabled={busy}><Save size={14} />{busy ? "Menyimpan…" : "Simpan induk"}</button></div>
    </div>}>
    <div className="space-y-3" data-testid="family-form">
      <FormSection number={1} title="Identitas produk" required testId="family-sec-identity">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {[["name", "Nama produk *"], ...(kodeBaru ? [] : [["sku_prefix", "Prefix SKU (huruf/angka, kosong = otomatis dari nama)"]])].map(([k, l]) => <label key={k} className={lbl}>{l}<input data-testid={`family-${k}`} className="field" value={f[k]} onChange={e => set(k, k === "sku_prefix" ? e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, "") : e.target.value)} required={k === "name"} /></label>)}
          {[["category", "Kategori (Master Kategori) *", [{ value: "", label: "— pilih kategori —" }, ...masters.categoryOptions]], ["motif", "Motif (dari Master Desain / motif terpakai)", masters.motifOptions]].map(([k, l, opts]) => <label key={k} className={lbl}>{l}<KNSelect data-testid={`family-${k}`} className="field" searchable value={f[k]} options={opts} disabled={k === "category" && kodeBaru && !buat} onValueChange={v => set(k, v)} /></label>)}
          {buat && <>
            <label className={lbl}>PT pendaftar artikel *<KNSelect data-testid="family-pt" className="field" value={kode.pt} placeholder="— pilih PT —"
              options={ptList.map(e => ({ value: e.id, label: `${e.short_name || e.name}${e.kode_produk ? ` (${e.kode_produk})` : ", kode produk PT belum diisi"}` }))} onValueChange={v => setK("pt", v)} /></label>
            {!tanpaPemasok && <label className={lbl}>Asal barang *<KNSelect data-testid="family-asal" className="field" value={kode.asal} placeholder="— Lokal / Impor —" options={ASAL_PILIHAN} onValueChange={v => setK("asal", v)} /></label>}
            {tanpaPemasok
              ? <p data-testid="family-supplier-di-varian" className="self-end text-fs-12 text-kn-text-2">Pemasok dipilih saat membuat variannya. Kain yang sama dari pemasok lain ditambahkan sebagai varian di artikel ini, bukan artikel baru.</p>
              : bolehPemasok
              ? <label className={`${lbl} sm:col-span-2`}>Pemasok artikel *<KNSelect data-testid="family-supplier" className="field" searchable value={kode.supplier_id} placeholder="— pilih pemasok —"
                  options={pemasokOptions} onValueChange={v => setK("supplier_id", v)} />
                  <span data-testid="family-supplier-hint" className="block font-normal text-kn-text-2">Barang yang sama dari pemasok lain dibuat sebagai induk (artikel) terpisah. Produksi sendiri memakai pemasok PT sendiri (mis. Kanda Fabric, satu kode bersama di semua PT); barang hasil makloon memakai pemasok tertaut mitra makloon langkah terakhir.</span></label>
              : <p data-testid="family-supplier-hidden" className="text-fs-12 text-kn-text-2 sm:col-span-2">Pemasok artikel hanya bisa dipilih pemegang izin “Lihat pemasok barang”.</p>}
          </>}
        </div>
        {buat && <KodePratinjau data={pratinjau} />}
        {template && kodeBaru && <KodeTerkunci template={template} ptList={ptList} bolehPemasok={bolehPemasok} />}
        {template && !kodeBaru && <p data-testid="family-kode-lama" className="mt-2 text-fs-12 text-kn-text-2">Induk ini masih berkode format lama. Kode baru (mis. KF-WV26000001-L-ABC) diberikan lewat alat ganti kode produk, bukan diketik di sini.</p>}
      </FormSection>
      <FormSection number={2} title="Bahan & satuan" testId="family-sec-material"
        subtitle={locked ? "Tahap, jenis kain & satuan terkunci karena SKU sudah terbentuk." : ""}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {[["stage", "Tahap bahan", options("stage")], ["fabric_type", "Jenis kain", options("fabric_type")], ["base_unit", "Satuan dasar (Master Satuan)", masters.unitOptions]].map(([k, l, opts]) => <label key={k} className={lbl}>{l}<KNSelect data-testid={`family-${k}`} className="field" searchable value={f[k]} options={opts} disabled={locked} onValueChange={v => set(k, v)} /></label>)}
          {[["base_price", "Harga dasar / satuan"], ["gramasi", "Gramasi (gsm)"], ["lebar", "Lebar dasar (meter)"]].map(([k, l]) => <label key={k} className={lbl}>{l}<DecimalInput data-testid={`family-${k}`} className="field" min={0} value={f[k]} onChange={v => set(k, v)} />
            {k === "base_price" && locked && <span className="mt-1 block font-normal text-kn-text-2" data-testid="family-base-price-ket">Hanya untuk SKU yang dibuat berikutnya. Harga SKU yang sudah ada diganti di Harga per PT.</span>}</label>)}
          {/* G5-D (O12-3) — angka "yard per kg" yang biasa dipakai MD untuk estimasi makloon benang (kg) → kain (yard). */}
          {f.stage !== "yarn" && <label className={lbl}>Yard per kg <span className="font-normal text-kn-text-2">(opsional, estimasi makloon)</span><DecimalInput data-testid="family-yard_per_kg" className="field" min={0} value={f.yard_per_kg} onChange={v => set("yard_per_kg", v)} /></label>}
          {f.stage === "yarn" && <><label className={lbl}>Nomor benang<input data-testid="family-yarn-count" className="field" value={f.yarn_count} onChange={e => set("yarn_count", e.target.value)} /></label><label className={lbl}>Sistem nomor benang<KNSelect data-testid="family-yarn-system" className="field" value={f.yarn_count_system} options={options("yarn_count_system")} onValueChange={v => set("yarn_count_system", v)} /></label></>}
        </div>
      </FormSection>
      <FormSection number={3} title="Keterangan & kain dasar" subtitle="opsional" collapsible open={extraOpen} onToggle={setExtraOpen}
        summary={extraSummary} testId="family-sec-extra">
        <div className="space-y-3">
          <label className={`block ${lbl}`}>Keterangan untuk pelanggan<textarea data-testid="family-description" className="field min-h-20" value={f.description} onChange={e => set("description", e.target.value)} /></label>
          {template?.catatan_kerja && <CatatanPendaftaran teks={template.catatan_kerja} testId="family-catatan" />}
          <div className={lbl}><span>Kain dasar dari master data <span className="font-normal text-kn-text-2">(mis. kain polos woven yang menjadi bahan printing; kosong = tidak ada)</span></span>
            <BaseFabricPicker testId="family-base-fabric" value={f.base_fabric_template_id} valueName={f.base_fabric_name} excludeId={template?.id || ""} onChange={tpl => setF(p => ({ ...p, base_fabric_template_id: tpl?.id || "", base_fabric_name: tpl?.name || "" }))} /></div>
          <div className={lbl} data-testid="family-base-fabric-alts"><span>Kain dasar pengganti <span className="font-normal text-kn-text-2">(opsional, induk lain yang sah menjadi bahan artikel ini, mis. greige pengganti bila greige utama habis)</span></span>
            {alts.length > 0 && <ul className="flex flex-wrap gap-1.5">{alts.map(a => <li key={a.template_id} className="flex items-center gap-1 rounded border border-kn-divider px-2 py-0.5 font-normal" data-testid={`family-base-fabric-alt-${a.template_id}`}>{a.name}
              <button type="button" className="link-button" aria-label={`Hapus pengganti ${a.name}`} data-testid={`family-base-fabric-alt-remove-${a.template_id}`} onClick={() => setAlts(xs => xs.filter(x => x.template_id !== a.template_id))}>Hapus</button></li>)}</ul>}
            <BaseFabricPicker testId="family-base-fabric-alt-add" value="" valueName="" excludeId={template?.id || ""} onChange={tpl => { if (tpl?.id && tpl.id !== f.base_fabric_template_id) setAlts(xs => xs.some(x => x.template_id === tpl.id) ? xs : [...xs, { template_id: tpl.id, name: tpl.name }]); }} /></div>
        </div>
      </FormSection>
      <FormSection number={4} title="Atribut & pilihan varian" collapsible open={axesOpen} onToggle={setAxesOpen}
        summary={summary} testId="family-sec-axes">
        <AxisEditor axes={axes} onChange={setAxes} structuralLocked={locked} axisConfig={axisConfig} embedded onlyKeys={kodeBaru ? SUMBU_KODE_BARU : null} />
      </FormSection>
    </div>
  </FormModal>;
};

/** Pratinjau kode artikel induk baru dari server — atau daftar isian yang masih kurang (urut segmen kode). */
function KodePratinjau({ data }) {
  const box = "mt-3 rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5 text-fs-12";
  if (!data) return <div data-testid="family-kode-preview" className={box}>Memeriksa kode artikel…</div>;
  if (data.galat) return <div data-testid="family-kode-preview" role="alert" className={`${box} text-kn-danger-text`}>Pratinjau kode gagal dimuat: {data.galat}</div>;
  return <div data-testid="family-kode-preview" className={box}>
    <p className="text-fs-12 font-semibold text-kn-text-2">Kode artikel, dibuat otomatis saat disimpan</p>
    {data.lengkap ? <>
      <code data-testid="family-kode-value" className="mt-1 block text-fs-14 font-bold text-kn-text">{data.kode}</code>
      {data.pemasok_varian
        ? <p className="mt-1 text-kn-text-2">Kode variannya ditambah asal, pemasok, nomor warna, dan mutu, misalnya <span>{data.kode}-L-ABC-001-A</span>. Nomor urut dipastikan saat disimpan.</p>
        : <p className="mt-1 text-kn-text-2">Varian: <span>{data.kode}-001-A</span>, <span>-001-B</span>, <span>-002-A</span> …, nomor urut per warna, lalu akhiran grade (termasuk A). Nomor urut dipastikan saat disimpan. Bisa bergeser bila ada yang menyimpan induk lebih dulu.</p>}
    </> : <>
      <p className="mt-1 font-semibold text-kn-warning-text">Kode belum bisa dibuat, lengkapi dulu:</p>
      <ul data-testid="family-kode-kurang" className="mt-1 list-disc space-y-0.5 pl-4 text-kn-warning-text">
        {(data.kurang || []).map((k, i) => <li key={`${k.bagian}-${i}`} data-testid={`family-kode-kurang-${k.bagian}`}>{k.pesan}</li>)}
      </ul>
    </>}
  </div>;
}

/** Induk berkode baru yang sudah ada: kode & isian pembentuknya tidak bisa diubah (alasan ditulis). */
function KodeTerkunci({ template, ptList, bolehPemasok }) {
  const pt = ptList.find(e => e.id === template.pt_pendaftar);
  const isi = [["PT", pt ? `${pt.short_name || pt.name}${pt.kode_produk ? ` (${pt.kode_produk})` : ""}` : "—"], ["Kategori", template.category || "—"],
    ...(template.origin ? [["Asal", asalLabel(template.origin)]] : []), ...(bolehPemasok && template.supplier ? [["Pemasok", template.supplier]] : []),
    ...((template.pemasok || []).length ? [["Pemasok", template.pemasok.map(p => p.nama).join(", ")]] : [])];
  return <div data-testid="family-kode-terkunci" className="mt-3 flex items-start gap-2 rounded-md bg-kn-warning-soft p-2.5 text-fs-12">
    <Lock size={13} className="mt-0.5 shrink-0 text-kn-warning-text" aria-hidden="true" />
    <div className="min-w-0">
      <p className="font-bold text-kn-text">Kode artikel <code data-testid="family-kode-value">{template.sku_prefix}</code> terkunci</p>
      <p className="text-kn-text-2">{isi.map(([k, v]) => `${k}: ${v}`).join(" · ")}</p>
      <p data-testid="family-kode-terkunci-alasan" className="mt-0.5 text-kn-warning-text">{pemasokDiVarian(template)
        ? "PT pendaftar dan kategori membentuk kode artikel, jadi tidak bisa diubah sesudah induk dibuat. Asal dan pemasok ada di variannya."
        : "PT pendaftar, kategori, asal, dan pemasok membentuk kode artikel, jadi tidak bisa diubah sesudah induk dibuat. Barang dari pemasok lain dibuat sebagai induk baru."}</p>
    </div>
  </div>;
}
