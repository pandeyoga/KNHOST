/**
 * SpecialOrderItemsEditor — isian per barang pesanan khusus (L03 LN-030; dirombak G6-A). Dua bagian form memakainya:
 *  · BarangEditor     — apa yang diminta, kain, dan jumlahnya;
 *  · WarnaMotifEditor — warna, motif, dan foto contohnya.
 * "Sumber desain" tidak ditanyakan lagi: tersusun dari kain dasar dan motif yang dipilih. Isian yang tidak dipakai jenis itu
 * tidak tampil dan tidak ikut dikirim.
 */
import { Camera, Copy, FileText, ImagePlus, Plus, Trash2, X } from "lucide-react";
import { useEffect, useMemo } from "react";
import Button, { IconButton } from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { parseDecimal } from "../../utils/decimalInput";
import { formatQty } from "../../utils/formatters";
import WarnaDiminta, { adaAcuanWarna, akhiranPantone, susunWarna, warnaKosong } from "./WarnaDiminta";

const DIMINTA = [["labdip", "Warna khusus (labdip)"], ["printing", "Motif (printing)"], ["handfeel", "Pegangan kain (handfeel)"]];
const KAIN = [{ value: "", label: "Belum tahu" }, { value: "woven", label: "Woven (tenun)" }, { value: "knit", label: "Knit (rajut)" }];
const NAMA_KAIN = Object.fromEntries(KAIN.map((k) => [k.value, k.label]));

export const blankItem = () => ({
  key: Math.random().toString(36).slice(2), description: "", request_types: [], source_template_id: "", source_design_id: "",
  warna: [warnaKosong()], fabric_type: "", gramasi: "", lebar: "", quantity: "", unit: "meter", target_price: "",
});

const minta = (it, jenis) => it.request_types.includes(jenis);
/** Warna ditanyakan kecuali yang diminta hanya pegangan kain. */
export const perluWarna = (it) => !it.request_types.length || minta(it, "labdip") || minta(it, "printing");
const angka = (v) => (v === "" || v == null ? null : parseDecimal(v));

/** Jenis, gramasi, dan lebar (cm) kain dasar yang dipilih; masternya menyimpan lebar dalam meter. Kosong = belum diisi di master. */
const kainDari = (t) => ({ fabric_type: t?.fabric_type || "", gramasi: Number(t?.gramasi) || 0,
  lebar: Number(t?.lebar) > 10 ? Number(t.lebar) : Math.round((Number(t?.lebar) || 0) * 1000) / 10 });

/** Yang belum lengkap di satu barang; `foto` = jumlah foto barang itu. */
export function itemProblems(it, i, foto = 0) {
  const ke = ` barang ${i + 1}`;
  const kurang = [];
  if (!it.description.trim()) kurang.push(`nama${ke}`);
  if (!it.request_types.length) kurang.push(`yang diminta${ke}`);
  if (!(parseDecimal(it.quantity) > 0)) kurang.push(`jumlah${ke}`);
  if (perluWarna(it) && (it.warna || []).some((w) => akhiranPantone(w))) kurang.push(`akhiran kode Pantone${ke}`);
  if (minta(it, "labdip")) {
    if (susunWarna(it.warna).length > 1) kurang.push(`satu warna saja untuk labdip${ke}`);
    else if (!adaAcuanWarna(it.warna) && !foto) kurang.push(`warna${ke} (pilih warna, kode Pantone, Pustaka, atau foto)`);
  }
  return kurang;
}

/** Isian barang → badan permintaan. Isian yang tidak tampil (untuk jenis itu, atau karena kain dasarnya sudah menyebut) tidak ikut. */
export function susunBarang(it, templates = []) {
  const desain = minta(it, "printing") ? it.source_design_id : "";
  const kain = it.source_template_id;
  const induk = kainDari(templates.find((t) => t.id === kain));
  return {
    source_type: desain ? "approved_artwork" : kain ? "parent_product" : "customer_reference",
    description: it.description.trim(), request_types: it.request_types, source_template_id: kain, source_design_id: desain,
    color_targets: perluWarna(it) ? susunWarna(it.warna) : [],
    fabric_type: induk.fabric_type ? "" : it.fabric_type, gramasi: induk.gramasi ? null : angka(it.gramasi), lebar: induk.lebar ? null : angka(it.lebar),
    quantity: parseDecimal(it.quantity), unit: it.unit, target_price: Number(it.target_price || 0),
  };
}

export function Isian({ label, bantu, children, className = "", kelompok = false }) {
  const Tag = kelompok ? "div" : "label";   // pilihan ber-tombol tidak dibungkus <label>: klik labelnya membuka daftar
  return (
    <Tag className={`block min-w-0 ${className}`} role={kelompok ? "group" : undefined} aria-label={kelompok ? label : undefined}>
      {bantu ? <span className="flex items-center gap-1.5"><span className="field-label">{label}</span>{bantu}</span> : <span className="field-label">{label}</span>}
      {children}
    </Tag>
  );
}

