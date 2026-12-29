import { askChoice } from "../../../services/confirmService";

export const KODE_ROLL_TADI = "ROLL_TADI";

/** BM-1 — label yang dipindai cocok dengan roll yang sudah diukur tanpa label: server belum mencatat dan bertanya (409 `ROLL_TADI`). Satu tempat bertanya
 *  untuk komputer dan HP, juga untuk pindaian yang baru terkirim dari antrean HP. → isi jawaban untuk dikirim bersama label yang sama; null = ditutup. */
export async function pilihRoll(message, choices) {
  const pilih = await askChoice({ testId: "roll-tadi", title: "Label ini cocok dengan roll yang sudah diukur", message, choices, cancelLabel: "Nanti saja" });
  return choices.find((o) => o.key === pilih)?.isi || null;
}

/** Sama, dari galat jawaban server. null = bukan pertanyaan ini, atau ditutup. */
export async function tanyaRollTadi(e) {
  const d = e?.response?.data?.detail;
  return d?.code === KODE_ROLL_TADI ? pilihRoll(d.message, d.options) : null;
}
