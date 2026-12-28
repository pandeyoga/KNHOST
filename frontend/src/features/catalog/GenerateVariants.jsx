import { useState } from "react";
import { Layers3 } from "lucide-react";
import { CatalogDialog } from "./CatalogDialog";
import { catalogApi, catalogError } from "./catalogApi";
import DecimalInput from "../../components/DecimalInput";
import { isMasked } from "../../utils/formatters";
import { isIndukKodeBaru, kunciPilihan, pratinjauKodeVarian, varianMilik } from "./kodeProduk";
import PemasokVarian, { usePemasokVarian } from "./PemasokVarian";
import { parseMoney } from "../../utils/parseMoney";

export const GenerateVariants = ({ template, onClose, onDone }) => {
  const [axes, setAxes] = useState(template.axes || []);
  const [price, setPrice] = useState(template.base_price || 0);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const pemasok = usePemasokVarian(template);   // VP-1 — varian dibuat untuk satu pemasok
  const count = axes.length ? axes.reduce((n, a) => n * a.options.length, 1) : 0;
  const toggle = (key, opt) => setAxes(axes.map(a => a.key !== key ? a : { ...a, options: a.options.some(o => o.code === opt.code) ? a.options.filter(o => o.code !== opt.code) : [...a.options, opt] }));
  let rows = [{}];
  for (const a of axes) { rows = rows.flatMap(r => a.options.map(o => ({ ...r, [a.key]: o }))).slice(0, 201); }
  // UAT 24 Okt (audit UI tahap 2) — G4-18: kombinasi yang SKU-nya sudah ada di induk ini ditandai "sudah ada"
  // dan tidak dihitung (server melewatinya dengan kunci SKU yang sama: PREFIX-KODE-KODE). Dulu tombol
  // "Buat 8 kombinasi" tetap aktif walau kedelapannya sudah ada.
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
  const existingCount = count > 0 && count <= 200 ? rows.filter(isExisting).length : 0;
  const kodeBaris = baru && count > 0 && count <= 200 ? (() => {
    const kode = pratinjauKodeVarian(template, rows.filter(r => !isExisting(r)).map(r => ({ warna: r.color?.code ?? "", grade: r.grade?.label || "A" })), pemasok.pilihan);
    let i = 0;
    return rows.map(r => (isExisting(r) ? adaOpsi.get(kunciPilihan(opsiOf(r))) : kode[i++]));
  })() : null;
  const newCount = count - existingCount;
  const run = async () => { setError(pemasok.kurang); if (pemasok.kurang) return; setBusy(true); try { const res = await catalogApi.generate(template.id, { axes, base_price: isMasked(price) ? undefined : parseMoney(price) || 0, ...pemasok.isi }); onDone(res); } catch (e) { setError(catalogError(e)); } finally { setBusy(false); } };
  const submitLabel = busy ? "Membuat…" : count > 0 && newCount === 0 ? "Semua kombinasi sudah ada" : pilihDulu ? "Buat kombinasi" : `Buat ${newCount} kombinasi baru`;
  return <CatalogDialog title={`Buat kombinasi · ${template.name}`} onClose={onClose} busy={busy} testId="generate-variants-dialog">
    <div className="space-y-4">
      {error && <p data-testid="generate-error" role="alert" className="notice-bar danger">{error}</p>}
      <PemasokVarian template={template} pemasok={pemasok} testId="generate-pemasok" />
      {(template.axes || []).map(a => <fieldset key={a.key}><legend data-testid={`generate-label-${a.key}`} className="mb-2 text-fs-13 font-semibold">{a.label}</legend><div className="flex flex-wrap gap-2">{a.options.map(o => { const selected = axes.find(x => x.key === a.key)?.options.some(x => x.code === o.code); return <button type="button" key={o.code} data-testid={`generate-option-${a.key}-${o.code}`} aria-pressed={selected} onClick={() => toggle(a.key, o)} className={`rounded-md border px-3 py-2 text-fs-12 ${selected ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider"}`}>{o.label}</button>; })}</div></fieldset>)}
      <div className="flex flex-wrap items-end justify-between gap-3"><label className="space-y-1 text-fs-12 font-semibold">Harga dasar per SKU<DecimalInput data-testid="generate-price" className="field" min={0} value={price} onChange={setPrice} /></label>
        <p data-testid="generate-count" className="font-semibold">{pilihDulu ? "Pilih pemasoknya dulu" : count > 200 ? `${count} kombinasi` : `${newCount} kombinasi baru`}{existingCount > 0 && <span data-testid="generate-existing-count" className="ml-1 text-fs-12 font-normal text-kn-text-2">· {existingCount} sudah ada</span>}</p></div>
      {count > 200 && <p data-testid="generate-limit" className="text-fs-13 text-kn-danger-text">Maksimal 200 kombinasi per proses. Persempit pilihan.</p>}
      {baru && <p data-testid="generate-kode-note" className="text-fs-12 text-kn-text-2">Kode varian dibuat otomatis dari kode artikel <span>{template.sku_prefix}</span>: tiap warna mendapat nomor urut (…-001, …-002), lalu akhiran grade (…-001-A, …-001-B). Nomor pasti saat disimpan.</p>}
      {!pilihDulu && count > 0 && count <= 200 && <div className="max-h-56 overflow-y-auto border-y"><div className="divide-y">{rows.map((r, i) => { const dup = isExisting(r); return <div data-testid={`generate-preview-${i}`} data-existing={dup ? "1" : undefined} key={i} className={`flex flex-wrap justify-between gap-2 py-2 text-fs-12 ${dup ? "text-kn-text-2" : ""}`}><span>{Object.values(r).map(o => o.label).join(" · ")}{dup && <span className="ml-1.5 rounded bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-text-2">sudah ada</span>}</span><span data-testid={`generate-preview-sku-${i}`} className="text-kn-text-2">{kodeBaris ? kodeBaris[i] : skuOf(r)}</span></div>; })}</div></div>}
      <footer className="flex justify-end gap-2"><button data-testid="generate-cancel" className="secondary-button" onClick={onClose} disabled={busy}>Batal</button><button data-testid="generate-submit" className="primary-button" disabled={busy || !count || count > 200 || newCount === 0} onClick={run}><Layers3 size={14} />{submitLabel}</button></footer>
    </div>
  </CatalogDialog>;
};
