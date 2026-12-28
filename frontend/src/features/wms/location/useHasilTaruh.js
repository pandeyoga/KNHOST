/**
 * Hasil menaruh banyak roll selalu sampai ke orangnya. Jendelanya tidak bisa ditutup selama menaruh, tetapi layarnya bisa hilang karena sebab lain (gudang atau
 * menu diganti dari tab lain, simpanan lewat batas tunggu): yang belum ditaruh lalu tampil sebagai jendela yang harus ditutup sendiri, bukan pemberitahuan yang
 * hilang (`utils/feedback`).
 */
import { useEffect, useRef } from "react";
import { askConfirm } from "../../../services/confirmService";
import { notifySuccess } from "../../../utils/feedback";

const MAKS = 5;
/** "RL-1, RL-2, dan 7 lagi" */
export const sebutRoll = (rolls) => rolls.slice(0, MAKS).map((r) => r.roll_no).join(", ") + (rolls.length > MAKS ? `, dan ${rolls.length - MAKS} lagi` : "");

/** → `kabar(berhasil, gagal, tujuan)`: `true` bila jendelanya sudah tidak ada, jadi hasilnya sudah disampaikan di sini. */
export default function useHasilTaruh() {
  const ada = useRef(true);
  useEffect(() => { ada.current = true; return () => { ada.current = false; }; }, []);
  return (berhasil, gagal, tujuan) => {
    if (ada.current) return false;
    if (gagal.length) askConfirm({ title: `${gagal.length} roll belum ditaruh`, message: `${berhasil ? `${berhasil} roll sudah tercatat di ${tujuan}. ` : ""}Belum: ${sebutRoll(gagal.map((g) => g.roll))}. ${gagal[0].pesan}`, confirmLabel: "Mengerti", cancelLabel: "Tutup", testId: "lp-hasil-taruh" });
    else notifySuccess(`${berhasil} roll ditaruh`, `Sudah tercatat di ${tujuan}.`);
    return true;
  };
}
