import axios from "axios";

import { toast } from "../hooks/use-toast";
import { isScopeBlockedError, WRITE_BLOCK_TITLE } from "../utils/writeScope";
import { kodeGalat } from "../utils/intentKeys";
import { docEntityFor, allowedEntityIds } from "./docEntityRegistry";
import { periksaPutarUlang } from "./putarUlang";
import { pasangKabarUang } from "./perubahanUang";
import { tanyaKembar } from "./tanyaKembar";
import { LIVE_TAB_ID } from "./live/liveTab";

// SEC-2 — kirim/terima HttpOnly session cookie (same-origin via ingress)
axios.defaults.withCredentials = true;
// DS-T6 — id tab ini; server menyalinnya ke `origin` sinyal seketika supaya tab pengubah mengenali perubahannya sendiri.
axios.defaults.headers.common["X-Live-Client"] = LIVE_TAB_ID;

export const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

export const setAuthToken = (token) => {
  if (token) axios.defaults.headers.common.Authorization = `Bearer ${token}`;
  else delete axios.defaults.headers.common.Authorization;
};

// Multi-Entity (F0-B): konteks entitas aktif dikirim via header X-Entity-Id.
// Nilai "all" = mode oversight lintas-PT (hanya dihormati untuk role admin/manager).
export const setActiveEntity = (entityId) => {
  if (entityId) axios.defaults.headers.common["X-Entity-Id"] = entityId;
  else delete axios.defaults.headers.common["X-Entity-Id"];
};

// T-41 — layar menu Gudang & Logistik bekerja menurut gudang: "gudang", atau "gudang:<id PT>" bila disaring ke satu PT pemilik.
// Dibaca `backend/services/lingkup_gudang.py`; di luar menu itu kepalanya tidak ada (`hooks/useMenuGudang.js`).
export const setLingkupKerja = (nilai) => {
  if (nilai) axios.defaults.headers.common["X-Lingkup-Kerja"] = nilai;
  else delete axios.defaults.headers.common["X-Lingkup-Kerja"];
};

/**
 * FASE E-3 (user story 7) — satu jaring pengaman untuk pagar mode gabungan.
 *
 * Server menolak pembuatan data selagi pengguna berada di mode "Semua Entitas"
 * (`entity_write_guard.py` → 409). Tanpa penangan pusat, penolakan itu akan
 * muncul berbeda-beda di ~50 layar (atau bahkan senyap di layar yang lupa
 * menampilkan galat). Interseptor ini menjamin: **selalu** ada pesan yang
 * menjelaskan sebabnya + isyarat ke pita pemilih badan usaha, di layar mana pun.
 *
 * Galat tetap DILEMPARKAN ULANG supaya layar bisa menampilkan galatnya sendiri
 * (aturan INV-UI-03: kegagalan backend tidak boleh senyap).
 */
axios.interceptors.response.use(
  (res) => res,
  (err) => {
    if (isScopeBlockedError(err)) {
      toast({
        title: WRITE_BLOCK_TITLE,
        description: err.response.data.detail,
        variant: "destructive",
      });
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("kn:scope-blocked"));
      }
    }
    return Promise.reject(err);
  },
);

/* G5-D, PP-05 — jawaban yang belum memuat semua baris diberi tahu ke pita `PeringatanTerpotong` di kerangka layar (kepalanya "500/1234" =
 * 500 dari 1.234 baris, atau "1" bila jumlahnya tidak diketahui). Permintaan
 * latar milik kerangka (lonceng, data awal) tidak ikut: isinya memang ringkasan terbaru, bukan daftar layar yang dibuka. */
const LATAR = /\/(notifications|dashboard|auth|live)(\/|\?|$)/;
axios.interceptors.response.use((res) => {
  if (res?.headers?.["x-data-terpotong"] && (res.config?.method || "get") === "get" && !LATAR.test(res.config?.url || "")) {
    const [tampil, semua] = String(res.headers["x-data-terpotong"]).split("/").map(Number);
    window.dispatchEvent(new CustomEvent("kn:data-terpotong", { detail: semua ? { tampil, semua } : null }));
  }
  return res;
});

/* G5-B — roll yang baru lepas (pesanan batal, diturunkan, dilepas) dibagikan ke pesanan yang menunggu SESUDAH jawabannya. Server
 * menyebut berapa pesanan di kepala jawaban; di sini satu tempat yang memberi tahu, untuk layar mana pun yang memicunya. */
axios.interceptors.response.use((res) => {
  const n = Number(res?.headers?.["x-pending-dibagikan"] || 0);
  if (n > 0) {
    toast({ title: `Barangnya sedang dibagikan ke ${n} pesanan yang menunggu.`,
      description: "Sebentar lagi rollnya terlihat di pesanan-pesanan itu." });
  }
  return res;
});

/* ── G1-F (UANG-02) — "masih diproses" ditunggu, bukan dilempar ke pengguna ───────────────────────────────────────
 * Tekan simpan → jaringan putus → tekan lagi: server masih mengerjakan yang pertama dan menjawab 409
 * IDEMPOTENT_IN_PROGRESS. Permintaan yang SAMA (kunci sama) dicoba lagi dengan jeda sampai ±20 detik, sehingga layar
 * menerima hasil yang sebenarnya. Lewat dari itu galatnya diteruskan; kuncinya tetap ditahan `useIntentKey`. */
