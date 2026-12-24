/**
 * Button — tombol baku, EMPAT jenis (docs/gelombang-besar/KOMPONEN.md §1).
 *
 *   <Button jenis="utama" icon={Plus} onClick={buat} testId="so-buat">Buat pesanan</Button>
 *
 * jenis: "utama" (biru, satu per layar) · "biasa" (putih bergaris, bawaan) · "bahaya" (merah: hapus/batalkan) ·
 *        "teks" (tanpa kotak, untuk tautan kecil).
 * kecil = 28 px (di dalam baris/kartu; di HP tetap 44 px) · icon = ikon lucide di kiri · sibuk = ikon berputar + terkunci.
 * Bawaan `type="button"` supaya tidak ikut mengirim form. Prop lain diteruskan ke <button>.
 */
import { forwardRef } from "react";
import { Loader2 } from "lucide-react";

const KELAS = { utama: "primary-button", biasa: "secondary-button", bahaya: "danger-button", teks: "ghost-button" };

const Button = forwardRef(function Button(
  { jenis = "biasa", kecil = false, icon: Icon = null, sibuk = false, testId, className = "", type = "button", disabled, children, ...sisa }, ref) {
  const I = sibuk ? Loader2 : Icon;
  const kelas = [KELAS[jenis] || KELAS.biasa, kecil && "btn-sm", className].filter(Boolean).join(" ");
  return (
    <button ref={ref} type={type} data-testid={testId} disabled={disabled || sibuk} aria-busy={sibuk || undefined}
      className={kelas} {...sisa}>
      {I ? <I size={kecil ? 14 : 16} className={sibuk ? "animate-spin" : undefined} aria-hidden="true" /> : null}
      {children}
    </button>
  );
});
export default Button;

/** Tombol ikon saja — `label` WAJIB (dibaca pembaca layar + jadi keterangan saat disorot). */
export function IconButton({ icon: Icon, label, kecil = false, testId, className = "", type = "button", ...sisa }) {
  return (
    <button type={type} aria-label={label} title={label} data-testid={testId}
      className={`icon-button${kecil ? " btn-sm" : ""}${className ? ` ${className}` : ""}`} {...sisa}>
      <Icon size={kecil ? 14 : 16} aria-hidden="true" />
    </button>
  );
}
