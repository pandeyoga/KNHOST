/**
 * useMeja — pemuat satu Meja Peran: antreannya, muat ulang diam-diam sesudah pekerjaan selesai, dan kabar pekerjaan terakhir untuk
 * `MejaKerja`. Pekerjaan rekan terlihat sendiri: meja memuat ulang diam-diam saat dokumennya berubah (`topik`). Antrean yang sedang dibuka diminta utuh (`?antrean=`) bila barisnya terpotong, supaya cari dan halamannya mencakup semua.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { LIVE_HEAVY_MIN_MS, useLive } from "../../../hooks/useLive";
import { apiErrorText } from "../../../utils/apiError";
import { kunciBaris } from "./mejaTeks";

const TANPA_TOPIK = [];

export default function useMeja({ ambil, selectedEntity, galatMuat, topik = TANPA_TOPIK, lintasPt = false }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kabar, setKabar] = useState(null);
  const [tick, setTick] = useState(0);         // pelacak dan panel Pantau ikut dimuat ulang
  const aktif = useRef("");
  const urut = useRef(0);
  const nomor = useRef(0);

  const muat = useCallback(async ({ quiet = false } = {}) => {
    const ini = (urut.current += 1);
    if (!quiet) setLoading(true);
    try {
      const isi = await ambil({ ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), ...(aktif.current ? { antrean: aktif.current } : {}) });
      if (ini === urut.current) { setData(isi); setError(""); }   // jawaban yang datang belakangan dari permintaan lama diabaikan
    } catch (e) {
      if (ini === urut.current) setError(apiErrorText(e, galatMuat));
    } finally { if (!quiet) setLoading(false); }
  }, [ambil, selectedEntity, galatMuat]);
  useEffect(() => { muat(); }, [muat]);

  const muatDiam = useCallback(async () => { setTick((t) => t + 1); await muat({ quiet: true }); }, [muat]);
  useLive(topik, muatDiam, { enabled: topik.length > 0, anyEntity: lintasPt, minIntervalMs: LIVE_HEAVY_MIN_MS });
  /** Pekerjaan `row` selesai: kabarnya tampil di panel, lalu antreannya dimuat ulang. */
  const selesai = useCallback(async (teks, row, queue) => {
    const k = { id: (nomor.current += 1), kunci: kunciBaris(row), antrean: queue?.id || "", teks };
    setKabar(k);
    await muatDiam();
    setKabar({ ...k, selesai: true });
  }, [muatDiam]);
  /** Pekerjaan `row` dibuka di jendelanya sendiri (bertahap): bila barisnya hilang sesudah itu, kabarnya "… selesai", bukan "dikerjakan orang lain". */
  const tandai = useCallback((row, queue, teks) => {
    setKabar({ id: (nomor.current += 1), kunci: kunciBaris(row), antrean: queue?.id || "", teks: teks || `${row.number || row.title || "Pekerjaan"} selesai.` });
  }, []);
  const dataRef = useRef(null);
  dataRef.current = data;
  const onAktif = useCallback((id) => {
    aktif.current = id;
    const q = (dataRef.current?.queues || []).find((x) => x.id === id);
    if (q && Number(q.shown) < Number(q.count)) muat({ quiet: true });
  }, [muat]);
  return { data, loading, error, setError, muat, muatDiam, selesai, tandai, kabar, onAktif, tick };
}