export const JEDA_TUNGGU_MS = [1000, 1000, 2000, 2000, 3000, 3000, 4000, 4000];
axios.interceptors.response.use((res) => res, async (err) => {
  const cfg = err?.config;
  const ke = cfg?.knTunggu || 0;
  if (kodeGalat(err) !== "IDEMPOTENT_IN_PROGRESS" || !cfg || ke >= JEDA_TUNGGU_MS.length) return Promise.reject(err);
  await new Promise((r) => { setTimeout(r, JEDA_TUNGGU_MS[ke]); });
  if (cfg.signal?.aborted) return Promise.reject(err);
  return axios({ ...cfg, knTunggu: ke + 1 });
});
// PP-15 — "mungkin sudah pernah dicatat": ditanyakan di satu tempat, lalu permintaan yang sama dikirim lagi bila jawabannya tetap.
axios.interceptors.response.use((res) => res, (err) => tanyaKembar(err, axios));
// G1-F (tinjauan P1) — jawaban lama yang diputar ulang di form yang dibuka baru: tanya dulu, jangan tulis "dicatat".
axios.interceptors.response.use((res) => periksaPutarUlang(res, axios));
// P1-E (K-3) — uang tersimpan → semua angka dan daftar yang tampil dimuat ulang lewat satu sinyal.
pasangKabarUang(axios);

/* ── FIX-1 (audit WMS-RFID 9 Nov, K-B1-01) — cakupan LOKASI KERJA ───────────────────────────────────────────────
 * Bilah cakupan ("Lokasi: Soreang ▾") menyetel header `X-Location-Scope` untuk SEMUA permintaan: '' = lokasi kerja
 * akun (bawaan), 'all' = semua lokasi (aksi eksplisit, hanya akun tak berpagar), 'site:<id>' / 'wh:<id>'. Server
 * memakainya HANYA sebagai saringan tampilan daftar tugas & stok/roll WMS-RFID; pagar keras petugas `warehouse`
 * tetap di server (pilihan di luar lokasinya diabaikan). */
export const LOCATION_SCOPE_HEADER = "X-Location-Scope";
export const setLocationScope = (value) => {
  if (value) axios.defaults.headers.common[LOCATION_SCOPE_HEADER] = value;
  else delete axios.defaults.headers.common[LOCATION_SCOPE_HEADER];
};

/* ── FIX-1 (K-B1-02, B2a D1) — daftar pekerjaan fisik LINTAS PT ───────────────────────────────────────────────────
 * Daftar tugas/PA/transfer/opname/pengiriman kini memuat dokumen semua PT yang ditugaskan di gedung yang sama. Aksi
 * & detail sebuah dokumen dikirim ATAS NAMA PT DOKUMEN itu (header X-Entity-Id), jadi pagar entitas server yang
 * ketat tetap berlaku tanpa pengguna harus berganti PT. Daftar memanggil `rememberDocEntities(rows)`; interseptor
 * mencocokkan id dokumen pada path URL. Hanya PT yang ada di penugasan akun yang dipakai (server tetap memeriksa).
 * Registrinya modul murni `docEntityRegistry.js` (komponen mengimpornya langsung — tidak ikut di-mock uji layar). */
export { rememberDocEntities, forgetDocEntities, docEntityOf } from "./docEntityRegistry";
axios.interceptors.request.use((config) => {
  const ent = docEntityFor(config?.url);
  if (!ent) return config;
  const current = config.headers?.get ? config.headers.get("X-Entity-Id") : config.headers?.["X-Entity-Id"];
  const deflt = axios.defaults.headers.common["X-Entity-Id"];
  // Header eksplisit per permintaan (berbeda dari bawaan) dihormati — mis. antrean offline membawa PT saat direkam.
  if (current && current !== deflt) return config;
  if (ent === current || !allowedEntityIds().includes(ent)) return config;
  if (config.headers?.set) config.headers.set("X-Entity-Id", ent);
  else config.headers = { ...(config.headers || {}), "X-Entity-Id": ent };
  return config;
});

/* T-41 — di menu gudang tidak ada PT aktif: PT sebuah data BARU disebut di formulirnya. Bila isinya menyebut PT itu dan permintaannya
 * masih "semua PT", permintaannya dikirim atas nama PT tersebut (mis. pesanan barang BS, kendaraan). Server tetap memeriksa. */
axios.interceptors.request.use((config) => {
  const umum = axios.defaults.headers.common;
  if (!umum["X-Lingkup-Kerja"] || umum["X-Entity-Id"] !== "all" || (config.method || "get").toLowerCase() === "get") return config;
  const kini = config.headers?.get ? config.headers.get("X-Entity-Id") : config.headers?.["X-Entity-Id"];
  const isi = config.data && typeof config.data === "object" && !(config.data instanceof FormData) ? config.data : {};
  const pt = [isi.entity_id, isi.owner_entity_id].find(Boolean);
  if ((kini && kini !== "all") || typeof pt !== "string" || !pt || pt === "all") return config;
  if (config.headers?.set) config.headers.set("X-Entity-Id", pt);
  else config.headers = { ...(config.headers || {}), "X-Entity-Id": pt };
  return config;
});

export default axios;
