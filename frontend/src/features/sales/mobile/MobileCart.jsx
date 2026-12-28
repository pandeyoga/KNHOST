import { useState } from "react";
import { Minus, Plus, Trash2, ShoppingCart } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import TitikWarna from "../../../components/TitikWarna";
import { TandaVersi } from "../../../components/VersiWarna";   // VP-3
import { PosFBT } from "../../pos/PosFBT";
import CheckoutDrawer from "../../pos/CheckoutDrawer";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { onImageError, productImage } from "../../../utils/productImage";
import { useEffectivePrices, pickPrice, sourceMeta } from "../../../hooks/useEffectivePrices";
import { clampSampleQty, isSampleCart } from "../../../utils/sampleOrder";
import { alamatUtama } from "../../../utils/alamatPelanggan";
import MobileCustomerBar, { useCreditStatus } from "./MobileCustomerBar";

/** Keranjang HP — checkout memakai CheckoutDrawer desktop (3 langkah: pelanggan → termin & lot → review & alamat kirim)
 * supaya HP setara desktop: kirim/ambil sendiri, faktur pajak, gate kredit, lot campur, sample gratis/berbayar, minta harga khusus per baris. */
export default function MobileCart({
  cart, setCart, data, selectedCustomer, setSelectedCustomer,
  selectedAddress, setSelectedAddress, paymentTerms = [], onSubmitOrder, onAdd,
  entityId, onBrowse, onDone, user, settings = {}, onCreateCustomer, city = "",
}) {
  const [checkout, setCheckout] = useState(false);
  const sampleCart = isSampleCart(cart);
  const ptHarga = entityId && entityId !== "all" ? entityId : (selectedCustomer?.entity_id || "");
  const { priceMap } = useEffectivePrices({
    customerId: selectedCustomer?.id || "",
    entityId: ptHarga,
    productIds: cart.map((i) => i.product.id),
    enabled: cart.length > 0 && !!selectedCustomer?.id,
  });
  const linePrices = {};
  cart.forEach((i) => { linePrices[i.product.id] = i.is_sample ? null : pickPrice(priceMap[i.product.id], i.quantity); });
  const unitPrice = (it) => Number(linePrices[it.product.id]?.price ?? it.product?.price ?? 0);
  const lineTotal = (it) => unitPrice(it) * Number(it.quantity || 0);
  const subtotal = cart.reduce((s, it) => s + lineTotal(it), 0);
  const setQty = (it, qv) => setCart((cur) => cur.map((x) => x.product.id === it.product.id
    ? { ...x, quantity: x.is_sample ? (clampSampleQty(x.product, qv, x.sample_kind) || 0.5) : Math.max(1, qv) } : x));
  const removeItem = (pid) => setCart((cur) => cur.filter((it) => it.product.id !== pid));
  const submit = async (opts) => { const sampel = sampleCart; const r = await onSubmitOrder(opts); if (r?.ok) onDone?.(sampel); return r; };
  // Trial 22 Okt (E3) — pelanggan terblokir kredit (tanpa izin disetujui Manajer) TIDAK bisa membeli: checkout dikunci
  // sejak keranjang, bukan baru ketahuan di langkah akhir. Sample bukan transaksi kredit.
  const credit = useCreditStatus(sampleCart ? "" : selectedCustomer?.id, subtotal);
  const creditBlocked = !!credit?.blocked && !credit?.has_approved_override;
  const selectCustomer = (c) => { setSelectedCustomer?.(c); setSelectedAddress?.(alamatUtama(c)?.id || ""); };

  if (cart.length === 0) {
    return (
      <div className="text-center">
        <EmptyState testId="mobile-cart-empty" icon={ShoppingCart} title="Keranjang kosong" text="Tambahkan kain dari katalog untuk membuat pesanan." />
        <Button jenis="utama" testId="mobile-cart-browse" onClick={onBrowse}>Buka katalog</Button>
      </div>
    );
  }

  return (
    <div data-testid="mobile-cart" className="space-y-3" style={{ paddingBottom: "110px" }}>
      <p className="text-fs-14 text-kn-text-2">{cart.length} barang{sampleCart ? " sample" : ""}</p>
      {sampleCart && <p data-testid="mobile-cart-sample-banner" className="notice-bar warning">Pesanan sample (nomor SOS). Gudang memotongnya dari roll; gratis atau berbayar dipilih di langkah berikutnya.</p>}
      <div className="divide-y divide-kn-divider border-y border-kn-divider">
        {cart.map((it) => {
          const lp = linePrices[it.product.id];
          return (
            <div key={it.product.id} data-testid={`mobile-cart-item-${it.product.id}`} className="flex items-start gap-3 py-3">
              <img src={productImage(it.product)} onError={onImageError} alt={it.product.name} className="h-14 w-14 rounded-lg object-cover" />
              <div className="min-w-0 flex-1">
                <p className="text-fs-14 font-semibold">{it.product.name}</p>
                {it.product.color && <p className="flex items-center gap-1 text-fs-14 text-kn-text-2"><TitikWarna barang={it.product} ukuran={12} testId={`mobile-cart-warna-${it.product.id}`} /> {it.product.color}<TandaVersi barang={it.product} testId={`mobile-cart-versi-${it.product.id}`} className="font-semibold text-kn-text" /></p>}
                {it.is_sample ? (
                  <p className="text-fs-14 text-kn-warning-text" data-testid={`mobile-cart-sample-${it.product.id}`}>Sample · {formatQty(it.quantity)} {it.unit}</p>
                ) : (
                  <p className="text-fs-14 tabular-nums text-kn-text-2" data-testid={`mobile-cart-price-${it.product.id}`}>
                    {formatCurrency(unitPrice(it))}/{it.unit}
                    {lp && ["customer", "special_approval"].includes(lp.source) && (
                      <span data-testid={`mobile-cart-price-source-${it.product.id}`}> · {sourceMeta(lp.source).label}</span>
                    )}
                    {unitPrice(it) !== Number(it.product.price || 0) && <span className="ml-1 line-through">{formatCurrency(it.product.price)}</span>}
                  </p>
                )}
                {it.purchase_mode === "roll" && <p className="text-fs-14 text-kn-text-2" data-testid={`mobile-cart-rolls-${it.product.id}`}>{(it.rolls_snapshot || []).length} roll dipilih, jumlah mengikuti roll</p>}
                {!it.is_sample && <p className="text-fs-16 font-bold tabular-nums">{formatCurrency(lineTotal(it))}</p>}
              </div>
              <div className="flex flex-col items-end gap-1.5">
                <IconButton icon={Trash2} label="Hapus" testId={`mobile-cart-remove-${it.product.id}`} onClick={() => removeItem(it.product.id)} />
                {it.purchase_mode !== "roll" && (
                  <div className="flex items-center rounded-lg border border-kn-divider">
                    <button data-testid={`mobile-cart-minus-${it.product.id}`} className="grid h-12 w-12 place-items-center text-kn-text-2" onClick={() => setQty(it, Number(it.quantity) - (it.is_sample ? 0.5 : 1))} aria-label="Kurangi"><Minus size={16} /></button>
                    <span data-testid={`mobile-cart-qty-${it.product.id}`} className="min-w-[30px] text-center text-fs-14 tabular-nums">{formatQty(it.quantity)}</span>
                    <button data-testid={`mobile-cart-plus-${it.product.id}`} className="grid h-12 w-12 place-items-center text-kn-text-2" onClick={() => setQty(it, Number(it.quantity) + (it.is_sample ? 0.5 : 1))} aria-label="Tambah"><Plus size={16} /></button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {onAdd && cart[0] && !sampleCart && (
        <PosFBT productId={cart[0].product.id} entityId={ptHarga} onAdd={onAdd} customerId={selectedCustomer?.id || ""} excludeIds={cart.map((it) => it.product.id)} />
      )}

      {!sampleCart && <MobileCustomerBar selectedCustomer={selectedCustomer} entityId={entityId} onSelect={selectCustomer} amount={subtotal} />}

      <div className="m-cta-bar">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-fs-14 m-muted">{sampleCart ? "Sample" : "Perkiraan jumlah"}</span>
          <span data-testid="mobile-cart-subtotal" className="text-fs-16 font-bold tabular-nums">{sampleCart ? `${cart.length} barang` : formatCurrency(subtotal)}</span>
        </div>
        <Button jenis="utama" className="w-full" testId="mobile-checkout-btn" disabled={creditBlocked} onClick={() => setCheckout(true)}>
          {creditBlocked ? "Kredit ditahan, pesanan belum bisa dibuat" : "Buat pesanan"}
        </Button>
      </div>

      <CheckoutDrawer open={checkout} onClose={() => setCheckout(false)} cart={cart} setCart={setCart}
        customers={data?.customers || []} selectedCustomer={selectedCustomer} setSelectedCustomer={setSelectedCustomer}
        selectedAddress={selectedAddress} setSelectedAddress={setSelectedAddress} onCreateCustomer={onCreateCustomer}
        onSubmitOrder={submit} settings={settings} paymentTerms={paymentTerms} selectedEntity={entityId} user={user} city={city} />
    </div>
  );
}
