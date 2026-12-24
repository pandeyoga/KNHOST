/**
 * TitikWarna (gelombang besar G5-B, S16) — SATU titik warna barang untuk semua layar: tombol warna, kartu produk, keranjang,
 * daftar pilih barang, pesanan khusus.
 *
 *   <TitikWarna barang={produk} />                    warna dari `warna_hex` kiriman server (Pustaka Warna)
 *   <TitikWarna hex={w.hex} nama={w.name} />          warna yang sudah diketahui
 *   <DeretWarna barang={varian} />                    titik beberapa varian di kartu produk ("+3" bila lebih)
 *
 * Warna yang belum punya padanan di Pustaka Warna = titik bergaris putus dengan namanya (sorot/pembaca layar), jadi tidak
 * pernah tampak sebagai warna yang salah. Padanannya diatur di Produk & Harga › Pustaka Warna › Cocokkan Warna.
 */
const HEX = /^#?[0-9a-f]{6}$/i;

/** Warna tampil satu barang ("" = belum diketahui). `color_hex` = warna yang diisi di master barang itu sendiri. */
export function hexBarang(barang) {
  const h = String(barang?.color_hex || barang?.warna_hex || barang?.color_ref?.hex || "").trim();
  if (!HEX.test(h)) return "";
  return h.startsWith("#") ? h : `#${h}`;
}

export default function TitikWarna({ barang = null, hex, nama, ukuran = 14, className = "", testId }) {
  const isi = hex === undefined ? hexBarang(barang) : hexBarang({ color_hex: hex });
  const label = nama ?? barang?.color ?? "";
  if (!isi && !label) return null;
  const teks = isi ? label : `${label} (warnanya belum dicocokkan)`;
  return (
    <span role="img" aria-label={`Warna ${teks}`} title={teks} data-testid={testId} data-warna={isi || "belum"}
      className={`inline-block shrink-0 rounded-full border align-middle ${isi ? "border-kn-field-border" : "border-dashed border-kn-text-2 bg-white"} ${className}`.trim()}
      style={{ width: ukuran, height: ukuran, ...(isi ? { backgroundColor: isi } : {}) }} />
  );
}

/** Titik warna varian satu artikel, tanpa warna kembar. */
export function DeretWarna({ barang = [], maks = 6, ukuran = 14, testId, className = "" }) {
  const unik = [...new Map(barang.filter((b) => b?.color).map((b) => [String(b.color).toLowerCase(), b])).values()];
  // Warna yang sudah diketahui didahulukan supaya deret tidak penuh titik bergaris.
  unik.sort((a, b) => Number(!hexBarang(a)) - Number(!hexBarang(b)));
  if (!unik.length) return null;
  return (
    <span data-testid={testId} className={`inline-flex items-center gap-1 ${className}`.trim()}>
      {unik.slice(0, maks).map((b) => <TitikWarna key={b.id || b.color} barang={b} ukuran={ukuran} />)}
      {unik.length > maks && <span className="text-fs-12 text-kn-text-2">+{unik.length - maks}</span>}
    </span>
  );
}
