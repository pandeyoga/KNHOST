// DS-T8 — data global App ikut sinyal "data seketika" (spec §5.6-1, §5.6-4).
//
// * Saluran mengikuti token: token ada → `liveClient.start()`; token berganti (login, keluar, ganti akun) → `stop()`
//   lalu `start()`; token kosong → `stop()` (lewat pembersihan efek). Nama kunci/kanal klien dihitung dari header
//   Authorization saat `start()`, jadi header dipastikan terpasang lebih dulu. `useAppActions` sudah memasangnya saat
//   render (efek selalu berjalan sesudahnya); `setAuthToken` di sini idempoten dan menjaga urutan itu tetap benar walau
//   hook ini dipanggil di tempat lain.
// * Sinyal memuat ulang per IRISAN, tidak pernah `loadAll` (dasbor ±1 MB): `notifications` → lonceng (daftar + jumlah
//   belum dibaca, PT aktif); `wms`/`inventory` → tugas & mutasi gudang, hanya untuk pemegang izin `wms.view`.
import { useEffect } from "react";

import { setAuthToken } from "../services/apiClient";
import { liveClient } from "../services/live/liveClient";
import { can } from "../config/roles";
import { useLive } from "./useLive";
import { loadWmsSlice } from "./appSliceLoaders";

const TOPIK_LONCENG = ["notifications"];
const TOPIK_GUDANG = ["wms", "inventory"];

export function useLiveAppSlices({ token, user, actions, setMovements, setTasks }) {
  useEffect(() => {
    if (!token) return undefined;
    setAuthToken(token);
    liveClient.start();
    return () => { liveClient.stop(); };
  }, [token]);

  const bersesi = Boolean(token);
  useLive(TOPIK_LONCENG, () => actions?.loadNotifications?.(), { enabled: bersesi });
  useLive(TOPIK_GUDANG, () => loadWmsSlice({ permissions: user?.permissions, setMovements, setTasks }),
    { enabled: bersesi && can(user?.permissions, "wms", "view") });
}

export default useLiveAppSlices;
