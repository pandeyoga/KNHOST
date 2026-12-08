import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../services/apiClient";
import { LIVE_FRESH_MS, useLive } from "./useLive";

/**
 * usePagedList — P2 server-side pagination hook (kontrak {items,total,page,page_size,has_more}).
 *
 * Fitur:
 *  - fetch halaman via ?page=&page_size=&q=  (plus params filter tambahan)
 *  - state loading / error / empty
 *  - debounced search (default 350ms) → reset ke halaman 1
 *  - auto reset ke halaman 1 saat params filter berubah
 *  - kompatibel mundur: bila BE balikan array telanjang, tetap ditangani.
 *  - `fetchAll()` (FASE P6) → seluruh baris hasil filter, untuk Unduh CSV.
 *  - DS-T7 `live: [topik…]` (spec §5.6-3) → sinyal seketika yang cocok memuat ulang DIAM (`refresh({quiet: true})`):
 *    tanpa `loading`, halaman/pencarian/saringan tetap, gagal tidak mengosongkan daftar, data sama tidak menyentuh
 *    state; id baris yang baru muncul ada di `freshIds` selama 3 dtk (layar memberi kelas `kn-live-fresh`).
 *
 * @param {string} endpoint  path relatif setelah /api, mis. "/inventory/rolls"
 * @param {object} opts      { pageSize, params, search, enabled, debounceMs, live }
 */

//: Sama dengan `MAX_PAGE_SIZE` di backend/pagination.py. Dipakai `fetchAll` supaya
//: jumlah permintaan seminimal mungkin (5.000 baris → 25 permintaan, bukan 250).
const MAX_PAGE_SIZE = 200;
//: Batas aman: daftar sebesar ini sudah pasti bukan yang dimaksud pengguna saat menekan
//: "Unduh". Tanpa batas, satu klik pada filter yang salah bisa menggantung peramban
//: tanpa kabar. Bila tercapai, pemanggil diberi tahu lewat `onProgress` (capped=true).
const FETCH_ALL_HARD_CAP = 50000;

const idBaris = (it) => (it && it.id !== undefined && it.id !== null && it.id !== "" ? String(it.id) : null);
const samaJson = (a, b) => {
  try { return JSON.stringify(a) === JSON.stringify(b); } catch (_) { return false; }
};

