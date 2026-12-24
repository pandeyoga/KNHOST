/** ColorChip — kotak kecil contoh warna (hex). Dipakai pencari Pantone, daftar warna, dan isi pesanan khusus. */
export function ColorChip({ hex, size = 16, className = "" }) {
  return (
    <span
      className={`inline-block shrink-0 rounded-[5px] border border-kn-divider ${className}`}
      style={{ width: size, height: size, backgroundColor: hex || "white" }}
    />
  );
}
