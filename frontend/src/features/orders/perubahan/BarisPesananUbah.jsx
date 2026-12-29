/**
 * Baris pesanan di "Permintaan perubahan": jumlah, harga, diskon, ganti warna/barang, hapus, dan tambah barang.
 * Nilai semula selalu tertulis di bawah nama barang. Yang tidak boleh diubah dimatikan, bukan disembunyikan, dengan sebabnya.
 */
import { useState } from "react";
import { ArrowRight, Repeat2, RotateCcw, Trash2 } from "lucide-react";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import ProductSelect from "../../../components/ProductSelect";
import { rollsText } from "../../../components/QtyDual";
import { NOMINAL_MASK_RP, formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { labelVersi, variantLabel } from "../../../utils/variants";
import { PerKiriman, PerRoll } from "./JumlahUbah";

export const HARGA_TERSAMAR = "Harga disembunyikan untuk peran Anda, jadi harga dan diskon diubah oleh pemegang izin harga.";

function Isian({ label, children }) {
  return <label className="block min-w-0"><span className="field-label">{label}</span>{children}</label>;
}

function Harga({ tersamar, value, onChange, placeholder, testId, disabled, diubah }) {
  if (tersamar) return <p data-testid={testId} className="field flex items-center tabular-nums text-kn-text-2">{NOMINAL_MASK_RP}</p>;
  return <MoneyInput testId={testId} value={value} onChange={onChange} placeholder={placeholder} disabled={disabled} showPreview={Boolean(diubah)} />;
}

/** Pilih warna/varian lain (seinduk) atau barang lain. */
function PilihPengganti({ pid, varian, onPilih }) {
  return (
    <div className="mt-2 grid gap-2 rounded-md bg-kn-neutral-soft p-2 sm:grid-cols-2" data-testid={`ubah-ganti-${pid}`}>
      <Isian label="Warna atau varian lain">
        {varian.length ? (
          <KNSelect className="field" data-testid={`ubah-warna-${pid}`} aria-label="Warna atau varian lain" value="" placeholder="Pilih warna"
            onValueChange={(v) => { const p = varian.find((x) => x.id === v); if (p) onPilih(p); }}
            options={varian.map((p) => ({ value: p.id, label: [variantLabel(p) || p.name, labelVersi(p).toLowerCase(), isMasked(p.price) ? "" : formatCurrency(p.price)].filter(Boolean).join(", ") }))} />
        ) : <p className="text-fs-12 text-kn-text-2">Tidak ada warna lain untuk barang ini.</p>}
      </Isian>
      <div>
        <span className="field-label">Barang lain</span>
        <ProductSelect label="Pilih barang" params={{ orderable_only: true }} triggerTestId={`ubah-barang-${pid}`} onSelect={onPilih} />
      </div>
    </div>
  );
}

function Baris({ it, v, set, can, hargaSaja, varian, kiriman, rolls }) {
  const [buka, setBuka] = useState(false);
  const pid = it.product_id;
  const roll = it.purchase_mode === "roll";
  const tersamar = isMasked(it.price) || !can.price;
  const satuan = it.unit || "";
  const siap = Number(it.disiapkan || 0);   // PP-27 — sudah diambil atau dikirim gudang
  const perKiriman = !hargaSaja && !v.ganti && !roll && kiriman.filter((k) => k.baris.some((b) => b.product_id === pid)).length > 1;
  const perRoll = !hargaSaja && !v.ganti && roll && rolls;
  const pilih = (p) => { setBuka(false); set({ ganti: { id: p.id, name: [p.name, labelVersi(p).toLowerCase()].filter(Boolean).join(", ") }, price: undefined, discount_percent: undefined }); };
  return (
    <li className="border-b border-kn-divider py-3 last:border-0" data-testid={`ubah-baris-${pid}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 basis-48">
          <p className={`text-fs-13 font-semibold ${v.remove ? "text-kn-text-2 line-through" : "text-kn-text"}`}>
            {it.product_name}{it.versi_warna ? `, versi ${it.versi_warna}` : ""}
            {v.ganti && <span data-testid={`ubah-pengganti-${pid}`} className="text-kn-action"><ArrowRight size={12} className="mx-1 inline" aria-label="menjadi" />{v.ganti.name}</span>}
          </p>
          <p className="text-fs-12 tabular-nums text-kn-text-2">
            Semula {formatQty(it.quantity)} {satuan} × {tersamar ? NOMINAL_MASK_RP : formatCurrency(it.price)}
            {Number(it.discount_percent) > 0 ? `, diskon ${formatQty(it.discount_percent)}%` : ""}
          </p>
          {siap > 0 && <p className="text-fs-12 text-kn-warning-text" data-testid={`ubah-disiapkan-${pid}`}>{formatQty(siap)} {satuan} sudah disiapkan gudang, jadi jumlahnya tidak bisa di bawah itu.</p>}
          {Number(it.di_jalan) > 0 && <p className="text-fs-12 text-kn-warning-text" data-testid={`ubah-di-jalan-${pid}`}>{formatQty(it.di_jalan)} {satuan} masih di jalan antar gudang, jadi belum bisa dilepas sampai diterima.</p>}
          {it.kendala && <p className="text-fs-12 text-kn-warning-text" data-testid={`ubah-kendala-${pid}`}>Ada kendala ambil di gudang. Jumlahnya bisa dikurangi sesudah kendalanya diputus.</p>}
        </div>
        {!hargaSaja && !(siap > 0 || Number(it.di_jalan) > 0 || it.kendala) && (
          <div className="flex shrink-0 gap-1">
            {v.remove ? <Button kecil icon={RotateCcw} onClick={() => set({ remove: false })} testId={`ubah-batal-hapus-${pid}`}>Batal hapus</Button> : (<>
              {v.ganti ? <Button kecil icon={RotateCcw} onClick={() => set({ ganti: null, price: undefined })} testId={`ubah-batal-ganti-${pid}`}>Batal ganti</Button>
                : <Button kecil icon={Repeat2} onClick={() => setBuka((x) => !x)} aria-expanded={buka} testId={`ubah-tombol-ganti-${pid}`}>Ganti</Button>}
              <Button kecil icon={Trash2} onClick={() => { setBuka(false); set({ remove: true, ganti: null }); }} testId={`ubah-hapus-${pid}`}>Hapus</Button></>)}
          </div>)}
      </div>
      {buka && !v.remove && !v.ganti && <PilihPengganti pid={pid} varian={varian} onPilih={pilih} />}
      {!v.remove && perKiriman && <PerKiriman pid={pid} kiriman={kiriman} satuan={satuan} nilai={v.kiriman} onChange={(x) => set({ kiriman: x })} />}
      {!v.remove && perRoll && <PerRoll pid={pid} data={rolls} nilai={v.roll} onChange={(x) => set({ roll: x })} />}
      {!v.remove && (
        <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {!perKiriman && !perRoll && !(roll && v.ganti) && <Isian label="Jumlah">
            <DecimalInput data-testid={`ubah-jumlah-${pid}`} disabled={hargaSaja || roll} suffix={satuan}
              value={v.quantity ?? it.quantity} onChange={(x) => set({ quantity: x })} />
          </Isian>}
          <Isian label="Harga satuan">
            <Harga testId={`ubah-harga-${pid}`} tersamar={tersamar} placeholder={v.ganti ? "Ikut daftar harga" : ""} diubah={v.price !== undefined}
              value={v.price ?? (v.ganti ? "" : it.price)} onChange={(x) => set({ price: x })} />
          </Isian>
          {(can.line_discount || Number(it.discount_percent) > 0) && !v.ganti && (
            <Isian label="Diskon">
              <DecimalInput data-testid={`ubah-diskon-${pid}`} disabled={tersamar} suffix="%" value={v.discount_percent ?? (it.discount_percent || 0)}
                onChange={(x) => set({ discount_percent: x })} />
            </Isian>)}
        </div>)}
      {roll && !v.remove && v.ganti && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`ubah-ganti-roll-${pid}`}>
        Penggantinya {rollsText(it.qty_rolls) || "roll"} utuh, sama dengan yang sekarang. Selisih panjangnya ikut ke nilai pesanan.</p>}
    </li>
  );
}

export default function BarisPesananUbah({ items, varian = {}, kiriman = [], rolls = {}, baris, setBaris, tambah, setTambah, can, hargaSaja }) {
  const set = (pid, isi) => setBaris((kini) => ({ ...kini, [pid]: { ...(kini[pid] || {}), ...isi } }));
  const ubahTambah = (i, isi) => setTambah((kini) => kini.map((x, j) => (j === i ? { ...x, ...isi } : x)));
  const tersamar = !can.price || items.some((i) => isMasked(i.price));
  return (
    <section data-testid="ubah-barang" aria-labelledby="ubah-barang-judul">
      <h4 id="ubah-barang-judul" className="text-fs-14 font-semibold text-kn-text">Barang</h4>
      {tersamar && <p className="text-fs-12 text-kn-text-2" data-testid="ubah-harga-tersamar">{HARGA_TERSAMAR}</p>}
      <ul>
        {items.map((it) => (
          <Baris key={it.product_id} it={it} v={baris[it.product_id] || {}} set={(isi) => set(it.product_id, isi)} can={can}
            hargaSaja={hargaSaja} varian={varian[it.product_id] || []} kiriman={kiriman} rolls={rolls[it.product_id]} />))}
        {tambah.map((a, i) => (
          <li key={a.id} className="border-b border-kn-divider py-3 last:border-0" data-testid={`ubah-tambahan-${a.id}`}>
            <div className="flex items-start justify-between gap-2">
              <p className="min-w-0 text-fs-13 font-semibold text-kn-text">{a.name} <span className="font-normal text-kn-success-text">barang baru</span></p>
              <Button kecil icon={Trash2} onClick={() => setTambah((kini) => kini.filter((_, j) => j !== i))} testId={`ubah-tambahan-hapus-${a.id}`}>Hapus</Button>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
              <Isian label="Jumlah"><DecimalInput data-testid={`ubah-tambahan-jumlah-${a.id}`} suffix={a.unit} value={a.quantity} onChange={(x) => ubahTambah(i, { quantity: x })} /></Isian>
              <Isian label="Harga satuan"><Harga testId={`ubah-tambahan-harga-${a.id}`} tersamar={tersamar} placeholder="Ikut daftar harga"
                value={a.price ?? ""} onChange={(x) => ubahTambah(i, { price: x })} /></Isian>
            </div>
          </li>))}
      </ul>
      {!hargaSaja && (
        <div className="mt-2 sm:max-w-sm">
          <ProductSelect label="Tambah barang" params={{ orderable_only: true }} triggerTestId="ubah-tambah-barang"
            kecuali={[...items.map((i) => i.product_id), ...tambah.map((a) => a.id)]}
            onSelect={(p) => setTambah((kini) => [...kini, { id: p.id, name: [p.name, labelVersi(p).toLowerCase()].filter(Boolean).join(", "), unit: p.base_unit || "meter", quantity: "1" }])} />
        </div>)}
    </section>
  );
}
