// Penolong teks obrolan: mencari "@nama" yang sedang diketik, menyisipkan orangnya, dan memecah pesan untuk ditebalkan.
const SEDANG_SEBUT = /(^|\s)@([^\s@]{0,30})$/;

/** Kata sesudah "@" yang sedang diketik di posisi kursor; null bila tidak sedang menyebut orang. */
export function kataSebut(teks, kursor) {
  const m = SEDANG_SEBUT.exec(String(teks || "").slice(0, kursor));
  return m ? m[2] : null;
}

/** Ganti "@kata" di kursor dengan "@Nama Lengkap ". */
export function sisipSebut(teks, kursor, nama) {
  const depan = String(teks || "").slice(0, kursor).replace(SEDANG_SEBUT, (_, spasi) => `${spasi}@${nama} `);
  return { teks: depan + String(teks || "").slice(kursor), kursor: depan.length };
}

/** Yang benar-benar masih tertulis di pesannya (nama yang dihapus lagi tidak ikut diberi tahu). */
export const sebutTertulis = (teks, orang) => orang.filter((o) => String(teks || "").includes(`@${o.name}`));

/** Pecah pesan: `[{ teks, sebut }]`, `sebut` = potongan "@Nama". Nama terpanjang dulu supaya "Budi" tidak memotong "Budi Santoso". */
export function pecahSebut(teks, orang = []) {
  const nama = orang.map((o) => `@${o.name}`).filter((n) => n.length > 1).sort((a, b) => b.length - a.length);
  if (!nama.length) return [{ teks, sebut: false }];
  const pola = new RegExp(`(${nama.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return String(teks || "").split(pola).filter(Boolean).map((t) => ({ teks: t, sebut: nama.includes(t) }));
}
