/** OPS-01 — kode roll tak dikenal: produk, PT pemilik, dan panjangnya diisi sebelum menjadi roll baru, atau ditutup sebagai salah
 *  pindai. G3-A: diisi penghitungnya selama sesi terbuka, dan penyetuju sesudah dikirim; tersimpan per kode. */
import KNSelect from "../../components/KNSelect";
import ProductSelect from "../../components/ProductSelect";

/** Isian yang tampil: yang sedang diketik, atau yang sudah tersimpan. */
export const isianTemuan = (ln, specs) => ({ product_id: "", owner_entity_id: "", ...(ln.temuan?.bukan_roll ? {} : ln.temuan), ...(specs[ln.id] || {}) });

export default function UnknownRollForm({ lines, owners = [], specs, setSpecs, onSimpan, onBukanRoll }) {
  if (!lines.length) return null;
  const set = (id, patch) => setSpecs({ ...specs, [id]: { ...(specs[id] || {}), ...patch } });
  return (
    <div className="grid gap-1.5 rounded border border-kn-warning-soft bg-kn-warning-soft p-2" data-testid="unknown-roll-form">
      <p className="text-fs-12 font-semibold">Kode tidak dikenal. Isi produk, PT pemilik, dan panjangnya supaya menjadi roll baru saat disetujui. Yang belum diisi dilanjutkan di opname hitung ulang.</p>
      {lines.map((ln) => {
        const isi = isianTemuan(ln, specs);
        return (
          <div key={ln.id} className="flex flex-wrap items-center gap-2 text-fs-12" data-testid={`unknown-roll-${ln.code}`}>
            <span className="font-mono w-36 truncate" title={ln.code}>{ln.code}</span>
            <div className="flex-1 min-w-48">
              <ProductSelect compact triggerTestId={`unknown-roll-product-${ln.code}`} value={isi.product_id} label="Produk"
                onSelect={(p) => set(ln.id, { product_id: p.id })} onClear={() => set(ln.id, { product_id: "" })} />
            </div>
            <KNSelect data-testid={`unknown-roll-owner-${ln.code}`} className="field w-40" value={isi.owner_entity_id} placeholder="PT pemilik"
              onValueChange={(v) => set(ln.id, { owner_entity_id: v })} options={owners} />
            <input className="field w-24" type="number" min="0" placeholder={ln.measured_qty ?? "Panjang"} value={isi.qty ?? ""} aria-label={`Panjang ${ln.code}`}
              data-testid={`unknown-roll-qty-${ln.code}`} onChange={(e) => set(ln.id, { qty: e.target.value })} />
            <button type="button" className="secondary-button" disabled={!isi.product_id || !isi.owner_entity_id} data-testid={`unknown-roll-simpan-${ln.code}`} onClick={() => onSimpan(ln, isi)}>Simpan</button>
            {ln.temuan?.bukan_roll ? <p className="basis-full text-kn-text-2">Sudah ditutup sebagai bukan roll. Isi produk dan PT-nya bila ternyata memang roll.</p>
              : <button type="button" className="link-button" data-testid={`unknown-roll-bukan-${ln.code}`} onClick={() => onBukanRoll(ln, isi.qty)}>Bukan roll</button>}
          </div>);
      })}
    </div>
  );
}
