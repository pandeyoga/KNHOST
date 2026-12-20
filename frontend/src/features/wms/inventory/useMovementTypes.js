/**
 * useMovementTypes — ADAPTASI P0: label jenis mutasi stok dari KATALOG SERVER (`GET /api/inventory/movement-types`,
 * sumbernya `backend/services/movement_catalog.py`). Dulu label tersebar di peta `inventoryConstants.jsx` dan di
 * riwayat roll; kini satu katalog — layar tidak menulis daftar label jenis mutasi sendiri.
 *
 *   const { types, label, loading } = useMovementTypes();
 *   label("manual_receipt")  // "Barang Masuk Manual"
 *
 * Hasil di-cache per modul (semua pemakai berbagi satu permintaan). Katalog gagal dimuat → label = kode mentah
 * (tidak pernah kosong); kode yang tidak ada di katalog → "Mutasi lain (<kode>)" dan baris tanpa jenis → "Mutasi
 * tanpa jenis", sama dengan server. Jenis `tampil_filter: false` (data lama/skrip uji) tetap berlabel tetapi tidak
 * ditawarkan di penyaring.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";

let cache = null;      // { code: {label, arah, fisik} } terakhir yang berhasil dimuat
let inflight = null;   // permintaan yang sedang berjalan (hindari permintaan ganda)

function toMap(data) {
  const rows = Array.isArray(data?.types) ? data.types : [];
  return Object.fromEntries(rows.filter((r) => r && r.code).map((r) => [r.code, {
    label: r.label || r.code, arah: r.arah ?? null, fisik: r.fisik !== false, tampil_filter: r.tampil_filter !== false,
  }]));
}

function loadCatalog() {
  if (cache) return Promise.resolve(cache);
  if (!inflight) {
    inflight = axios.get(`${API}/inventory/movement-types`)
      .then((res) => { cache = toMap(res.data); return cache; })
      .finally(() => { inflight = null; });
  }
  return inflight;
}

/** Buang cache (uji, atau sesudah katalog server berubah). */
export function invalidateMovementTypes() { cache = null; inflight = null; }

/** Pilihan penyaring "Jenis mutasi": "Semua jenis mutasi" lalu jenis katalog yang ditawarkan (urut label). */
export function movementTypeOptions(types) {
  const rows = Object.entries(types || {}).filter(([, t]) => t.tampil_filter !== false)
    .map(([value, t]) => ({ value, label: t.label || value }));
  rows.sort((a, b) => a.label.localeCompare(b.label, "id-ID"));
  return [{ value: "", label: "Semua jenis mutasi" }, ...rows];
}

export default function useMovementTypes() {
  const [types, setTypes] = useState(() => cache || {});
  const [loading, setLoading] = useState(!cache);
  useEffect(() => {
    let live = true;   // cache sudah ada → janji langsung selesai dengan cache (tanpa permintaan)
    loadCatalog()
      .then((map) => { if (live) { setTypes(map); setLoading(false); } })
      .catch(() => { if (live) setLoading(false); });   // galat: label = kode mentah
    return () => { live = false; };
  }, []);
  const label = useCallback((code) => {
    if (!code) return "Mutasi tanpa jenis";
    if (types[code]) return types[code].label;
    return Object.keys(types).length ? `Mutasi lain (${code})` : code;
  }, [types]);
  return { types, label, loading };
}
