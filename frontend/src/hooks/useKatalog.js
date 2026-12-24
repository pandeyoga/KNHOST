import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";

const UKURAN_MAKS = 100;   // sekali minta (server menerima sampai 200)

/** Barang lengkap (stok, harga, warna) untuk daftar id tertentu — mis. isi "Sering dibeli" atau barang dari tautan.
 *  `params.jalur: "/products"` = harga menurut PT aktif (formulir dokumen); bawaan katalog = harga umum. */
export async function ambilBarang(ids = [], { jalur = "/products/katalog", ...params } = {}) {
  const unik = [...new Set(ids.filter(Boolean))];
  const hasil = [];
  for (let i = 0; i < unik.length; i += UKURAN_MAKS) {
    const r = await axios.get(`${API}${jalur}`, {
      params: { ...(jalur === "/products" ? { include_superseded: true } : { tergantikan: true, per: "barang" }), ...params, ids: unik.slice(i, i + UKURAN_MAKS).join(","), page: 1, page_size: UKURAN_MAKS } });
    hasil.push(...(r.data?.items || (Array.isArray(r.data) ? r.data : [])));
  }
  return hasil;
}

/** Isi panel saringan katalog dari `facets` POS → parameter server. */
export const saringanKatalog = (f = {}) => ({
  category: (f.categories || []).join("|"), grade: (f.grades || []).join("|"), color: (f.colors || []).join("|"),
  design_code: (f.designCodes || []).join("|"), pattern_category: (f.patternCats || []).join("|"),
  design_category: (f.designCats || []).join("|"), harga_min: f.priceMin || "", harga_max: f.priceMax || "",
  stok: { available: "ada", low: "rendah" }[f.availability] || "", sort: f.sort && f.sort !== "relevance" ? f.sort : "",
});

/**
 * G5-D — daftar "Muat lagi" dari server (`jalur` berhalaman apa pun): cari dan saringan dikerjakan server, halaman
 * berikutnya ditambahkan di bawah. Dipakai katalog POS (`useKatalog`) dan daftar kartu di HP.
 * `params` berubah → mulai lagi dari halaman 1 (berjeda `tunda` ms, kecuali muat pertama); jawaban yang terlambat dibuang.
 * `segar` berubah (data layar dimuat ulang sesudah membuat pesanan, dsb.) → muat ulang diam, kartu yang tampil tetap.
 */
export function useDaftarLanjut({ jalur, params = {}, pageSize = 12, aktif = true, tunda = 300, segar = null } = {}) {
  const [hasil, setHasil] = useState({ items: [], total: 0, totalVarian: 0, siteStock: null, page: 0, hasMore: false });
  const [loading, setLoading] = useState(aktif);
  const [error, setError] = useState("");
  const seq = useRef(0);
  const pertama = useRef(true);
  const terbuka = useRef(0);   // halaman yang sudah tampil
  const kunci = JSON.stringify(Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null && v !== false)));

  const muat = useCallback(async (hal, { diam = false, ukuran = pageSize } = {}) => {
    const id = ++seq.current;
    if (!diam) setLoading(true);
    try {
      const r = await axios.get(`${API}${jalur}`, { params: { ...JSON.parse(kunci), page: hal, page_size: ukuran } });
      if (id !== seq.current) return;
      const d = Array.isArray(r.data) ? { items: r.data, total: r.data.length } : r.data || {};
      const baru = Array.isArray(d.items) ? d.items : [];
      terbuka.current = Math.max(1, Math.round((hal * ukuran) / pageSize));
      setHasil((h) => ({
        items: hal === 1 ? baru : [...h.items, ...baru], total: d.total || 0, totalVarian: d.total_varian || 0,
        siteStock: d.site_stock ? { ...(hal === 1 ? {} : h.siteStock || {}), ...d.site_stock } : null, hasMore: Boolean(d.has_more) }));
      setError("");
    } catch (e) {
      if (id !== seq.current || diam) return;   // muat ulang diam yang gagal tidak mengosongkan daftar
      setError(apiErrorText(e, "Daftar gagal dimuat."));
      if (hal === 1) setHasil({ items: [], total: 0, totalVarian: 0, siteStock: null, hasMore: false });
    } finally { if (id === seq.current) setLoading(false); }
  }, [jalur, kunci, pageSize]);

  useEffect(() => {
    if (!aktif) return undefined;
    if (pertama.current) { pertama.current = false; muat(1); return undefined; }
    setLoading(true);
    const t = setTimeout(() => muat(1), tunda);
    return () => clearTimeout(t);
  }, [aktif, muat, tunda]);

  const muatUlang = useCallback(() => {
    const kali = Math.min(Math.max(1, terbuka.current), Math.max(1, Math.floor(UKURAN_MAKS / pageSize)));
    return muat(1, { diam: true, ukuran: kali * pageSize });
  }, [muat, pageSize]);
  const segarAwal = useRef(segar);
  useEffect(() => {
    if (segarAwal.current === segar || !aktif) return;
    segarAwal.current = segar;
    if (terbuka.current) muatUlang();
  }, [segar, aktif, muatUlang]);

  const muatLagi = useCallback(() => muat(terbuka.current + 1), [muat]);
  return { ...hasil, loading, error, muatLagi, muatUlang };
}

