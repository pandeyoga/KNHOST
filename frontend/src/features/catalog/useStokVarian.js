/**
 * Stok satu varian menurut pemiliknya dan yang sudah dipesan pelanggan, dari layanan yang sama dengan semua angka stok
 * (`GET /stock/figures/{id}`). Dimuat sesudah pilihannya diam sebentar, jadi menahan panah atau mengetik di kotak cari tidak membanjiri server.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";

export const JEDA_PILIH = 160;

/** `id` kosong = tidak dimuat. → { data, galat } milik varian itu; `null` selama memuat. */
export default function useStokVarian(id, versi = 0) {
  const [st, setSt] = useState({ id: "", data: null, galat: "" });
  useEffect(() => {
    if (!id) return undefined;
    let hidup = true;
    const t = setTimeout(() => {
      axios.get(`${API}/stock/figures/${id}`).then((r) => { if (hidup) setSt({ id, data: r.data, galat: "" }); })
        .catch((e) => { if (hidup) setSt({ id, data: null, galat: apiErrorText(e, "Stok per pemilik belum bisa dimuat.") }); });
    }, JEDA_PILIH);
    return () => { hidup = false; clearTimeout(t); };
  }, [id, versi]);
  return st.id === id ? st : { data: null, galat: "" };
}

/** Yang sudah dipegang pesanan pelanggan, semua PT: dikunci pesanan, dialokasikan, diambil, atau dikemas. */
export function dipesan(data) {
  const isi = (data?.global_status || []).filter((x) => x.key === "reserved" || x.key === "committed");
  return { roll: isi.reduce((n, x) => n + Number(x.rolls || 0), 0), jumlah: isi.reduce((n, x) => n + Number(x.qty || 0), 0) };
}

/** Pemilik yang ditampilkan: yang barangnya ada (terbanyak dulu) dan PT yang sedang dilihat, walau kosong. */
export function pemilikStok(data) {
  return (data?.by_entity || []).filter((e) => e.own || Number(e.available_qty) > 0)
    .sort((a, b) => Number(b.available_qty) - Number(a.available_qty) || Number(b.own) - Number(a.own));
}
