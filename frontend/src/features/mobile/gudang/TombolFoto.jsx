/**
 * TombolFoto — tombol yang langsung membuka kamera belakang HP. `onFoto(berkas[])` dipanggil sesudah foto diambil.
 * Memakai isian berkas bawaan HP, jadi jalan di Android dan iPhone tanpa izin kamera tambahan.
 */
import { Camera } from "lucide-react";

const KELAS = { utama: "primary-button btn-primary-cta", biasa: "secondary-button" };   // sama dengan components/Button

export default function TombolFoto({ onFoto, children = "Foto surat jalan", jenis = "utama", banyak = false, testId = "tombol-foto" }) {
  return (
    <label className={`${KELAS[jenis]} btn-touch cursor-pointer justify-center`} data-testid={testId}>
      <Camera size={20} aria-hidden="true" /> {children}
      <input type="file" accept="image/*" capture="environment" multiple={banyak} className="sr-only" data-testid={`${testId}-isian`}
        onChange={(e) => { const berkas = Array.from(e.target.files || []); e.target.value = ""; if (berkas.length) onFoto(berkas); }} />
    </label>
  );
}
