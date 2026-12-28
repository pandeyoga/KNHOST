/**
 * Susunan gudang untuk dilihat (T-40): baris (`zone`), rak (`rack`), dan bila raknya bertingkat juga tingkat (`level`)
 * dan kotak (`bin`), beserta isinya. Di kode ini `lemari` = rak di layar, `rak` = tingkat. Fungsi murni; jumlah rollnya dari server (`/locations`), semua PT,
 * karena raknya dipakai bersama. `milik` = jumlah roll per bin yang sedang disorot (satu PT, atau hasil cari).
 */
import { FUNCTION_LABEL, namaTingkat, uid } from "./locUtils";

/** Keadaan satu alamat. Tanpa batas isi hanya kosong atau terisi: tidak ada angka yang dikarang. */
export function keadaanBin(b) {
  if (!b?.roll) return "kosong";
  if (!b.batas || b.roll < b.batas) return "terisi";
  return b.roll > b.batas ? "lebih" : "penuh";
}
export const sisaBin = (b) => (b.batas ? Math.max(0, b.batas - b.roll) : null);
/** "sisa 6 tempat" · "penuh" · "lebih 2" · "" (tanpa batas). */
export function teksSisa(b) {
  if (!b.batas) return "";
  if (b.roll > b.batas) return `lebih ${b.roll - b.batas}`;
  return b.roll === b.batas ? "penuh" : `sisa ${b.batas - b.roll}`;
}

const KOSONG = { roll: 0, bin: 0, terisi: 0, penuh: 0, batas: 0, sisa: 0, tanpaBatas: 0, milik: 0 };
const tambah = (a, b) => Object.fromEntries(Object.keys(KOSONG).map((k) => [k, a[k] + b[k]]));
const jumlah = (daftar) => daftar.reduce((t, x) => tambah(t, x.jumlah), KOSONG);

function jumlahBin(b) {
  const k = keadaanBin(b);
  return { roll: b.roll, bin: 1, terisi: b.roll ? 1 : 0, penuh: k === "penuh" || k === "lebih" ? 1 : 0, batas: b.batas || 0, sisa: sisaBin(b) || 0,
    tanpaBatas: b.batas ? 0 : 1, milik: b.milik || 0 };
}

/** zones (sudah `normalizeZones`) + isi per bin → pohon untuk digambar. */
export function susun(zones, isi = {}, milik = null) {
  return (zones || []).map((z) => {
    const lemari = z.racks.map((r) => {
      const satu = r.levels.reduce((n, l) => n + l.bins.length, 0) <= 1;   // rak tanpa tingkat: alamatnya baris dan raknya saja
      const rak = r.levels.map((l) => {
        const bins = l.bins.map((b) => {
          const o = isi[b.id] || {};
          const x = { id: b.id, kode: b.code, node: b, roll: o.roll_count || 0, batas: b.capacity_rolls || null, satuan: o.occupied_by_unit || {}, milik: milik ? milik[b.id] || 0 : 0,
            fungsi: o.function && o.function !== "storage" ? FUNCTION_LABEL[o.function] || "" : "", path: [z.name, r.name, ...(satu ? [] : [namaTingkat(l.name)])] };
          return { ...x, jumlah: jumlahBin(x) };
        });
        return { id: l.id, nama: namaTingkat(l.name), node: l, bins, jumlah: jumlah(bins) };
      });
      return { id: r.id, nama: r.name, node: r, zona: z.id, namaZona: z.name, lantai: z.storage_form === "floor", rak, jumlah: jumlah(rak) };
    });
    return { id: z.id, nama: z.name, node: z, lemari, jumlah: jumlah(lemari), lantai: z.storage_form === "floor" };
  });
}

export const semuaBin = (pohon) => pohon.flatMap((z) => z.lemari.flatMap((r) => r.rak.flatMap((l) => l.bins)));
export const cariBin = (pohon, id) => semuaBin(pohon).find((b) => b.id === id) || null;
export const lemariBin = (pohon, id) => pohon.flatMap((z) => z.lemari).find((r) => r.rak.some((l) => l.bins.some((b) => b.id === id))) || null;
export const bagianDi = (daftar) => daftar.filter(Boolean).join(" · ");

