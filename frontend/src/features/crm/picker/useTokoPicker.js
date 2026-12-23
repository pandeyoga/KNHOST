import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";

export const JEDA_CARI_MS = 300;

/**
 * PLB-T3 — halaman toko dari `GET /api/customer-picker` (cari di server). Cari berjeda 300 ms; jawaban basi
 * (pencarian lama yang datang terlambat) dibuang. `aktif=false` = belum minta apa pun (daftar tertutup).
 */
export default function useTokoPicker({ entityId = "", aktif = true, pageSize = 30 } = {}) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const seq = useRef(0);

  const muat = useCallback(async (kata, hal) => {
    const id = ++seq.current;
    setLoading(true); setError("");
    try {
      const r = await axios.get(`${API}/customer-picker`, {
        params: { q: kata, page: hal, page_size: pageSize, ...(entityId && entityId !== "all" ? { entity_id: entityId } : {}) } });
      if (id !== seq.current) return;
      const d = r.data || {};
      setItems((cur) => (hal === 1 ? d.items || [] : [...cur, ...(d.items || [])]));
      setHasMore(!!d.has_more); setPage(hal);
    } catch (e) {
      if (id === seq.current) { setError(apiErrorText(e, "Daftar toko gagal dimuat.")); if (hal === 1) setItems([]); setHasMore(false); }
    } finally { if (id === seq.current) setLoading(false); }
  }, [entityId, pageSize]);

  useEffect(() => {
    if (!aktif) return undefined;
    if (!q.trim()) { muat("", 1); return undefined; }   // daftar awal / kolom dikosongkan: langsung
    const t = setTimeout(() => { muat(q.trim(), 1); }, JEDA_CARI_MS);
    return () => clearTimeout(t);
  }, [aktif, q, muat]);

  const muatLagi = useCallback(() => muat(q.trim(), page + 1), [muat, q, page]);
  const muatUlang = useCallback(() => muat(q.trim(), 1), [muat, q]);   // PLB-T8 — sesudah ajukan/batalkan permintaan pegang
  return { q, setQ, items, hasMore, loading, error, muatLagi, muatUlang };
}
