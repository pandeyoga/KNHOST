/**
 * SaringanGudang — saringan "Gudang" di bilah tabel layar gudang. Gudangnya sudah dipilih di bilah atas, jadi:
 *   * bilah atas menunjuk satu gudang → saringan ini tidak tampil (dan pilihan lama yang tertinggal dikosongkan);
 *   * bilah atas menunjuk satu lokasi → hanya gudang di lokasi itu yang ditawarkan.
 *
 *   <SaringanGudang testId="grn-wh" value={gudang} onChange={setGudang} warehouses={warehouses} />
 *   <SaringanGudang testId="inbound-wh" value={gudang} onChange={setGudang} options={warehouseOptions(rows, gudang)} />
 *
 * `kosong` = nilai "semua gudang" milik layarnya (bawaan ""). Di luar menu gudang perilakunya sama dengan saringan biasa.
 */
import { useEffect } from "react";
import { useEntityScope } from "../context/EntityScopeContext";
import FilterSelect from "./FilterSelect";

export default function SaringanGudang({ value, onChange, warehouses, options, kosong = "", testId, ariaLabel = "Gudang", className = "" }) {
  const { gudangTunggal, gudangIds } = useEntityScope() || {};
  const tertinggal = Boolean(gudangTunggal) && Boolean(value) && value !== kosong;
  useEffect(() => { if (tertinggal) onChange?.(kosong); }, [tertinggal]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (gudangTunggal) return null;
  const opsi = (options || (warehouses || []).map((w) => ({ key: w.id, label: w.name || w.city || w.code || "Gudang tanpa nama" })))
    .map((o) => ({ ...o, key: o.key ?? o.value }))
    .filter((o) => o.key && o.key !== kosong && (!gudangIds || gudangIds.includes(o.key) || o.key === value));
  return (
    <FilterSelect testId={testId} ariaLabel={ariaLabel} className={className} value={value ?? kosong} onChange={(v) => onChange?.(v ?? kosong)}
      options={[{ key: kosong, label: "Semua gudang" }, ...opsi]} />
  );
}
