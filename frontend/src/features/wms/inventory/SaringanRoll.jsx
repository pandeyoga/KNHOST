/**
 * SaringanRoll — saringan roll menurut barangnya (G3-A, keputusan pemilik G2): warna · grade · status · rak. Barang dan lot
 * dicari lewat kotak cari. Pilihan dari `GET /inventory/roll-filter-options` = yang memang ada di gudang yang boleh dilihat;
 * rak ditawarkan setelah satu gudang dipilih.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import { rollStatusLabel } from "./inventoryConstants";

const KOSONG = { warna: "", grade: "", status: "", bin_id: "" };

export function useSaringanRoll({ warehouseId = "", aktif: dipakai = true } = {}) {
  const [nilai, setNilai] = useState(KOSONG);
  const [pilihan, setPilihan] = useState(null);
  useEffect(() => {
    if (!dipakai) return undefined;
    let hidup = true;
    axios.get(`${API}/inventory/roll-filter-options`, { params: { location_view: 1, ...(warehouseId ? { warehouse_id: warehouseId } : {}) } })
      .then((r) => { if (hidup) setPilihan(r?.data || null); }).catch(() => { if (hidup) setPilihan(null); });
    return () => { hidup = false; };
  }, [warehouseId, dipakai]);
  useEffect(() => { setNilai((n) => (n.bin_id ? { ...n, bin_id: "" } : n)); }, [warehouseId]);   // rak milik satu gudang
  const ubah = useCallback((x) => setNilai((n) => ({ ...n, ...x })), []);
  const kosongkan = useCallback(() => setNilai(KOSONG), []);
  const param = useMemo(() => Object.fromEntries(Object.entries(nilai).filter(([, v]) => v)), [nilai]);
  return { nilai, ubah, kosongkan, pilihan, param, aktif: Object.keys(param).length > 0 };
}

export default function SaringanRoll({ saring, testId = "roll-saring" }) {
  const { nilai, ubah, pilihan } = saring;
  const daftar = [
    ["warna", "Warna", "Semua warna", pilihan?.warna],
    ["grade", "Grade", "Semua grade", (pilihan?.grade || []).map((g) => ({ key: g, label: `Grade ${g}` }))],
    ["status", "Status roll", "Semua status", (pilihan?.status || []).map((s) => ({ key: s, label: rollStatusLabel(s) }))],
    ["bin_id", "Rak", "Semua rak", pilihan?.rak],
  ];
  return daftar.map(([kunci, label, semua, list]) => (list || []).length > 0 && (
    <KNSelect key={kunci} data-testid={`${testId}-${kunci}`} aria-label={label} className="field w-auto" value={nilai[kunci]}
      onValueChange={(v) => ubah({ [kunci]: v ?? "" })} searchable={list.length > 9}
      options={[{ value: "", label: semua }, ...list.map((o) => ({ value: o.key, label: o.label }))]} />
  ));
}
