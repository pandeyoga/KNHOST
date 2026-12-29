import { selesaiDihitung } from "../../../services/hitungLantai";
import { grnApi } from "./grnApi";

/** Selesai hitung satu kedatangan, komputer dan HP. Membatalkan roll dari pertanyaannya mengubah versi dokumennya, jadi versi terbaru yang dipakai. */
export function selesaiGrn(grn, onUbah) {
  let versi = grn.version;
  return selesaiDihitung(
    (isi) => grnApi.post(grn.id, "finish-count", { expected_version: versi, ...isi }),
    async (rollId) => { const g = await grnApi.batalkanRoll(grn.id, rollId); versi = g.version; onUbah(g); },
  );
}
