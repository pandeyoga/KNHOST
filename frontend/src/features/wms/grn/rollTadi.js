import { askChoice } from "../../../services/confirmService";
import { tanpaPesanLama } from "../../../services/hitungLantai";

export const KODE_ROLL_TADI = "ROLL_TADI";

/** BM-1 — yang baru dipindai atau diukur cocok dengan roll yang sudah tercatat lewat cara satunya: server belum mencatat dan bertanya (409 `ROLL_TADI`). Satu
 *  tempat bertanya untuk komputer dan HP, juga untuk pindaian yang baru terkirim dari antrean HP. → isi jawaban untuk dikirim bersama isian yang sama; null = ditutup. */
export async function pilihRoll(message, choices, title = "Label ini cocok dengan roll yang sudah diukur") {
  const pilih = await askChoice({ testId: "roll-tadi", title, message, choices, cancelLabel: "Nanti saja" });
  return choices.find((o) => o.key === pilih)?.isi || null;
}

/** Sama, dari galat jawaban server. null = bukan pertanyaan ini, atau ditutup. */
export async function tanyaRollTadi(e) {
  const d = tanpaPesanLama(e)?.response?.data?.detail;
  return d?.code === KODE_ROLL_TADI ? pilihRoll(d.message, d.options, d.title) : null;
}

/** Kirim `isi`; bila server bertanya, kirim lagi bersama jawabannya. Ditutup = galatnya diteruskan supaya tertulis di layar. */
export async function kirimSambilTanya(kirim, isi) {
  try { return await kirim(isi); } catch (e) {
    const jawaban = await tanyaRollTadi(e);
    if (!jawaban) throw e;
    return kirimSambilTanya(kirim, { ...isi, ...jawaban });
  }
}
