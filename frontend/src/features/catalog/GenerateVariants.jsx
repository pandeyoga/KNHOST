/**
 * Tambah varian: memilih warna dan grade yang dibuat, melihat kodenya, lalu membuat semuanya sekaligus.
 *
 * Warna yang belum ada di artikel ini ditambahkan di jendela yang sama ("Tambah warna lain", dari Pustaka Warna): dulu orang harus keluar,
 * membuka Ubah induk, menyimpan, lalu kembali ke sini. Pintunya tetap dua yang sudah ada: pilihan warna disimpan ke artikel
 * (`catalogApi.save`), lalu variannya dibuat (`catalogApi.generate`). Bila yang kedua gagal, warnanya sudah tercatat di artikel dan
 * menekan tombolnya lagi hanya melanjutkan pembuatannya. Bila artikelnya baru saja diubah orang lain (409), artikel terbarunya dimuat, warna
 * yang sudah dipilih digabungkan ke situ, dan tekanan berikutnya berhasil.
 */
import { useRef, useState } from "react";
import { Layers3, Plus } from "lucide-react";
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import FormModal from "../../components/FormModal";
import TitikWarna from "../../components/TitikWarna";
import { bentrokDari } from "../../utils/simpanUsang";
import { isMasked } from "../../utils/formatters";
import { parseMoney } from "../../utils/parseMoney";
import { ColorOptions } from "./AxisEditor";
import { catalogApi, catalogError } from "./catalogApi";
import { isIndukKodeBaru, kunciPilihan, pratinjauKodeVarian, varianMilik } from "./kodeProduk";
import PemasokVarian, { usePemasokVarian } from "./PemasokVarian";

