/** PP-15 (PG-369) — ongkir retur yang ditanggung pelanggan ditandai sudah ditagih, dengan nomor nota debitnya. → true bila tersimpan. */
import axios, { API } from "../../services/apiClient";
import { askText } from "../../services/confirmService";
import { formatCurrency } from "../../utils/formatters";

export async function tandaiOngkirDitagih(row, sibuk) {
  const nomor = await askText({ title: `Ongkir retur ${row.number} sudah ditagih?`,
    message: `Ongkir ${formatCurrency(row.value)} ditagihkan ke ${row.title}. Tulis nomor nota debit atau tagihan yang Anda kirim ke pelanggan.`,
    reasonLabel: "Nomor nota debit", confirmLabel: "Tandai sudah ditagih", testId: "ongkir-ditagih" });
  if (!nomor || !nomor.trim()) return false;
  sibuk?.();
  for (const e of row.ongkir_entries || []) {   // satu retur bisa memuat beberapa kiriman; yang sudah ditandai tidak dikirim lagi
    // eslint-disable-next-line no-await-in-loop
    await axios.post(`${API}/sales-returns/${row.ref_id}/qc2/ongkir/${encodeURIComponent(e.id)}/billed`, { reference: nomor.trim() });
  }
  return true;
}
