import { useEffect, useMemo, useRef } from "react";
import { usePagedList } from "../../hooks/usePagedList";

/**
 * PLG-T11 — daftar pelanggan Master Data, BERHALAMAN di server (`GET /customers?page&page_size&q`, kolom pencarian
 * tab = `q`). Umpan dasbor (`data.customers`) hanya memuat pelanggan yang boleh dipakai di pemilih (tanpa
 * nonaktif/digabung), jadi tab memuat daftarnya sendiri: bawaan server aktif + nonaktif tanpa digabung — pelanggan
 * nonaktif tetap bisa ditemukan dan diaktifkan lagi, dan daftar tidak terpotong diam-diam (D4).
 * `refreshKey` berganti tiap data master dimuat ulang (`loadAll` sesudah ubah/nonaktifkan/impor) → halaman yang sama
 * dimuat ulang. Gagal memuat = `error` terisi dan baris kosong (TIDAK jatuh ke umpan dasbor yang tersaring).
 * Mengembalikan daftar usePagedList (`items`, `loading`, `error`, `refresh`, pager).
 */
export function useMasterCustomers({ enabled, entityId, refreshKey, search }) {
  const params = useMemo(() => {
    const p = { with_credit: false };
    if (entityId && entityId !== "all") p.entity_id = entityId;
    return p;
  }, [entityId]);
  const paged = usePagedList("/customers", { pageSize: 20, params, search, enabled });
  const { refresh } = paged;
  const awal = useRef(refreshKey);
  useEffect(() => {
    if (awal.current === refreshKey) return;   // pemuatan pertama sudah dilakukan usePagedList
    awal.current = refreshKey;
    refresh();
  }, [refreshKey, refresh]);
  return paged;
}
