import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";

// F-4b — deretan & rekomendasi kasir (dihitung dari riwayat pesanan). Setiap baris membawa harga yang berlaku untuk
// pelanggan yang dipilih (`harga`).
/** G5-B (S5) — semua deretan etalase PT itu, berurutan: [{id, jenis, nama, selesai, barang[]}]. */
export async function fetchSections(entityId, customerId = "") {
  const { data } = await axios.get(`${API}/pos/sections`, { params: { entity_id: entityId || undefined, customer_id: customerId || undefined } });
  return Array.isArray(data?.bagian) ? data.bagian : [];
}

export async function fetchRecommendations(customerId, entityId, limit = 10) {
  if (!customerId) return [];
  const { data } = await axios.get(`${API}/pos/recommendations`, { params: { customer_id: customerId, entity_id: entityId || undefined, limit } });
  return Array.isArray(data) ? data : [];
}

const HL_DEFAULT = { best_sellers: { enabled: true, window_days: 90 }, reorder: { enabled: true }, fbt: { enabled: true },
  featured: { enabled: true }, recommendation: { enabled: true } };
const hlCache = new Map();

/** Sorotan POS mana yang menyala untuk PT ini (Pusat Pengaturan › Tampilan, kunci `pos.*`). */
export function usePosHighlights(entityId) {
  const key = entityId || "";
  const [cfg, setCfg] = useState(hlCache.get(key) || HL_DEFAULT);
  useEffect(() => {
    let on = true;
    axios.get(`${API}/pos/highlights-config`, { params: { entity_id: entityId && entityId !== "all" ? entityId : undefined } })
      .then((r) => { hlCache.set(key, r.data); if (on) setCfg(r.data); }).catch(() => {});
    return () => { on = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return cfg;
}

export async function fetchFrequentlyBoughtTogether(productId, entityId, limit = 6, customerId = "") {
  if (!productId) return [];
  const { data } = await axios.get(`${API}/pos/frequently-bought-together`, { params: { product_id: productId, entity_id: entityId || undefined, customer_id: customerId || undefined, limit } });
  return Array.isArray(data) ? data : [];
}

export async function fetchSubstitutes(productId, entityId, limit = 6, customerId = "") {
  if (!productId) return [];
  const { data } = await axios.get(`${API}/pos/substitutes`, { params: { product_id: productId, entity_id: entityId || undefined, customer_id: customerId || undefined, limit } });
  return Array.isArray(data) ? data : [];
}

/** Normalisasi baris rekomendasi -> objek product yang dipahami addToCart(). */
export function recToProduct(r) {
  return {
    id: r.product_id,
    name: r.product_name,
    sku: r.sku,
    price: r.price,
    image: r.image,
    base_unit: r.base_unit,
    category: r.category,
    color: r.color,
    warna_hex: r.warna_hex,
    grade: r.grade,
    available_qty: r.available_qty,
    ...(r.versi_warna ? { versi_warna: r.versi_warna } : {}),   // VP-3 — versinya ditentukan server saat ditambahkan
  };
}
