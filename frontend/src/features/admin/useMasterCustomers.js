import { useEffect, useMemo, useRef } from "react";
import { usePagedList } from "../../hooks/usePagedList";

/** Kolom Unduh CSV daftar pelanggan Master Data (INV-UI-07: daftar berhalaman wajib bisa diunduh). */
export const MASTER_CUSTOMER_CSV = [
  { key: "code", header: "Kode" },
  { key: "name", header: "Nama toko / brand" },
  { key: "pic_name", header: "PIC" },
  { key: "phone", header: "HP" },
  { key: "city", header: "Kota" },
  { key: "segment", header: "Segmen" },
  { key: "assigned_sales_name", header: "Sales" },
  { header: "Status", get: (r) => r.status || "active" },
];

/** Kolom Unduh CSV daftar produk Master Data (seluruh hasil saringan, bukan hanya halaman yang tampil). */
export const MASTER_PRODUCT_CSV = [
  { key: "sku", header: "SKU" },
  { key: "name", header: "Nama" },
  { key: "category", header: "Kategori" },
  { header: "Grade", get: (r) => r.grade || r.variant_attrs?.grade || "" },
  { header: "Warna", get: (r) => r.color_name || r.color || "" },
  { key: "base_unit", header: "Satuan" },
  { key: "price", header: "Harga" },
  { header: "Status", get: (r) => r.status || "active" },
];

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
