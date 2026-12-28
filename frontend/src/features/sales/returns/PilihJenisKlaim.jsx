/** U06 (28 Des) — klaim barang cacat (pemasok atau mitra) dan klaim selisih hasil makloon satu tab di Retur; jenisnya dipilih di bilah.
 *  Tampil hanya bagi yang boleh membuka keduanya: Gudang hanya punya klaim makloon, Sales hanya klaim barang cacat. */
import FilterSelect from "../../../components/FilterSelect";
import { useAppNav } from "../../../context/AppNavContext";

const JENIS = [{ key: "return-claims", label: "Barang cacat" }, { key: "makloon-claims", label: "Selisih hasil makloon" }];

export default function PilihJenisKlaim({ jenis }) {
  const { canOpen, go } = useAppNav();
  if (!JENIS.every((j) => canOpen(j.key))) return null;
  return <FilterSelect testId="klaim-jenis" ariaLabel="Jenis klaim" value={jenis} options={JENIS} onChange={(v) => { if (v && v !== jenis) go(v); }} />;
}
