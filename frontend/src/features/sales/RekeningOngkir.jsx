/** PP-15 (PG-367) — rekening yang membayar ongkir retur. Tampil hanya bila dibayar dari kas atau bank; hanya satu rekening = terpilih sendiri. */
import CashAccountField from "../../components/CashAccountField";

/** Jenis kas dari akun bayar yang dipilih ("" = akun bawaan Pemetaan Akun). null = dibayar lewat hutang. */
export function jenisKasAkun(ctx, kode) {
  const k = kode || ctx?.pay_default || "";
  if (!k.startsWith("1-11")) return null;
  return { "1-1110": "kas_kecil", "1-1105": "kas_kasir" }[k] || "kas_besar";
}

export default function RekeningOngkir({ ctx, kode, entityId, value, onChange, testId }) {
  const jenis = jenisKasAkun(ctx, kode);
  if (!jenis || !entityId) return null;
  return <CashAccountField entityId={entityId} cashType={jenis} value={value} onChange={onChange} label="Dibayar dari rekening" testId={testId} />;
}
