import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";

/**
 * PLG-T11 — daftar pelanggan Master Data. Umpan dasbor (`data.customers`) hanya memuat pelanggan yang boleh dipakai di
 * pemilih (tanpa nonaktif/digabung), sehingga tab Pelanggan memuat daftarnya sendiri dari `GET /customers` (bawaan:
 * aktif + nonaktif, tanpa digabung) — pelanggan nonaktif tetap terlihat dan bisa diaktifkan lagi.
 * `refreshKey` berganti setiap data master dimuat ulang (`loadAll` sesudah ubah/nonaktifkan/impor) → daftar ikut segar.
 * Sebelum terisi / bila gagal memakai `fallback`.
 */
export function useMasterCustomers({ enabled, entityId, refreshKey, fallback }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const params = { with_credit: false };
    if (entityId && entityId !== "all") params.entity_id = entityId;
    axios.get(`${API}/customers`, { params })
      .then((r) => { if (live) setRows(Array.isArray(r.data) ? r.data : (r.data?.items || [])); })
      .catch(() => { if (live) setRows(null); });
    return () => { live = false; };
  }, [enabled, entityId, refreshKey]);
  return rows || fallback;
}