/** Katalog barang (`GET /api/products/katalog`). Dulu layar menerima SEMUA barang dari dasbor lalu menyaring di peramban. */
export const useKatalog = (opsi = {}) => useDaftarLanjut({ ...opsi, jalur: "/products/katalog" });

const KOSONG = { categories: [], grades: [], colors: [], colorHex: {}, designCodes: [], patternCats: [], designCats: [], colorsTotal: 0 };

/** Nilai yang tersedia di panel saringan (`GET /api/products/katalog/saringan`). Gagal → panel tanpa pilihan, katalog tetap jalan. */
export function useSaringanKatalog({ customerId = "", jual = true, aktif = true } = {}) {
  const [opts, setOpts] = useState(KOSONG);
  useEffect(() => {
    if (!aktif) return undefined;
    let live = true;
    axios.get(`${API}/products/katalog/saringan`, { params: { jual, ...(customerId ? { customer_id: customerId } : {}) } })
      .then((r) => {
        const d = r.data || {};
        if (live) setOpts({ categories: d.categories || [], grades: d.grades || [], colors: d.colors || [], colorHex: d.color_hex || {},
          designCodes: d.design_codes || [], patternCats: d.pattern_categories || [], designCats: d.design_categories || [],
          colorsTotal: d.colors_total || 0 });
      }).catch(() => { if (live) setOpts(KOSONG); });
    return () => { live = false; };
  }, [customerId, jual, aktif]);
  return opts;
}

/** Pelanggan yang dipilih di sesi ini (kunjungan ulang halaman) — diambil per id karena dasbor tidak lagi memuat semua toko. */
export async function ambilPelanggan(id) {
  if (!id) return null;
  try {
    const r = await axios.get(`${API}/customers`, { params: { for_order: true, ids: id } });
    return (Array.isArray(r.data) ? r.data : []).find((c) => c.id === id) || null;
  } catch { return null; }   // tidak terbaca → pengguna memilih lagi di gerbang "Mulai jualan"
}

/** Peta barang untuk baris yang hanya membawa id (mis. "Sering dibeli"). */
export function useBarangPerId(ids = [], params = {}) {
  const kunci = [...new Set(ids.filter(Boolean))].sort().join(",");
  const saring = JSON.stringify(params);
  const [rows, setRows] = useState([]);
  useEffect(() => {
    if (!kunci) { setRows([]); return undefined; }
    let live = true;
    ambilBarang(kunci.split(","), JSON.parse(saring)).then((r) => { if (live) setRows(r); }).catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [kunci, saring]);
  return useMemo(() => Object.fromEntries(rows.map((p) => [p.id, p])), [rows]);
}

/**
 * Barang yang sudah dikenal sebuah formulir: yang dipilih lewat `ProductSelect` (`ingat(barang)`) + barang pada baris yang
 * baru membawa id (`ids`, ditanyakan ke server). Pengganti "muat semua barang lalu cari di dalamnya".
 * Isi ketiga `{ gagal, cobaLagi }`: `gagal` = permintaan terakhir tidak sampai; `cobaLagi()` menanyakan lagi barang yang belum
 * terbaca tanpa mengubah isian formulirnya.
 */
export function useBarangDikenal(ids = []) {
  const [barang, setBarang] = useState([]);
  const [gagal, setGagal] = useState(false);
  const [ulang, setUlang] = useState(0);
  const diminta = useRef(new Set());
  const terbaca = useRef(new Set());
  terbaca.current = new Set(barang.map((p) => p.id));
  const ingat = useCallback((p) => { if (p?.id) { diminta.current.add(p.id); setBarang((c) => [p, ...c.filter((x) => x.id !== p.id)]); } }, []);
  const kunci = [...new Set(ids.filter(Boolean))].sort().join(",");
  const cobaLagi = useCallback(() => { diminta.current = new Set(terbaca.current); setGagal(false); setUlang((n) => n + 1); }, []);
  useEffect(() => {
    const kurang = kunci.split(",").filter((id) => id && !diminta.current.has(id));
    if (!kurang.length) return;
    kurang.forEach((id) => diminta.current.add(id));
    ambilBarang(kurang, { jalur: "/products" })
      .then((rows) => { setGagal(false); setBarang((c) => [...c, ...rows.filter((r) => !c.some((x) => x.id === r.id))]); })
      .catch(() => { kurang.forEach((id) => diminta.current.delete(id)); setGagal(true); });   // ditanyakan lagi lewat `cobaLagi` atau saat baris berubah
  }, [kunci, ulang]);
  return [barang, ingat, { gagal, cobaLagi }];
}