export function BarangEditor({ items, onChange, templates, unitOptionsFor }) {
  const ubah = (idx, isi) => onChange(items.map((it, i) => (i === idx ? { ...it, ...isi } : it)));
  const salin = (idx) => onChange([...items.slice(0, idx + 1), { ...items[idx], key: blankItem().key, warna: [warnaKosong()], quantity: "" }, ...items.slice(idx + 1)]);
  return (
    <div className="grid gap-4" data-testid="od-items">
      {items.map((it, idx) => (
        <Barang key={it.key} it={it} n={idx + 1} banyak={items.length > 1} ubah={(isi) => ubah(idx, isi)} templates={templates}
          satuan={unitOptionsFor(it)} salin={() => salin(idx)} hapus={() => onChange(items.filter((_, i) => i !== idx))} />
      ))}
      <Button kecil icon={Plus} className="w-fit" testId="od-item-add" onClick={() => onChange([...items, blankItem()])}>Tambah barang</Button>
    </div>
  );
}

function Barang({ it, n, banyak, ubah, templates, satuan, salin, hapus }) {
  const induk = kainDari(templates.find((t) => t.id === it.source_template_id));
  const ringkas = [induk.fabric_type && NAMA_KAIN[induk.fabric_type], induk.gramasi && `${formatQty(induk.gramasi)} gsm`, induk.lebar && `lebar ${formatQty(induk.lebar)} cm`].filter(Boolean).join(" · ");
  const jenis = (t) => ubah({ request_types: minta(it, t) ? it.request_types.filter((x) => x !== t) : [...it.request_types, t] });
  return (
    <div className={banyak ? "border-l-2 border-kn-divider pl-3" : ""} data-testid={`od-item-${n}`}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
        <Isian label={banyak ? `Nama barang ${n} *` : "Nama barang *"} className="col-span-2 sm:col-span-6">
          <span className="flex items-center gap-1">
            <input className="field flex-1" data-testid={`od-item-desc-${n}`} value={it.description} placeholder="mis. Rayon motif kawung navy"
              onChange={(e) => ubah({ description: e.target.value })} />
            <IconButton icon={Copy} label={`Salin barang ${n}`} testId={`od-item-copy-${n}`} onClick={salin} />
            {banyak && <IconButton icon={Trash2} label={`Hapus barang ${n}`} testId={`od-item-remove-${n}`} onClick={hapus} />}
          </span>
        </Isian>
        <Isian kelompok label="Yang diminta *" className="col-span-2 sm:col-span-6">
          <div className="flex flex-wrap gap-x-5" data-testid={`od-item-types-${n}`}>
            {DIMINTA.map(([k, teks]) => (
              <label key={k} className="inline-flex cursor-pointer items-center gap-2 py-1 text-fs-13 text-kn-text max-sm:min-h-[44px] max-sm:text-fs-14">
                <input type="checkbox" className="h-4 w-4" checked={minta(it, k)} onChange={() => jenis(k)} data-testid={`od-item-type-${n}-${k}`} /> {teks}
              </label>
            ))}
          </div>
        </Isian>
        <Isian kelompok label="Kain dasar" className="col-span-2 sm:col-span-6">
          <KNSelect data-testid={`od-item-template-${n}`} className="field" value={it.source_template_id} searchable
            options={[{ value: "", label: "Belum ada, ikut contoh pelanggan" }, ...templates.map((t) => ({ value: t.id, label: t.name }))]}
            // M11 — satuan mengikuti satuan dasar kain yang dipilih
            onValueChange={(v) => ubah({ source_template_id: v, unit: templates.find((t) => t.id === v)?.base_unit || it.unit })} />
          {ringkas && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`od-item-template-info-${n}`}>{ringkas}</p>}
        </Isian>
        {/* Yang sudah ada di kain dasarnya tidak ditanyakan lagi; yang kosong di sana bisa diisi di sini. */}
        {!induk.fabric_type && (
          <Isian kelompok label="Jenis kain" className="col-span-2">
            <KNSelect data-testid={`od-item-fabric-${n}`} className="field" value={it.fabric_type} options={KAIN} onValueChange={(v) => ubah({ fabric_type: v })} />
          </Isian>
        )}
        {!induk.gramasi && <Isian label="Gramasi" className="sm:col-span-2"><DecimalInput suffix="gsm" data-testid={`od-item-gramasi-${n}`} value={it.gramasi} onChange={(v) => ubah({ gramasi: v })} /></Isian>}
        {!induk.lebar && <Isian label="Lebar" className="sm:col-span-2"><DecimalInput suffix="cm" data-testid={`od-item-lebar-${n}`} value={it.lebar} onChange={(v) => ubah({ lebar: v })} /></Isian>}
        <Isian label="Jumlah *" className="sm:col-span-2"><DecimalInput min={0} data-testid={`od-item-qty-${n}`} value={it.quantity} onChange={(v) => ubah({ quantity: v })} /></Isian>
        <Isian kelompok label="Satuan" className="sm:col-span-2"><KNSelect data-testid={`od-item-unit-${n}`} className="field" value={it.unit} options={satuan} onValueChange={(v) => ubah({ unit: v })} /></Isian>
        {/* M12 — target harga opsional, tanpa nilai bawaan */}
        <Isian label={`Target harga per ${it.unit} (opsional)`} className="col-span-2">
          <MoneyInput showPreview={false} testId={`od-item-price-${n}`} value={it.target_price} onChange={(v) => ubah({ target_price: v })} />
        </Isian>
      </div>
    </div>
  );
}

