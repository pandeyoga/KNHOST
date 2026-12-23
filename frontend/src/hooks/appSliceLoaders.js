// DS-T8 — pemuat per irisan data global App (spec §5.6-4): sinyal "data seketika" memuat ulang satu irisan, bukan
// `loadAll` utuh. `loadAll` memanggil pemuat yang sama supaya kedua jalur berperilaku persis sama.
import axios, { API } from "../services/apiClient";
import { can } from "../config/roles";

/**
 * Irisan gudang: mutasi stok + tugas WMS (blok `wms.view` yang dulu ada di dalam `loadAll`, perilaku tidak berubah).
 * FASE E-8 — dipagari izin, bukan daftar peran: Admin Sales (izinnya `wms.view` & `inventory.view`) dulu tidak ikut
 * mengambil mutasi/tugas gudang sehingga papan pemantauannya kosong tanpa alasan. Tanpa izin → tidak memanggil apa pun.
 * Galat per panggilan → daftar kosong; tugas boleh berbentuk larik atau `{items}`.
 */
export async function loadWmsSlice({ permissions, setMovements, setTasks }) {
  if (!can(permissions || {}, "wms", "view")) return;
  const [movResp, taskResp] = await Promise.all([
    axios.get(`${API}/inventory/movements`).catch(() => ({ data: [] })),
    axios.get(`${API}/wms/tasks`).catch(() => ({ data: [] })),
  ]);
  setMovements(movResp.data || []);
  setTasks(Array.isArray(taskResp.data) ? taskResp.data : taskResp.data?.items || []);
}