/** Nama berikutnya: "Rak W10" → "Rak W11", "A9" → "A10"; tanpa angka di belakang → ditambah 2. */
export function namaBerikut(nama, langkah = 1) {
  const m = /^(.*?)(\d+)(\D*)$/.exec(nama || "");
  if (!m) return `${nama || ""} ${langkah + 1}`.trim();
  return `${m[1]}${String(Number(m[2]) + langkah).padStart(m[2].length, "0")}${m[3]}`;
}
/** Awalan kode kotak dari nama rak: kata terakhirnya. "Rak W11" → "W11". */
export const awalanKode = (nama) => (String(nama || "").trim().split(/\s+/).pop() || "").toUpperCase().replace(/[^A-Z0-9-]/g, "");

const dua = (n) => String(n).padStart(2, "0");
/** Nama rak berkode itu, mengikuti cara menulis rak lain di baris yang sama: "Rak W10" → "Rak W11"; tanpa contoh → "Rak A-01". */
export const namaRak = (kode, contoh = "") => (/\s/.test(contoh.trim()) ? contoh.trim().replace(/\S+$/, kode) : contoh ? kode : `Rak ${kode}`);
/**
 * Rak baru. Bawaannya tanpa tingkat: alamatnya kode raknya sendiri (A-01). `tingkat`/`kotak` diisi = raknya dibagi-bagi: A-01-L2-03 = rak A-01, tingkat 2, kotak 03.
 */
export function buatRak({ kode, contoh = "", banyak = 1, tingkat = 0, kotak = 1, batas = null }) {
  const alamat = (k) => ({ id: uid("bin"), code: k, capacity_rolls: batas || null, function: "", rules: {} });
  return Array.from({ length: banyak }, (_, i) => {
    const k = i ? namaBerikut(kode, i) : kode;
    const levels = tingkat > 0
      ? Array.from({ length: tingkat }, (_x, l) => ({ name: `Tingkat ${l + 1}`, bins: Array.from({ length: kotak }, (_y, b) => alamat(`${k}-L${l + 1}-${dua(b + 1)}`)) }))
      : [{ name: "Tingkat 1", bins: [alamat(k)] }];
    return { id: uid("rack"), name: namaRak(k, contoh), function: "", rules: {}, levels: levels.map((l) => ({ id: uid("level"), function: "", rules: {}, ...l })) };
  });
}
/** Rak yang dibagi menjadi beberapa kotak (bertingkat). Rak biasa hanya punya satu alamat, jadi tingkatnya tidak ditampilkan. */
export const bertingkat = (r) => r.jumlah.bin > 1;
export const kodeBin = (lemari) => lemari.flatMap((r) => r.levels.flatMap((l) => l.bins.map((b) => b.code)));

/** Kode berikutnya di satu tingkat: mengikuti kode terakhirnya. */
export const kodeBerikut = (bins, cadangan) => (bins.length ? namaBerikut(bins[bins.length - 1].code) : `${cadangan}-01`);

/** Bagian susunan menurut idnya, di mana pun letaknya. */
export function bagian(zones, id) {
  for (const z of zones || []) {
    if (z.id === id) return z;
    for (const r of z.racks || []) {
      if (r.id === id) return r;
      for (const l of r.levels || []) {
        if (l.id === id) return l;
        const b = (l.bins || []).find((x) => x.id === id);
        if (b) return b;
      }
    }
  }
  return null;
}

/**
 * Keadaan satu bagian untuk dibandingkan: isinya beserta induknya (rak yang dipindah ke baris lain juga berubah). Letak di denah tidak ikut, karena diatur di
 * tempat lain dan tidak pernah dikirim dari jendela ini. `sentuh` = id, atau { id, sendiri: true } = hanya nama dan aturannya, bukan rak di dalamnya.
 */
export function potret(zones, sentuh) {
  const id = sentuh?.id || sentuh, sendiri = Boolean(sentuh?.sendiri);
  const tanpaLetak = (k, v) => (k === "pos" || (sendiri && (k === "racks" || k === "levels" || k === "bins")) ? undefined : v);
  for (const z of zones || []) {
    if (z.id === id) return JSON.stringify(["", z], tanpaLetak);
    for (const r of z.racks || []) {
      if (r.id === id) return JSON.stringify([z.id, r], tanpaLetak);
      for (const l of r.levels || []) {
        const b = (l.bins || []).find((x) => x.id === id);
        if (b) return JSON.stringify([l.id, b], tanpaLetak);
      }
    }
  }
  return "";
}

/** Kode rak seperti di labelnya: tanpa spasi di tepi atau berderet (server melakukan hal yang sama). */
export const rapikanKode = (k) => String(k || "").trim().replace(/\s+/g, " ");
/** Kode yang sama walau beda spasi atau besar-kecil hurufnya. */
export const kunciKode = (k) => String(k || "").replace(/\s+/g, "").toLowerCase();
