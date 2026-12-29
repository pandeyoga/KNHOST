/**
 * PP-15 — satu tempat bertanya "ini mungkin sudah dicatat". Server menjawab 409 `MUNGKIN_KEMBAR` beserta catatan yang mirip
 * (`backend/services/mungkin_kembar.py`). Orangnya memilih: "Tetap catat" mengirim permintaan yang SAMA sekali lagi dengan kepala
 * `X-Tetap-Catat`; "Periksa dulu" meneruskan galatnya, jadi kalimatnya tetap tampil di formulirnya. Berlaku untuk layar mana pun, komputer dan HP.
 */
import { askConfirm } from "./confirmService";
import { kodeGalat } from "../utils/intentKeys";

export const KODE_KEMBAR = "MUNGKIN_KEMBAR";
export const KEPALA_TETAP = "X-Tetap-Catat";

export async function tanyaKembar(err, kirim) {
  const cfg = err?.config;
  if (kodeGalat(err) !== KODE_KEMBAR || !cfg || cfg.knTetap) throw err;
  const pesan = err.response?.data?.detail?.message || "Catatan yang mirip sudah ada.";
  const tetap = await askConfirm({ title: "Mungkin sudah pernah dicatat", message: pesan, confirmLabel: "Tetap catat", cancelLabel: "Periksa dulu", testId: "mungkin-kembar" });
  if (!tetap) throw err;
  const lagi = { ...cfg, knTetap: true };
  if (lagi.headers?.set) lagi.headers.set(KEPALA_TETAP, "1");
  else lagi.headers = { ...(lagi.headers || {}), [KEPALA_TETAP]: "1" };
  return kirim(lagi);
}