export const GenerateVariants = ({ template: asli, bolehWarna = false, onClose, onDone }) => {
  const [template, setTemplate] = useState(asli);            // sesudah warna barunya tersimpan: artikel terbaru
  const [axes, setAxes] = useState(asli.axes || []);         // yang dicentang
  const [baruWarna, setBaruWarna] = useState([]);            // warna dari pustaka yang belum tersimpan di artikel
  const [pustaka, setPustaka] = useState(false);
  const [price, setPrice] = useState(asli.base_price || 0);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const jalan = useRef(false);
  const pemasok = usePemasokVarian(template);   // VP-1 — varian dibuat untuk satu pemasok
  const sumbu = (template.axes || []).map(a => (a.key === "color" ? { ...a, options: [...a.options, ...baruWarna] } : a));
  const count = axes.length ? axes.reduce((n, a) => n * a.options.length, 1) : 0;
  const toggle = (key, opt) => setAxes(axes.map(a => a.key !== key ? a : { ...a, options: a.options.some(o => o.code === opt.code) ? a.options.filter(o => o.code !== opt.code) : [...a.options, opt] }));
  const tambahWarna = c => {
    const opsi = { label: c.name, code: c.code, value: c.code, hex: c.hex || "" };
    if (sumbu.find(a => a.key === "color")?.options.some(o => o.code === c.code)) return;
    // Warna baru pertama: centang warna lama dilepas, karena yang mau dibuat sekarang adalah yang baru. Yang dicentang lagi sesudahnya ikut.
    const mulai = !baruWarna.length;
    setBaruWarna(x => [...x, opsi]);
    setAxes(x => x.map(a => a.key !== "color" ? a : { ...a, options: [...(mulai ? [] : a.options), opsi] }));
  };
  // UAT 24 Okt (audit UI tahap 2) — G4-18: kombinasi yang SKU-nya sudah ada di induk ini ditandai "sudah ada"
  // dan tidak dihitung (server melewatinya dengan kunci SKU yang sama: PREFIX-KODE-KODE).
  const skuOf = (r) => `${template.sku_prefix}-${Object.values(r).map(o => o.code).join("-")}`;
  const existing = new Set((template.variants || []).map(v => String(v.sku || "").toUpperCase()));
  // KODE (22 Des) — induk berkode baru: SKU tidak disusun dari kode pilihan; kombinasi yang sudah ada dikenali dari
  // pilihannya (sama dengan server), dan pratinjau memakai penyusun kode (nomor warna urut per artikel, akhiran grade
  // selalu ada termasuk A — P-14, 24 Des): KF-WV26000001-L-ABC-001-A, -002-A, -002-B.
  const baru = isIndukKodeBaru(template);
  const opsiOf = (r) => Object.fromEntries(Object.entries(r).map(([k, o]) => [k, o.code]));
  const pilihDulu = !!pemasok.kurang;   // pemasok belum dipilih: "sudah ada" tergantung pemasoknya, jadi belum ditulis apa pun
  const adaOpsi = new Map(pilihDulu ? [] : varianMilik(template, pemasok.pilihan.identitas).map(v => [kunciPilihan(v.variant_options), v.sku]));
  const isExisting = (r) => (baru ? adaOpsi.has(kunciPilihan(opsiOf(r))) : existing.has(skuOf(r).toUpperCase()));
  const susun = (ax) => { let r = [{}]; for (const a of ax) { r = r.flatMap(x => a.options.map(o => ({ ...x, [a.key]: o }))).slice(0, 201); } return r; };
  const rows = susun(axes);
  const existingCount = count > 0 && count <= 200 ? rows.filter(isExisting).length : 0;
  const kodeBaris = baru && count > 0 && count <= 200 ? (() => {
    const kode = pratinjauKodeVarian(template, rows.filter(r => !isExisting(r)).map(r => ({ warna: r.color?.code ?? "", grade: r.grade?.label || "A" })), pemasok.pilihan);
    let i = 0;
    return rows.map(r => (isExisting(r) ? adaOpsi.get(kunciPilihan(opsiOf(r))) : kode[i++]));
  })() : null;
  const newCount = count - existingCount;
  /** Artikel terbaru dimuat; pilihan orangnya dipertahankan, warna barunya tetap baru kecuali orang lain sudah menambahkannya. */
  const gabungkan = async (e) => {
    try {
      const kini = await catalogApi.detail(template.id), ada = new Set((kini.axes || []).find(a => a.key === "color")?.options.map(o => o.code));
      setTemplate(kini); setBaruWarna(x => x.filter(o => !ada.has(o.code)));
      setAxes(x => (kini.axes || []).map(a => { const lama = x.find(y => y.key === a.key); return lama ? { ...a, options: lama.options } : { ...a, options: a.options.slice(0, 1) }; }));
      return "Artikel ini baru saja diubah orang lain. Isi terbarunya sudah dimuat dan pilihan Anda sudah digabungkan. Periksa, lalu tekan sekali lagi.";
    } catch { return catalogError(e); }
  };
  const run = async () => {
    setError(pemasok.kurang);
    if (pemasok.kurang || jalan.current) return;
    jalan.current = true; setBusy(true);
    try {
      let kirim = axes;
      const dipakai = new Set((axes.find(a => a.key === "color")?.options || []).map(o => o.code)), tambahan = baruWarna.filter(o => dipakai.has(o.code));
      if (tambahan.length) {
        const saved = await catalogApi.save(template.id, { axes: template.axes.map(a => (a.key === "color" ? { ...a, options: [...a.options, ...tambahan] } : a)), dilihat: { axes: template.axes } });
        kirim = axes.map(a => { const ada = new Set(a.options.map(o => o.code)); return { ...a, options: (saved.axes || []).find(x => x.key === a.key).options.filter(o => ada.has(o.code)) }; });
        setTemplate(t => ({ ...t, axes: saved.axes, updated_at: saved.updated_at })); setAxes(kirim); setBaruWarna(x => x.filter(o => !dipakai.has(o.code)));
      }
      onDone(await catalogApi.generate(template.id, { axes: kirim, base_price: isMasked(price) ? undefined : parseMoney(price) || 0, ...pemasok.isi }));
    } catch (e) { setError(bentrokDari(e) ? await gabungkan(e) : catalogError(e)); } finally { jalan.current = false; setBusy(false); }
  };
  const adaWarna = bolehWarna && (template.axes || []).some(a => a.key === "color");
  const submitLabel = busy ? "Membuat…" : count > 0 && newCount === 0 ? "Semua kombinasi sudah ada" : pilihDulu ? "Buat kombinasi" : `Buat ${newCount} kombinasi baru`;
  return <FormModal open onClose={onClose} busy={busy} error={error} title="Tambah varian" subtitle={template.name} icon={Layers3} size="lg" testId="generate" onSubmit={run}
    submitLabel={submitLabel} submitDisabled={!count || count > 200 || newCount === 0} dirty={busy || baruWarna.length > 0 || undefined}>
    <div className="space-y-4">
      <PemasokVarian template={template} pemasok={pemasok} testId="generate-pemasok" />
      {sumbu.map(a => { const pilih = axes.find(x => x.key === a.key)?.options || [], semua = pilih.length === a.options.length; return (
        <fieldset key={a.key} className="min-w-0">
          <legend data-testid={`generate-label-${a.key}`} className="mb-2 flex w-full flex-wrap items-center gap-x-3 text-fs-13 font-semibold">{a.label}
            {a.options.length > 5 && <button type="button" className="link-button -my-0.5" data-testid={`generate-semua-${a.key}`} onClick={() => setAxes(axes.map(x => x.key === a.key ? { ...x, options: semua ? [] : [...a.options] } : x))}>{semua ? "Lepas semua" : "Pilih semua"}</button>}
          </legend>
          <div className="flex max-h-44 flex-wrap gap-2 overflow-y-auto">{a.options.map(o => { const selected = pilih.some(x => x.code === o.code); return <button type="button" key={o.code} data-testid={`generate-option-${a.key}-${o.code}`} aria-pressed={selected} onClick={() => toggle(a.key, o)}
            className={`inline-flex min-h-8 items-center gap-1.5 rounded-md border px-3 text-fs-12 font-medium max-sm:min-h-11 ${selected ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-[color:var(--kn-button-border)] bg-white text-kn-text"}`}>{a.key === "color" && o.hex && <TitikWarna hex={o.hex} nama={o.label} ukuran={12} />}{o.label}</button>; })}</div>
          {a.key === "color" && adaWarna && (pustaka
            ? <div className="mt-3 rounded-[10px] border border-kn-divider p-3" data-testid="generate-warna-baru"><p className="mb-2 text-fs-12 text-kn-text-2">Tekan warnanya satu per satu, lalu buat semuanya sekaligus.</p><ColorOptions selected={a.options} onSelect={tambahWarna} /></div>
            : <Button kecil icon={Plus} className="mt-2" testId="generate-tambah-warna" onClick={() => setPustaka(true)}>Tambah warna lain</Button>)}
        </fieldset>); })}
      <div className="flex flex-wrap items-end justify-between gap-3"><label className="field-label !mb-0">Harga jual dasar per {template.base_unit || "satuan"}<DecimalInput data-testid="generate-price" className="field mt-1" min={0} value={price} onChange={setPrice} /></label>
        <p data-testid="generate-count" className="font-semibold">{pilihDulu ? "Pilih pemasoknya dulu" : count > 200 ? `${count} kombinasi` : `${newCount} kombinasi baru`}{existingCount > 0 && <span data-testid="generate-existing-count" className="ml-1 text-fs-12 font-normal text-kn-text-2">· {existingCount} sudah ada</span>}</p></div>
      {count > 200 && <p data-testid="generate-limit" className="text-fs-13 text-kn-danger-text">Maksimal 200 kombinasi per proses. Persempit pilihan.</p>}
      {baru && <p data-testid="generate-kode-note" className="text-fs-12 text-kn-text-2">Kode varian dibuat otomatis dari kode artikel <span>{template.sku_prefix}</span>: tiap warna mendapat nomor urut (…-001, …-002), lalu akhiran grade (…-001-A, …-001-B). Nomor pasti saat disimpan.</p>}
      {!pilihDulu && count > 0 && count <= 200 && <div className="max-h-56 divide-y divide-[color:var(--kn-row)] overflow-y-auto rounded-[10px] border border-kn-divider px-3">{rows.map((r, i) => { const dup = isExisting(r); return <div data-testid={`generate-preview-${i}`} data-existing={dup ? "1" : undefined} key={i} className={`flex flex-wrap justify-between gap-2 py-2 text-fs-12 ${dup ? "text-kn-text-2" : ""}`}><span>{Object.values(r).map(o => o.label).join(" · ")}{dup && <span className="ml-1.5 rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-text-2">sudah ada</span>}</span><span data-testid={`generate-preview-sku-${i}`} className="text-kn-text-2">{kodeBaris ? kodeBaris[i] : skuOf(r)}</span></div>; })}</div>}
    </div>
  </FormModal>;
};
