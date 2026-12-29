import { selesaiDihitung } from "../../../services/hitungLantai";
import { grnApi } from "./grnApi";

/** Selesai hitung satu kedatangan, komputer dan HP. Membatalkan atau menyatukan roll dari pertanyaannya mengubah versi dokumennya, jadi versi terbaru yang dipakai. */
export function selesaiGrn(grn, onUbah) {
  let versi = grn.version;
  const ubah = (g) => { versi = g.version; onUbah(g); };
  return selesaiDihitung(
    (isi) => grnApi.post(grn.id, "finish-count", { expected_version: versi, ...isi }),
    {
      batalkan: async (rollId) => ubah(await grnApi.batalkanRoll(grn.id, rollId)),
      satukan: async ({ label, ukur, baris }) => ubah((await grnApi.catatRoll(grn.id, baris, { roll_tadi: label, satukan_dari: ukur })).grn),
    },
  );
}
