import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";

/**
 * G5-D — angka kartu dan tab untuk SEMUA barang, diminta terpisah dari daftarnya (`?ringkas=true`), jadi baris pertama tampil
 * tanpa menunggu hitungan puluhan ribu barang. Server menyimpannya sebentar; `muat(true)` (tombol Muat ulang) menghitung baru.
 * → { ringkas (null = belum ada), galat, muat }
 */
export function useRingkas(jalur, params = {}, pesan = "Ringkasan tidak bisa dimuat.") {
  const [ringkas, setRingkas] = useState(null);
  const [galat, setGalat] = useState("");
  const urutan = useRef(0);   // jawaban PT sebelumnya yang datang terlambat diabaikan
  const kunci = JSON.stringify(params);

  const muat = useCallback((segar = false) => {
    const ke = ++urutan.current;
    return axios.get(`${API}${jalur}`, { params: { ringkas: true, ...JSON.parse(kunci), ...(segar ? { segar: true } : {}) } })
      .then((r) => { if (ke === urutan.current) { setRingkas(r.data || {}); setGalat(""); } })
      .catch((e) => { if (ke === urutan.current) setGalat(apiErrorText(e, pesan)); });
  }, [jalur, kunci, pesan]);
  useEffect(() => { setRingkas(null); muat(); }, [muat]);

  return { ringkas, galat, muat, tutupGalat: () => setGalat("") };
}

export default useRingkas;