export function WarnaMotifEditor({ items, onChange, customerId, artworks, foto, onFoto }) {
  const ubah = (idx, isi) => onChange(items.map((it, i) => (i === idx ? { ...it, ...isi } : it)));
  return (
    <div className="grid gap-4">
      {items.map((it, idx) => {
        const n = idx + 1;
        return (
          <div key={it.key} className={`grid gap-3 ${items.length > 1 ? "border-l-2 border-kn-divider pl-3" : ""}`} data-testid={`od-item-look-${n}`}>
            {items.length > 1 && <p className="truncate text-fs-13 font-semibold text-kn-text">{n}. {it.description || "Barang tanpa nama"}</p>}
            {perluWarna(it) && (
              <Isian kelompok label={minta(it, "labdip") ? "Warna *" : "Warna"} bantu={minta(it, "labdip")
                && <HelpTip testId={`od-item-color-help-${n}`} text="Satu barang satu warna labdip. Untuk warna lain, salin barangnya lalu ganti warnanya." />}>
                <WarnaDiminta customerId={customerId} value={it.warna} satu={minta(it, "labdip")} testId={`od-item-color-${n}`} onChange={(v) => ubah(idx, { warna: v })} />
              </Isian>
            )}
            {minta(it, "printing") && (
              <Isian kelompok label="Motif">
                {/* Hanya motif ACC yang tidak ditahan dan bukan milik pelanggan lain (disaring form induknya). */}
                <KNSelect data-testid={`od-item-artwork-${n}`} className="field" value={it.source_design_id} searchable
                  options={[{ value: "", label: "Motif baru, ikut foto pelanggan" }, ...artworks.map((d) => ({ value: d.id,
                    label: `${d.code || "tanpa kode"} · ${d.title}${d.ownership === "customer" ? " · milik pelanggan ini" : d.produced ? " · sudah diproduksi" : ""}` }))]}
                  onValueChange={(v) => ubah(idx, { source_design_id: v })} />
              </Isian>
            )}
            <Isian kelompok label="Foto contoh"><FotoBarang files={foto[it.key] || []} onChange={(f) => onFoto(it.key, f)} n={n} /></Isian>
          </div>
        );
      })}
    </div>
  );
}

const PALING_BANYAK_FOTO = 10;

function FotoBarang({ files, onChange, n }) {
  const urls = useMemo(() => files.map((f) => (f.type?.startsWith("image/") && URL.createObjectURL ? URL.createObjectURL(f) : "")), [files]);
  useEffect(() => () => urls.forEach((u) => u && URL.revokeObjectURL?.(u)), [urls]);
  const pilih = (e) => { onChange([...files, ...Array.from(e.target.files || [])].slice(0, PALING_BANYAK_FOTO)); e.target.value = ""; };
  return (
    <div className="flex flex-wrap items-center gap-3" data-testid={`od-item-photos-${n}`}>
      {files.map((f, i) => (
        <span key={`${f.name}-${i}`} className="relative inline-block">
          <span className="flex h-16 w-16 items-center justify-center overflow-hidden rounded-md border border-kn-divider bg-kn-neutral-soft" title={f.name}>
            {urls[i] ? <img src={urls[i]} alt={f.name} className="h-full w-full object-cover" /> : <FileText size={20} className="text-kn-text-2" aria-hidden="true" />}
          </span>
          <IconButton icon={X} kecil label={`Hapus foto ${f.name}`} testId={`od-item-photo-remove-${n}-${i}`} className="!absolute -right-2 -top-2 !rounded-full border border-kn-divider !bg-white"
            onClick={() => onChange(files.filter((_, j) => j !== i))} />
        </span>
      ))}
      {files.length < PALING_BANYAK_FOTO && (<>
        <label className="secondary-button cursor-pointer sm:!hidden"><Camera size={16} aria-hidden="true" /> Ambil foto
          <input type="file" accept="image/*" capture="environment" className="sr-only" data-testid={`od-item-camera-${n}`} onChange={pilih} />
        </label>
        <label className="secondary-button cursor-pointer"><ImagePlus size={16} aria-hidden="true" /> Pilih foto
          <input type="file" accept="image/*,.pdf" multiple className="sr-only" data-testid={`od-item-photo-${n}`} onChange={pilih} />
        </label>
      </>)}
    </div>
  );
}
