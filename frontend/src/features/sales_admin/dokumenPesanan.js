/** "Unduh semuanya" di antrean Cetak dokumen kirim: dokumen cetak pesanan yang boleh diunduh akun ini, satu per satu lewat `unduhPdf`. */
import { unduhPdf } from "../documents/cetakDokumen";
import { docTypeAccess, fetchDocTypes, userKeyOf } from "../documents/docTypesAccess";
import { ORDER_PRINT_DOCS } from "../documents/orderPrintDocs";

export async function unduhDokumenPesanan(row, currentUser) {
  const perms = currentUser?.permissions;
  const jenis = perms ? await fetchDocTypes(userKeyOf(currentUser), perms) : null;
  const boleh = ORDER_PRINT_DOCS.filter((d) => docTypeAccess(perms, jenis, d.docType).print);
  if (!boleh.length) throw new Error("Akun Anda belum boleh mencetak dokumen pesanan ini.");
  for (const d of boleh) await unduhPdf({ doc_type: d.docType, source_id: row.ref_id, entity_id: row.entity_id, number: row.number });   // berurutan: peramban menolak banyak unduhan sekaligus
  return `${boleh.length} dokumen ${row.number} diunduh.`;
}