export function usePagedList(endpoint, opts = {}) {
  const {
    pageSize: initialSize = 20,
    params = {},
    search = "",
    enabled = true,
    debounceMs = 350,
    live,
  } = opts;

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialSize);
  const [hasMore, setHasMore] = useState(false);
  const [raw, setRaw] = useState(null);   // G4-A — badan jawaban utuh (kunci di luar amplop, mis. `totals` jadwal tagihan)
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [debSearch, setDebSearch] = useState(search);
  const [freshIds, setFreshIds] = useState(() => new Set());   // DS-T7 — id baris baru dari muat ulang diam

  const paramsKey = useMemo(() => JSON.stringify(params || {}), [params]);
  const debTimer = useRef(null);
  const reqSeq = useRef(0);
  // DS-T7 — daftar yang sedang tampil + kunci permintaannya. Muat ulang diam hanya membandingkan (baris baru, data sama)
  // bila kuncinya sama: jawaban untuk halaman/saringan lain bukan "baris baru".
  const shown = useRef({ key: null, items: [], raw: null });
  const freshTimer = useRef(null);

  const clearFresh = useCallback(() => {
    if (freshTimer.current) clearTimeout(freshTimer.current);
    freshTimer.current = null;
    setFreshIds((cur) => (cur.size ? new Set() : cur));
  }, []);
  const markFresh = useCallback((list, before) => {
    const lama = new Set(before.map(idBaris).filter(Boolean));
    const baru = list.map(idBaris).filter((id) => id && !lama.has(id));
    if (!baru.length) return;
    setFreshIds((cur) => new Set([...cur, ...baru]));
    if (freshTimer.current) clearTimeout(freshTimer.current);
    freshTimer.current = setTimeout(() => {
      freshTimer.current = null;
      setFreshIds(new Set());
    }, LIVE_FRESH_MS);
  }, []);
  useEffect(() => () => { if (freshTimer.current) clearTimeout(freshTimer.current); }, []);

  // Debounce search input.
  useEffect(() => {
    if (debTimer.current) clearTimeout(debTimer.current);
    debTimer.current = setTimeout(() => setDebSearch(search), debounceMs);
    return () => debTimer.current && clearTimeout(debTimer.current);
  }, [search, debounceMs]);

  // Reset ke halaman 1 saat query pencarian / filter / ukuran halaman berubah.
  useEffect(() => { setPage(1); }, [debSearch, paramsKey, pageSize]);

  // `callOpts.quiet` (DS-T7) = muat ulang diam: tanpa `setLoading(true)`; gagal → daftar, total, raw, dan galat tetap
  // (bila daftar di layar milik permintaan yang sama; selain itu jalur galat biasa).
  // Tanpa argumen (atau dipanggil sebagai penangan klik) = muat biasa seperti dulu.
  const fetchPage = useCallback(async (callOpts) => {
    if (!enabled) return;
    const quiet = Boolean(callOpts && callOpts.quiet === true);
    const seq = ++reqSeq.current;   // guard urutan respons (hindari data basi)
    const key = JSON.stringify([endpoint, page, pageSize, debSearch, paramsKey]);
    if (!quiet) setLoading(true);
    try {
      const res = await axios.get(`${API}${endpoint}`, {
        params: {
          ...(JSON.parse(paramsKey) || {}),
          page,
          page_size: pageSize,
          ...(debSearch ? { q: debSearch } : {}),
        },
      });
      if (seq !== reqSeq.current) return;   // respons kadaluarsa → abaikan
      const d = res.data;
      const list = Array.isArray(d) ? d : (Array.isArray(d?.items) ? d.items : []);
      const sameList = shown.current.key === key;
      if (quiet && sameList && samaJson(d, shown.current.raw)) {
        setError("");
        return;   // tidak ada yang berubah: identitas items/raw tetap, layar tidak dirender ulang
      }
      // Muat biasa, atau muat diam yang menggantikan muat halaman/saringan lain: sorot daftar lama tidak berlaku lagi.
      if (!quiet || !sameList) clearFresh();
      else markFresh(list, shown.current.items);
      shown.current = { key, items: list, raw: d };
      setRaw(d);
      setItems(list);
      if (Array.isArray(d)) {
        setTotal(d.length);
        setHasMore(false);
      } else {
        setTotal(Number.isFinite(d?.total) ? d.total : list.length);
        setHasMore(Boolean(d?.has_more));
      }
      setError("");
    } catch (e) {
      if (seq !== reqSeq.current) return;
      // Diam hanya bila daftar di layar milik permintaan yang sama: daftar yang baik tidak diganti galat / kosong.
      // Muat diam yang menggantikan muat halaman/pencarian/saringan lain lalu gagal → jalur galat biasa (tanpa itu
      // layar menulis "halaman 2" dengan baris halaman 1 tanpa galat).
      if (quiet && shown.current.key === key) return;
      shown.current = { key: null, items: [], raw: null };
      setError(e.response?.data?.detail || "Gagal memuat data.");
      setRaw(null);
      setItems([]);
      setTotal(0);
      setHasMore(false);
    } finally {
      // Juga untuk muat diam: bila ia menggantikan muat biasa yang masih berjalan, spinner-nya harus tetap padam.
      if (seq === reqSeq.current) setLoading(false);
    }
  }, [endpoint, page, pageSize, debSearch, paramsKey, enabled, clearFresh, markFresh]);

  useEffect(() => { fetchPage(); }, [fetchPage]);

  // DS-T7 — sinyal seketika yang cocok → muat ulang diam (digabung 600 ms, satu berjalan, tab tersembunyi menunggu).
  const liveTopics = Array.isArray(live) ? live : [];
  useLive(liveTopics, () => fetchPage({ quiet: true }), { enabled: Boolean(enabled) && liveTopics.length > 0 });

  /**
   * SELURUH baris hasil filter — untuk "Unduh CSV → Semua hasil filter" (FASE P6).
   *
   * KENAPA MENYUSURI ENDPOINT DAFTAR YANG SAMA, bukan endpoint `/export.csv` baru:
   * endpoint ekspor tersendiri menciptakan **dua sumber kebenaran untuk satu filter**.
   * Begitu filter di layar berubah dan query di endpoint ekspor tidak, berkas unduhan
   * berisi jumlah baris yang BERBEDA dari yang dilihat pengguna — dan tak ada yang tahu
   * sampai seseorang menyelisihkan angkanya. Di sini `endpoint`, `params`, dan `q` yang
   * dipakai **persis sama** dengan yang dipakai `fetchPage`, jadi paritas filter bukan
   * sesuatu yang harus dijaga: ia mustahil melenceng.
   *
   * TIDAK menyentuh `page`/`items` milik komponen — daftar di layar tidak boleh bergeser
   * hanya karena pengguna mengunduh.
   *
   * @param {(done:number,total:number)=>void} [onProgress]
   * @param {() => boolean} [isCancelled] dipanggil tiap halaman; true = berhenti
   * @returns {Promise<Array>} baris (urutannya sama dengan urutan di layar)
   */
  const fetchAll = useCallback(async ({ onProgress, isCancelled } = {}) => {
    const baseParams = JSON.parse(paramsKey) || {};
    const out = [];
    let p = 1;
    for (;;) {
      const res = await axios.get(`${API}${endpoint}`, {
        params: {
          ...baseParams,
          page: p,
          page_size: MAX_PAGE_SIZE,
          ...(debSearch ? { q: debSearch } : {}),
        },
      });
      const d = res.data;
      const bare = Array.isArray(d);
      const list = bare ? d : (Array.isArray(d?.items) ? d.items : []);
      out.push(...list);

      const grandTotal = bare
        ? out.length
        : (Number.isFinite(d?.total) ? d.total : out.length);
      if (typeof onProgress === "function") onProgress(out.length, grandTotal);

      const more = bare ? false : Boolean(d?.has_more);
      if (!more || list.length === 0) break;
      if (typeof isCancelled === "function" && isCancelled()) break;
      if (out.length >= FETCH_ALL_HARD_CAP) break;
      p += 1;
    }
    return out;
  }, [endpoint, paramsKey, debSearch]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return {
    items, total, page, pageSize, hasMore, loading, error, totalPages, raw,
    setPage, setPageSize,
    next: () => setPage((p) => (hasMore ? p + 1 : p)),
    prev: () => setPage((p) => Math.max(1, p - 1)),
    refresh: fetchPage,
    fetchAll,
    isEmpty: !loading && items.length === 0,
    freshIds,
  };
}

export default usePagedList;
