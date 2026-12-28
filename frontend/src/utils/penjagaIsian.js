/**
 * penjagaIsian — SATU pertanyaan "Buang isian?" untuk semua jalan keluar dari form yang tampil di halaman.
 *
 * Form berupa jendela menutupi halaman, jadi jalan keluarnya hanya tombol jendela itu sendiri (`FormModal`). Form yang digambar di tempat
 * (panel Meja Peran) bisa ditinggalkan lewat banyak jalan: pekerjaan lain, antrean lain, tab, layar penuh, Kembali, menu, ganti PT atau
 * lokasi, keluar akun. Semuanya lewat `tinggalkan`:
 *
 *   tinggalkan(() => setTab("pantau"));      // tanpa isian: langsung dijalankan (serempak). Ada isian: bertanya dulu.
 *
 * Nilai kembali: `true` = sudah dijalankan, `false` = belum (sedang bertanya, atau simpanannya sedang dikirim).
 * `FormModal` mendaftarkan dirinya lewat `daftarPenjaga({ berisi, sibuk })` selama tampil di panel.
 */
import { toast } from "@/hooks/use-toast";
import { askConfirm } from "../services/confirmService";

const penjaga = new Set();
let menunggu = null;   // jalan keluar yang menunggu jawaban pertanyaan yang sedang tampil

/** Daftarkan satu form. `berisi()` = isiannya sudah berubah; `sibuk()` = simpanannya sedang dikirim. → pencabutnya. */
export function daftarPenjaga(g) {
  penjaga.add(g);
  return () => penjaga.delete(g);
}

export const adaIsian = () => [...penjaga].some((g) => g.berisi?.());
export const sedangSimpan = () => [...penjaga].some((g) => g.sibuk?.());

export const tanyaBuang = () => askConfirm({
  title: "Buang isian?", message: "Isian di form ini belum disimpan.", confirmLabel: "Buang isian", cancelLabel: "Lanjut mengisi", danger: true, testId: "buang-isian",
});

export function tinggalkan(jalan) {
  if (sedangSimpan()) { toast({ title: "Simpanan sedang dikirim. Tunggu sebentar." }); return false; }
  if (!adaIsian()) { jalan(); return true; }
  // Dua jalan keluar dari satu ketukan (mis. layar dan tabnya) = satu pertanyaan.
  if (menunggu) { menunggu.push(jalan); return false; }
  menunggu = [jalan];
  tanyaBuang().then((ya) => {
    const daftar = menunggu; menunggu = null;
    if (!ya) return;
    penjaga.clear();     // isiannya sudah direlakan; form yang masih tampil mendaftar lagi saat diisi
    daftar.forEach((f) => f());
  });
  return false;
}
