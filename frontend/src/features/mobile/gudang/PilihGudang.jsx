/** Pilihan gudang yang diingat di HP ini. `nilai` kosong = gudang pertama yang boleh dikerjakan akun ini. */
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import { useGudang } from "./bagian";

const KUNCI = "kn_hp_gudang";
export const gudangTeringat = () => { try { return localStorage.getItem(KUNCI) || ""; } catch { return ""; } };

/** `gudang` = tempat akun ini boleh bekerja (lokasi tugasnya); `semua` = seluruh gudang, untuk tujuan kiriman. Bawaan = lokasi kerjanya. */
export function useGudangKerja() {
  const { gudang: semua, nama, siap } = useGudang();
  const [lokasi, setLokasi] = useState(null);
  const [id, setId] = useState(gudangTeringat);
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/location-scope`).then((r) => { if (hidup) setLokasi(r.data || {}); }).catch(() => { if (hidup) setLokasi({}); });
    return () => { hidup = false; };
  }, []);
  const gudang = useMemo(() => (!lokasi ? [] : Array.isArray(lokasi.warehouse_ids) ? semua.filter((g) => lokasi.warehouse_ids.includes(g.id)) : semua), [semua, lokasi]);
  useEffect(() => {
    if (!gudang.length || gudang.some((g) => g.id === id)) return;
    setId((gudang.find((g) => (lokasi?.home_warehouse_ids || []).includes(g.id)) || gudang[0]).id);
  }, [gudang]);   // eslint-disable-line react-hooks/exhaustive-deps
  const boleh = useCallback((g) => gudang.some((x) => x.id === g), [gudang]);
  const pilih = (v) => { setId(v); try { localStorage.setItem(KUNCI, v); } catch { /* HP tanpa ruang simpan: pilihan hanya untuk layar ini */ } };
  return { id: gudang.some((g) => g.id === id) ? id : "", pilih, gudang, semua, nama, boleh, siap: siap && lokasi !== null };
}

export default function PilihGudang({ nilai, onPilih, gudang, label = "Gudang", kecuali = "", testId = "hp-gudang", placeholder = "Pilih gudang" }) {
  return (
    <label className="block"><span className="field-label">{label}</span>
      <KNSelect className="kn-input-touch text-left" value={nilai} onValueChange={onPilih} placeholder={placeholder} data-testid={testId}
        options={gudang.filter((g) => g.id !== kecuali && g.is_active !== false).map((g) => ({ value: g.id, label: g.name }))} /></label>
  );
}
