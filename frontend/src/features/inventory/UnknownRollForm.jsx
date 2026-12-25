/** OPS-01 — kode roll tak dikenal: produk, PT pemilik, dan panjangnya diisi sebelum menjadi roll baru, atau ditutup sebagai salah
 *  pindai. G3-A: diisi penghitungnya selama sesi terbuka, dan penyetuju sesudah dikirim; tersimpan per kode. */
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import KNSelect from "../../components/KNSelect";
import ProductSelect from "../../components/ProductSelect";
import { formatQty } from "../../utils/formatters";

/** Isian yang tampil: yang sedang diketik, atau yang sudah tersimpan. */
export const isianTemuan = (ln, specs) => ({ product_id: "", owner_entity_id: "", ...(ln.temuan?.bukan_roll ? {} : ln.temuan), ...(specs[ln.id] || {}) });

export default function UnknownRollForm({ lines, owners = [], specs, setSpecs, onSimpan, onBukanRoll }) {
  if (!lines.length) return null;
  const set = (id, patch) => setSpecs({ ...specs, [id]: { ...(specs[id] || {}), ...patch } });
  return (
    <div className="grid gap-3" data-testid="unknown-roll-form">
      <p><b>Kode tidak dikenal.</b> Isi produk, PT pemilik, dan panjangnya supaya menjadi roll baru saat disetujui. Yang belum diisi dilanjutkan di opname hitung ulang.</p>
      {lines.map((ln) => {
        const isi = isianTemuan(ln, specs);
        return (
          <div key={ln.id} className="flex flex-wrap items-center gap-2" data-testid={`unknown-roll-${ln.code}`}>
            <b className="w-36 truncate" title={ln.code}>{ln.code}</b>
            <div className="flex-1 min-w-48">
              <ProductSelect compact triggerTestId={`unknown-roll-product-${ln.code}`} value={isi.product_id} label="Produk"
                onSelect={(p) => set(ln.id, { product_id: p.id })} onClear={() => set(ln.id, { product_id: "" })} />
            </div>
            <KNSelect data-testid={`unknown-roll-owner-${ln.code}`} className="field w-40" value={isi.owner_entity_id} placeholder="PT pemilik"
              onValueChange={(v) => set(ln.id, { owner_entity_id: v })} options={owners} />
            <div className="w-28"><DecimalInput min={0} placeholder={ln.measured_qty != null ? formatQty(ln.measured_qty) : "Panjang"} value={isi.qty ?? ""} aria-label={`Panjang ${ln.code}`}
              data-testid={`unknown-roll-qty-${ln.code}`} onChange={(v) => set(ln.id, { qty: v })} /></div>
            <Button testId={`unknown-roll-simpan-${ln.code}`} disabled={!isi.product_id || !isi.owner_entity_id} onClick={() => onSimpan(ln, isi)}>Simpan</Button>
            {ln.temuan?.bukan_roll ? <p className="basis-full text-kn-text-2">Sudah ditutup sebagai bukan roll. Isi produk dan PT-nya bila ternyata memang roll.</p>
              : <Button jenis="teks" testId={`unknown-roll-bukan-${ln.code}`} onClick={() => onBukanRoll(ln, isi.qty)}>Bukan roll</Button>}
          </div>);
      })}
    </div>
  );
}
