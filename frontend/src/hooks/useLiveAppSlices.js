// DS-T8 — data global App ikut sinyal "data seketika" (spec §5.6-1, §5.6-4).
//
// * Saluran mengikuti token: token ada → `liveClient.start()`; token berganti (login, keluar, ganti akun) → `stop()`
//   lalu `start()`; token kosong → `stop()` (lewat pembersihan efek). Nama kunci/kanal klien dihitung dari header
//   Authorization saat `start()`, jadi header dipastikan terpasang lebih dulu. `useAppActions` sudah memasangnya saat
//   render (efek selalu berjalan sesudahnya); `setAuthToken` di sini idempoten dan menjaga urutan itu tetap benar walau
//   hook ini dipanggil di tempat lain.
// * Sinyal memuat ulang per IRISAN, tidak pernah `loadAll` (dasbor ±1 MB): `notifications` → lonceng (daftar + jumlah
//   belum dibaca, PT aktif) dengan halaman "Muat lagi" yang sudah dimuat tetap dipertahankan (`keepPages`).
// * Tinjauan (putusan 11): sinyal gudang tidak memuat apa pun di sini. Layar gudang memuat datanya sendiri dan ikut
//   sinyal per layar (spec §5.8); G5-D — tugas & mutasi gudang juga tidak lagi dimuat `loadAll`.
import { useEffect } from "react";

import { setAuthToken } from "../services/apiClient";
import { liveClient } from "../services/live/liveClient";
import { useLive } from "./useLive";

const TOPIK_LONCENG = ["notifications"];

export function useLiveAppSlices({ token, actions }) {
  useEffect(() => {
    if (!token) return undefined;
    setAuthToken(token);
    liveClient.start();
    return () => { liveClient.stop(); };
  }, [token]);

  useLive(TOPIK_LONCENG, () => actions?.loadNotifications?.({ keepPages: true }), { enabled: Boolean(token) });
}

export default useLiveAppSlices;
