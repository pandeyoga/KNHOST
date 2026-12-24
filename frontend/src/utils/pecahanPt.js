/**
 * G3-A — satu permintaan dari gudang yang rollnya milik beberapa PT dicatat server sebagai satu dokumen per PT. Jawabannya
 * dokumen pertama + `pecahan` (semua dokumennya: `id`, `number`/`code`, `entity_id`). Fungsi ini menuliskannya satu kalimat;
 * kosong bila dokumennya memang satu.
 */
import { entityShortFromCtx } from "./entityLabel";

export function kalimatPecahan(doc, sebutan = "dokumen") {
  const semua = Array.isArray(doc?.pecahan) ? doc.pecahan : [];
  if (semua.length < 2) return "";
  const daftar = semua.map((d) => {
    const pt = entityShortFromCtx(d.entity_id, "");
    return [d.number || d.code || "tanpa nomor", pt && `(${pt})`].filter(Boolean).join(" ");
  });
  return `Barangnya milik ${semua.length} PT, jadi dicatat sebagai ${semua.length} ${sebutan}: ${daftar.join(", ")}.`;
}
