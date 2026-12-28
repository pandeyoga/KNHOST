/**
 * useMeja — pemuat satu Meja Peran: antreannya, muat ulang diam-diam, dan pekerjaan yang baru selesai dikerjakan dari meja ini.
 *
 * `proses` = { id, kunci, antrean, teks, teksTetap, tetap, tahap } satu pekerjaan yang simpanannya sudah berhasil:
 *   · "muat" — antreannya sedang dimuat ulang. Selama itu form pekerjaan itu dilepas (`IsiAntrean`), jadi tidak ada tekan kedua atas data lama;
 *   · "siap" — antrean terbaru sudah tiba bersama tanda ini. `IsiAntrean` memakainya SEKALI (pindah ke berikutnya, atau membuka ulang yang
 *     masih tersisa) lalu memanggil `pakai(id)`. Muat ulang karena sebab lain tidak membawa `proses`, jadi tidak pernah memindahkan pekerjaan.
 * Bila muat ulangnya gagal tahapnya tetap "muat" sampai muat berikutnya berhasil: form lama tidak hidup lagi.
 *
 * Antrean yang sedang dibuka diminta utuh (`?antrean=`) bila barisnya terpotong. Data milik PT yang dilihat saat dimuat: ganti PT = meja kosong
 * dulu, bukan antrean PT sebelumnya.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { LIVE_HEAVY_MIN_MS, useLive } from "../../../hooks/useLive";
import { apiErrorText } from "../../../utils/apiError";
import { kunciBaris } from "./mejaTeks";

const TANPA_TOPIK = [];
const BELUM = { untuk: null, data: null };

export default function useMeja({ ambil, selectedEntity, galatMuat, topik = TANPA_TOPIK, lintasPt = false }) {
  const [isi, setIsi] = useState(BELUM);
  const [memuat, setMemuat] = useState(true);
  const [error, setError] = useState("");
  const [proses, setProses] = useState(null);
  const [tick, setTick] = useState(0);         // pelacak dan panel Pantau ikut dimuat ulang
  const aktif = useRef("");
  const urut = useRef(0);
  const nomor = useRef(0);
  const lingkup = selectedEntity || "all";
  const data = isi.untuk === lingkup ? isi.data : null;

  const muat = useCallback(async ({ quiet = false } = {}) => {
    const ini = (urut.current += 1);
    if (!quiet) setMemuat(true);
    try {
      const baru = await ambil({ ...(lingkup !== "all" ? { entity_id: lingkup } : {}), ...(aktif.current ? { antrean: aktif.current } : {}) });
      if (ini === urut.current) {   // jawaban yang datang belakangan dari permintaan lama diabaikan
        setIsi({ untuk: lingkup, data: baru });
        setError("");
        setProses((x) => (x && x.tahap === "muat" && ini > x.sejak ? { ...x, tahap: "siap" } : x));
      }
    } catch (e) {
      if (ini === urut.current) setError(apiErrorText(e, galatMuat));
    } finally { if (!quiet) setMemuat(false); }
  }, [ambil, lingkup, galatMuat]);
  useEffect(() => { setProses(null); aktif.current = ""; muat(); }, [muat]);

  const muatDiam = useCallback(async () => { setTick((t) => t + 1); await muat({ quiet: true }); }, [muat]);
  useLive(topik, muatDiam, { enabled: topik.length > 0, anyEntity: lintasPt, minIntervalMs: LIVE_HEAVY_MIN_MS });
  /** Simpanan pekerjaan `row` berhasil. `tetap` = pekerjaan bertahap: bila barisnya masih ada, tetap di sana dengan data baru (`teksTetap`). */
  const selesai = useCallback(async (teks, row, queue, { tetap = false, teksTetap = "" } = {}) => {
    setProses({ id: (nomor.current += 1), kunci: kunciBaris(row), antrean: queue?.id || "", teks, teksTetap, tetap, tahap: "muat", sejak: urut.current });
    await muatDiam();
  }, [muatDiam]);
  const pakai = useCallback((id) => setProses((x) => (x?.id === id ? null : x)), []);
  const dataRef = useRef(null);
  dataRef.current = data;
  const onAktif = useCallback((id) => {
    aktif.current = id;
    const q = (dataRef.current?.queues || []).find((x) => x.id === id);
    if (q && Number(q.shown) < Number(q.count)) muat({ quiet: true });
  }, [muat]);
  return { data, loading: memuat || (isi.untuk !== null && isi.untuk !== lingkup && !error), error, setError, muat, muatDiam, selesai, proses, pakai, onAktif, tick };
}
