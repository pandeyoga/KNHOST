/**
 * docTypesAccess — jenis dokumen cetak yang boleh dilihat PENGGUNA INI (`GET /pdf/doc-types`, G1-fix Z-I1/Z-I2) dan
 * predikat tombol cetak/kirim/tanda tangan. Satu sumber untuk bilah aksi dokumen, panel Cetak Dokumen, dan pop-up cetak.
 *
 * Server hanya mengirim jenis yang izin lihat modulnya dipegang (`module` + `can_print`); tombol dokumen tampil bila izin
 * aksinya dipegang DAN jenisnya ada di daftar itu — sama dengan pemeriksaan server (`pdf_service.boleh_cetak`,
 * `assert_may_print`). Izin dibaca dari `currentUser.permissions` (`can`), tidak pernah dari nama peran.
 * Daftar disimpan per pengguna (id + peran) selama halaman terbuka; gagal dimuat (mis. 403 tanpa `document.view`) =
 * daftar kosong = tidak ada tombol (server tetap menegakkan).
 */
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";

let cache = { key: null, data: null, promise: null };

/** Izin aksi dokumen — memegang SALAH SATU = layar boleh meminta daftar jenis (`/pdf/doc-types`, G3-D; server memakai daftar yang sama). */
export const AKSI_DOKUMEN = [["document", "view"], ["document", "print"], ["esign", "sign"], ["esign", "view"],
  ["document_delivery", "send"]];

/** Apakah pengguna memegang izin aksi dokumen apa pun. `perms` kosong (pemanggil lama tanpa `currentUser`) = ya (server menjawab). */
export function punyaAksiDokumen(perms) {
  if (!perms) return true;
  return AKSI_DOKUMEN.some(([m, a]) => can(perms, m, a));
}

export function userKeyOf(currentUser) {
  return `${currentUser?.id || ""}|${currentUser?.role || ""}`;
}

/** Jenis dokumen pengguna `key` (janji; satu permintaan per pengguna). `perms` diberikan dan tanpa izin aksi dokumen apa pun →
 *  daftar kosong tanpa memanggil server (G3-D: dulu 403 berulang dari tiap bilah aksi). */
export function fetchDocTypes(key = "", perms = undefined) {
  if (perms && !punyaAksiDokumen(perms)) return Promise.resolve([]);
  if (cache.key === key && cache.data) return Promise.resolve(cache.data);
  if (cache.key !== key || !cache.promise) {
    const mine = { key, data: null, promise: null };
    mine.promise = axios.get(`${API}/pdf/doc-types`)
      .then((r) => { mine.data = Array.isArray(r.data) ? r.data : []; return mine.data; })
      .catch(() => { mine.promise = null; return []; });
    cache = mine;
  }
  return cache.promise;
}

/** Untuk uji: lupakan daftar yang tersimpan. */
export function resetDocTypesCache() {
  cache = { key: null, data: null, promise: null };
}

/**
 * Hak tombol satu jenis dokumen. `perms` kosong (pemanggil lama tanpa `currentUser`) = cetak/kirim boleh (server tetap
 * menegakkan) tetapi Tanda Tangan TIDAK ditawarkan (G3-D: tanpa pengguna tidak ada dasar izin tanda tangan; dulu `sign: true`).
 * `types` = daftar dari `fetchDocTypes` (null = belum dimuat → belum ada tombol).
 */
export function docTypeAccess(perms, types, docType) {
  if (!perms) return { known: true, print: true, send: true, sign: false, seeSign: false };
  const entry = Array.isArray(types) ? types.find((t) => t.doc_type === docType) : null;
  const known = !!entry && (!entry.module || can(perms, entry.module, "view"));
  return {
    known,
    print: known && can(perms, "document", "print"),
    send: known && can(perms, "document_delivery", "send"),
    sign: known && can(perms, "esign", "sign"),
    seeSign: known && can(perms, "esign", "view"),
  };
}

const isBlob = (d) => !!d && typeof d === "object" && (typeof Blob !== "undefined" && d instanceof Blob);
const blobText = (b) => (typeof b.text === "function" ? b.text() : new Promise((resolve, reject) => {
  const fr = new FileReader();
  fr.onload = () => resolve(String(fr.result || ""));
  fr.onerror = reject;
  fr.readAsText(b);
}));

/** Kalimat galat cetak dari server (403 Z6 berkalimat manusia), juga untuk respons berbentuk Blob (unduh PDF). */
export async function renderErrorText(e, fallback) {
  const data = e?.response?.data;
  if (isBlob(data)) {
    try {
      const parsed = JSON.parse(await blobText(data));
      return apiErrorText({ ...e, response: { ...e.response, data: parsed } }, fallback);
    } catch (_) { /* bukan JSON — pakai kalimat baku */ }
    return apiErrorText({ ...e, response: { ...e.response, data: undefined } }, fallback);
  }
  return apiErrorText(e, fallback);
}
