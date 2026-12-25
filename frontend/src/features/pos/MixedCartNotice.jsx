import Button from "../../components/Button";

// Keranjang berisi sample + ecer sekaligus: server menolak (SAMPLE_MIXED) — user pilih satu jenis dulu.
export function MixedCartNotice({ cart, setCart }) {
  const samples = cart.filter((it) => it.is_sample);
  const retail = cart.filter((it) => !it.is_sample);
  const toRetail = () => setCart((cur) => cur.map((it) => (it.is_sample ? { ...it, is_sample: false, sample_kind: undefined, sample_price: null } : it)));
  const keepSamples = () => setCart((cur) => cur.filter((it) => it.is_sample));
  return (
    <div data-testid="mixed-cart-notice" role="alert" className="rounded-md bg-kn-danger-soft p-3 text-fs-13 text-kn-danger-text">
      <p className="font-semibold">Keranjang campur: {samples.length} barang sample dan {retail.length} barang ecer</p>
      <p className="mt-1">Pesanan sample (SOS-) dan pesanan biasa (SO-) tidak bisa dibuat dalam satu pesanan. Pilih salah satu:</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button kecil testId="mixed-cart-all-retail" onClick={toRetail}>Jadikan semua ecer</Button>
        <Button kecil testId="mixed-cart-keep-samples" onClick={keepSamples}>Lanjut sample saja (hapus {retail.length} barang ecer)</Button>
      </div>
      <p className="mt-1.5 text-fs-12">Barang ecer yang dihapus bisa dimasukkan lagi sebagai pesanan biasa setelah pesanan sample dibuat.</p>
    </div>
  );
}
