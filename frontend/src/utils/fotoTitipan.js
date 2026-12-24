/**
 * fotoTitipan — isi foto yang belum sampai ke server, disimpan di HP (IndexedDB) sampai kirimannya berhasil atau dihapus.
 *
 * Antrean kirim (`offlineQueue`) hidup di localStorage yang sempit (sekitar 5 MB), jadi fotonya dititip di sini dan butir
 * antreannya cukup menyebut `{ id, name, type, titip: true }`. HP tanpa IndexedDB atau tanpa ruang: fotonya tetap ikut di butirnya.
 *
 *   await titipFoto({ id, name, type, data });   // data = base64 → true bila tersimpan di HP
 *   const ringkas = await titipIsi(data);        // `photos` berisi → tanda titip
 *   const penuh = await pasangFoto(ringkas);     // kembali seperti saat direkam
 */
const NAMA = "kn_foto_titipan";
const RAK = "foto";
const ingatan = new Map();   // jalan cepat selama aplikasi terbuka
let gudang = null;

function buka() {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  if (!gudang) {
    gudang = new Promise((ok) => {
      const minta = indexedDB.open(NAMA, 1);
      minta.onupgradeneeded = () => minta.result.createObjectStore(RAK);
      minta.onsuccess = () => ok(minta.result);
      minta.onerror = () => { gudang = null; ok(null); };
      minta.onblocked = () => ok(null);
    }).catch(() => null);
  }
  return gudang;
}

async function jalankan(mode, kerja) {
  const db = await buka();
  if (!db) throw new Error("HP ini tidak punya tempat titipan foto.");
  return new Promise((ok, gagal) => {
    const tx = db.transaction(RAK, mode);
    const minta = kerja(tx.objectStore(RAK));
    tx.oncomplete = () => ok(minta?.result);
    tx.onerror = () => gagal(tx.error);
    tx.onabort = () => gagal(tx.error);
  });
}

/** Simpan isi foto. `false` = HP tidak punya tempatnya; fotonya hanya ada selama aplikasi terbuka. */
export async function titipFoto(foto) {
  ingatan.set(foto.id, foto);
  try { await jalankan("readwrite", (rak) => rak.put({ name: foto.name, type: foto.type, data: foto.data, at: Date.now() }, foto.id)); return true; }
  catch (_) { return false; }
}

/** `{ id, name, type, data }` atau `null` bila sudah tidak ada. */
export async function ambilFoto(id) {
  if (ingatan.has(id)) return ingatan.get(id);
  const f = await jalankan("readonly", (rak) => rak.get(id)).catch(() => null);
  return f ? { id, name: f.name, type: f.type, data: f.data } : null;
}

export async function buangFoto(ids) {
  ids.forEach((id) => ingatan.delete(id));
  if (ids.length && typeof indexedDB !== "undefined") await jalankan("readwrite", (rak) => { ids.forEach((id) => rak.delete(id)); return null; }).catch(() => {});
}

export const fotoDititip = (data) => (Array.isArray(data?.photos) ? data.photos.filter((p) => p.titip).map((p) => p.id) : []);

/** Titipkan isi foto lalu kembalikan isi kiriman yang ringan untuk disimpan di antrean. Foto tanpa `id` dibiarkan utuh. */
export async function titipIsi(data) {
  if (!Array.isArray(data?.photos)) return data;
  const photos = [];
  for (const p of data.photos) photos.push(p.id && p.data && await titipFoto(p) ? { id: p.id, name: p.name, type: p.type, titip: true } : p);
  return { ...data, photos };
}

/** Kebalikan `titipIsi`. Urutan kuncinya sama dengan saat dikirim pertama kali, supaya server mengenali kiriman yang sama. */
export async function pasangFoto(data) {
  if (!fotoDititip(data).length) return data;
  const photos = [];
  for (const p of data.photos) {
    if (!p.titip) { photos.push(p); continue; }
    const f = await ambilFoto(p.id);
    if (!f) throw new Error(`Foto ${p.name || ""} sudah tidak ada di HP ini. Buka lagi rollnya, ambil ulang fotonya, lalu simpan.`.replace("  ", " "));
    photos.push({ id: p.id, name: p.name, type: p.type, data: f.data });
  }
  return { ...data, photos };
}
