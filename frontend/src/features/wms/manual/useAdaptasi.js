/**
 * ADAPTASI P1c — status mode adaptasi PT konteks untuk layar gudang (spec §6.2 "Menu"): tab Barang Masuk Manual /
 * Barang Keluar Manual tampil HANYA bila mode adaptasi PT konteks aktif DAN pengguna punya izinnya
 * (`inventory.manual_in` / `inventory.manual_out`) — keduanya dari satu jawaban server:
 *
 *   GET /api/inventory/adaptasi/status → {aktif, entity_id, izin:{manual_in, manual_out, correct_roll},
 *                                         tujuan_keluar:[{kode, label, status_akhir, keterangan_wajib}]}
 *
 * Gagal tertutup: 503 `TUJUAN_KELUAR_TAK_TERBACA` (pengaturan tujuan tidak terbaca) atau galat lain = tab tidak tampil
 * dan `errorText` berisi kalimat server (lewat `apiErrorText`). 401/403 (tanpa izin lihat persediaan) = diam.
 * `enabled=false` (pengguna tanpa `inventory.view`) tidak memanggil server sama sekali.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText, isForbiddenError } from "../../../utils/apiError";

export default function useAdaptasi(selectedEntity, enabled = true) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(Boolean(enabled));
  const seq = useRef(0);

  const reload = useCallback(async () => {
    const my = ++seq.current;
    if (!enabled) { setData(null); setError(null); setLoading(false); return; }
    setLoading(true);
    try {
      const r = await axios.get(`${API}/inventory/adaptasi/status`);
      if (my !== seq.current) return;
      setData(r.data || null);
      setError(null);
    } catch (e) {
      if (my !== seq.current) return;
      setData(null);
      setError(e);
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [enabled]);

  useEffect(() => { reload(); }, [reload, selectedEntity]);

  const aktif = Boolean(data?.aktif);
  const diam = !error || isForbiddenError(error) || Number(error?.response?.status) === 401;
  return {
    data, loading, error, reload, aktif,
    bolehMasuk: aktif && Boolean(data?.izin?.manual_in),
    bolehKeluar: aktif && Boolean(data?.izin?.manual_out),
    tujuan: Array.isArray(data?.tujuan_keluar) ? data.tujuan_keluar : [],
    errorText: diam ? "" : apiErrorText(error, "Status mode adaptasi gagal dimuat."),
  };
}
