/**
 * useDrafOtomatis — isian form panjang tersimpan sendiri di perangkat ini dan dilanjutkan saat form dibuka lagi (G6-A).
 *
 *   const [kunci] = useState(() => kunciDraf("pesanan-khusus", pt));
 *   const [draf] = useState(() => bacaDraf(kunci));                     // null | { at, isi }
 *   const [f, setF] = useState(draf?.isi || KOSONG);
 *   const { selesai } = useDrafOtomatis(kunci, f, { berisi });          // sesudah berhasil menyimpan: selesai()
 *
 * Satu draf per form, pengguna, dan PT. Berkas (foto) tidak ikut: pemakai memilihnya lagi. Draf lebih dari 30 hari dibuang.
 */
import { useEffect, useRef } from "react";

const AWALAN = "kn_draf_";
const UMUR_MS = 30 * 86400000;

const pengguna = () => {
  try { return JSON.parse(localStorage.getItem("kn_user") || "null")?.id || ""; } catch { return ""; }
};
export const kunciDraf = (nama, pt = "") => `${AWALAN}${nama}_${pengguna()}_${pt || "-"}`;

export function bacaDraf(kunci) {
  try {
    const d = JSON.parse(localStorage.getItem(kunci) || "null");
    if (!d?.isi || Date.now() - new Date(d.at).getTime() > UMUR_MS) return null;
    return d;
  } catch { return null; }
}

export function hapusDraf(kunci) {
  try { localStorage.removeItem(kunci); } catch { /* penyimpanan tidak tersedia */ }
}

export default function useDrafOtomatis(kunci, isi, { berisi = true, jeda = 400 } = {}) {
  const kini = useRef({});
  kini.current = { kunci, isi, berisi };
  const berhenti = useRef(false);
  const tulis = useRef(() => {
    if (berhenti.current) return;
    const k = kini.current;
    if (!k.berisi) { hapusDraf(k.kunci); return; }
    try { localStorage.setItem(k.kunci, JSON.stringify({ at: new Date().toISOString(), isi: k.isi })); } catch { /* penuh: form tetap jalan */ }
  }).current;

  const teks = JSON.stringify(isi);
  useEffect(() => {
    const t = setTimeout(tulis, jeda);
    return () => clearTimeout(t);
  }, [teks, berisi, kunci, jeda, tulis]);

  // Pindah aplikasi, layar terkunci, atau form ditutup sebelum jedanya lewat.
  useEffect(() => {
    const pergi = () => { if (document.visibilityState === "hidden") tulis(); };
    window.addEventListener("pagehide", tulis);
    document.addEventListener("visibilitychange", pergi);
    return () => {
      window.removeEventListener("pagehide", tulis);
      document.removeEventListener("visibilitychange", pergi);
      tulis();
    };
  }, [tulis]);

  return { selesai: () => { berhenti.current = true; hapusDraf(kini.current.kunci); } };
}
