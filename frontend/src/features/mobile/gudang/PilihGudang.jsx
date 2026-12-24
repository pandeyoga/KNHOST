/** Pilihan gudang yang diingat di HP ini. `nilai` kosong = gudang pertama yang boleh dikerjakan akun ini. */
import { useEffect, useState } from "react";
import KNSelect from "../../../components/KNSelect";
import { useGudang } from "./bagian";

const KUNCI = "kn_hp_gudang";
export const gudangTeringat = () => { try { return localStorage.getItem(KUNCI) || ""; } catch { return ""; } };

export function useGudangKerja() {
  const { gudang, nama } = useGudang();
  const [id, setId] = useState(gudangTeringat);
  useEffect(() => { if (gudang.length && !gudang.some((g) => g.id === id)) setId(gudang[0].id); }, [gudang]);   // eslint-disable-line react-hooks/exhaustive-deps
  const pilih = (v) => { setId(v); try { localStorage.setItem(KUNCI, v); } catch { /* HP tanpa ruang simpan: pilihan hanya untuk layar ini */ } };
  return { id: gudang.some((g) => g.id === id) ? id : "", pilih, gudang, nama };
}

export default function PilihGudang({ nilai, onPilih, gudang, label = "Gudang", kecuali = "", testId = "hp-gudang", placeholder = "Pilih gudang" }) {
  return (
    <label className="block"><span className="field-label">{label}</span>
      <KNSelect className="kn-input-touch text-left" value={nilai} onValueChange={onPilih} placeholder={placeholder} data-testid={testId}
        options={gudang.filter((g) => g.id !== kecuali && g.is_active !== false).map((g) => ({ value: g.id, label: g.name }))} /></label>
  );
}
