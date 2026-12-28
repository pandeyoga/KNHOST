/**
 * Tombol kerja satu pekerjaan di panel Meja Peran. Aksinya aksi meja itu sendiri (`action_kind` yang sudah ditukar menurut izin);
 * di sini hanya disusun: tombol utama, tombol lain, dan keterangan siapa yang berhak bila orangnya tidak.
 *
 * `row._butuh` = { izin: [["order", "verify"], …], nama?, kerja?, mati? } diisi kamus aksi meja (`deskRowActions`, `roleDeskActions`) bila akun
 * ini tidak memegang izin pekerjaannya. `mati` = tombolnya tetap tertulis tetapi tidak bisa ditekan.
 */
import { namaAksi } from "../DeskRowDetail";
import { siapaBerhak } from "./mejaTeks";

const BAHAYA = ["Tolak", "Batalkan"];

export function susunAksi({ row, queue, inPlace, bolehBuka = true, sibukRef = "", pemegang, jalankan, rapat = false, selalu = false }) {
  const label = namaAksi(row, queue);
  const mati = !!row._butuh?.mati;
  const pindah = !inPlace(row);
  return {
    utama: label ? { label: (mati && row._butuh.nama) || label, mati: mati || (pindah && !bolehBuka), pindah: pindah && !mati, selalu, sibuk: !!sibukRef && sibukRef === row.ref_id,
      onClick: () => jalankan(row, queue) } : null,
    lain: (row._moreActions || []).map((a) => ({ label: a.label, bahaya: BAHAYA.includes(a.label), onClick: () => jalankan(a.row, queue) })),
    berhak: row._butuh ? siapaBerhak(row._butuh.izin, pemegang, row._butuh.kerja) : "",
    mati, rapat,
  };
}
