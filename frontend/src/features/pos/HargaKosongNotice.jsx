import { AlertTriangle } from "lucide-react";

/**
 * G1-I (X1-18) — barang di keranjang yang belum punya harga jual (harga umum, PT, dan pelanggan semuanya kosong). Server
 * menolak pesanannya, jadi dikatakan sebelum menekan simpan. Baris sample tidak dihitung; harga yang disembunyikan dari
 * pengguna (`price` kosong) atau belum selesai dimuat bukan "belum ada harga". PT yang menyalakan "Boleh menjual dengan
 * harga nol" tidak terkena.
 */
export function barangTanpaHarga(cart, linePrices, settings) {
  if (settings?.sales?.boleh_harga_nol === true) return [];
  return (cart || []).filter((it) => {
    const harga = linePrices?.[it.product.id]?.price;
    return !it.is_sample && harga != null && Number(harga) <= 0;
  });
}

export function HargaKosongNotice({ items }) {
  if (!items?.length) return null;
  return (
    <div data-testid="checkout-harga-kosong" role="alert" className="flex items-start gap-2 rounded-md bg-kn-warning-soft p-3 text-fs-12 text-kn-warning-text">
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <p>
        Harga <b>{items.map((it) => it.product.name).join(", ")}</b> belum ditetapkan. Minta MD mengisi harganya dulu, atau
        keluarkan barangnya dari keranjang.
      </p>
    </div>
  );
}
